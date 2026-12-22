"""High-level service coordinating material ingestion, note/quiz generation, and grading."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from study_guardian.ai.ollama_client import OllamaClient
from study_guardian.config import AppConfig
from study_guardian.ingestion.file_loader import LoadedMaterial, load_local_file
from study_guardian.ingestion.web_fetcher import (
    WebSearchResult,
    fetch_url_content,
    search_web_materials,
)
from study_guardian.storage.db import StudyDatabase


def _chunk_text(text: str, chunk_size: int = 18000, overlap: int = 500) -> List[str]:
    if len(text) <= chunk_size:
        return [text]
    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = max(0, end - overlap)
    return chunks


class StudyService:
    """Orchestrates local/web material ingestion, AI notes, and interactive tests."""

    def __init__(
        self,
        config: AppConfig,
        db: StudyDatabase,
        ollama: Optional[OllamaClient] = None,
    ) -> None:
        self.config = config
        self.db = db
        self.ollama = ollama or OllamaClient(
            base_url=config.ollama_url,
            timeout=config.request_timeout_seconds,
        )

    def import_local_file(self, file_path: str | Path) -> int:
        mat: LoadedMaterial = load_local_file(
            file_path=file_path,
            ollama_client=self.ollama,
            vision_model=self.config.vision_model,
        )
        return self.db.add_material(
            title=mat.title,
            source_type=mat.source_type,
            source_ref=mat.source_ref,
            content=mat.content,
        )

    def search_internet(self, query: str, max_results: int = 6) -> List[WebSearchResult]:
        return search_web_materials(query=query, max_results=max_results)

    def import_url(self, url: str) -> int:
        mat = fetch_url_content(url)
        return self.db.add_material(
            title=mat.title,
            source_type=mat.source_type,
            source_ref=mat.source_ref,
            content=mat.content,
        )

    def import_pasted_text(self, title: str, content: str) -> int:
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("Cannot import empty study text.")
        return self.db.add_material(
            title=title.strip() or "Untitled Notes",
            source_type="manual",
            source_ref="pasted",
            content=cleaned,
        )

    def generate_notes(self, material_id: int, focus_hint: str = "") -> Dict[str, Any]:
        material = self.db.get_material(material_id)
        if not material:
            raise ValueError(f"Material {material_id} not found.")

        num_ctx = self.config.text_num_ctx if self.config.low_ram_mode else None
        keep_alive = self.config.keep_alive if self.config.low_ram_mode else "5m"

        chunks = _chunk_text(material["content"], chunk_size=20000)
        if len(chunks) == 1:
            markdown = self.ollama.generate_notes(
                title=material["title"],
                content=chunks[0],
                text_model=self.config.text_model,
                focus_hint=focus_hint,
                num_ctx=num_ctx,
                keep_alive=keep_alive,
            )
        else:
            section_notes: List[str] = []
            for idx, chunk in enumerate(chunks[:4], start=1):
                part = self.ollama.generate_notes(
                    title=f"{material['title']} (Part {idx}/{min(len(chunks), 4)})",
                    content=chunk,
                    text_model=self.config.text_model,
                    focus_hint=focus_hint,
                    num_ctx=num_ctx,
                    keep_alive=keep_alive,
                )
                section_notes.append(part)
            markdown = "\n\n---\n\n".join(section_notes)

        note_title = f"Notes: {material['title']}"
        note_id = self.db.save_note(
            material_id=material_id,
            title=note_title,
            markdown_content=markdown,
        )

        # Also export a clean .md file to notes_dir for easy external viewing
        safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", material["title"]).strip("_")[:50] or "notes"
        md_path = self.config.notes_dir / f"{note_id}_{safe_slug}.md"
        md_path.write_text(markdown, encoding="utf-8")

        return {
            "id": note_id,
            "material_id": material_id,
            "title": note_title,
            "markdown_content": markdown,
            "file_path": str(md_path),
        }

    def generate_quiz(
        self,
        material_id: int,
        num_questions: int = 8,
        difficulty: str = "medium",
        question_types: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        material = self.db.get_material(material_id)
        if not material:
            raise ValueError(f"Material {material_id} not found.")

        num_ctx = self.config.text_num_ctx if self.config.low_ram_mode else None
        keep_alive = self.config.keep_alive if self.config.low_ram_mode else "5m"

        quiz_data = self.ollama.generate_quiz(
            title=material["title"],
            content=material["content"],
            text_model=self.config.text_model,
            num_questions=num_questions,
            difficulty=difficulty,
            question_types=question_types,
            num_ctx=num_ctx,
            keep_alive=keep_alive,
        )
        quiz_id = self.db.save_quiz(
            material_id=material_id,
            title=quiz_data["title"],
            difficulty=difficulty,
            questions=quiz_data["questions"],
        )
        return {
            "id": quiz_id,
            "material_id": material_id,
            "title": quiz_data["title"],
            "difficulty": difficulty,
            "questions": quiz_data["questions"],
        }

    def grade_quiz(
        self, quiz_id: int, user_answers: Dict[int, str]
    ) -> Dict[str, Any]:
        quiz = self.db.get_quiz(quiz_id)
        if not quiz:
            raise ValueError(f"Quiz {quiz_id} not found.")

        results: List[Dict[str, Any]] = []
        score = 0
        questions = quiz["questions"]

        for q in questions:
            qid = int(q["id"])
            given = str(user_answers.get(qid, "")).strip()
            expected = str(q["correct_answer"]).strip()
            q_type = q["type"]

            if q_type in {"mcq", "true_false"}:
                is_correct = given.lower() == expected.lower()
            else:
                is_correct = _grade_short_answer(given, expected)

            if is_correct:
                score += 1

            results.append(
                {
                    "id": qid,
                    "question": q["question"],
                    "given_answer": given,
                    "correct_answer": expected,
                    "is_correct": is_correct,
                    "explanation": q.get("explanation", ""),
                }
            )

        total = len(questions)
        self.db.save_quiz_attempt(quiz_id=quiz_id, score=score, total=total, answers=results)
        return {
            "quiz_id": quiz_id,
            "title": quiz["title"],
            "score": score,
            "total": total,
            "percent": round((score / total) * 100, 1) if total else 0.0,
            "results": results,
        }


def _grade_short_answer(given: str, expected: str) -> bool:
    """Deterministic keyword-overlap grader for offline short-answer questions."""
    if not given:
        return False
    g_norm = re.sub(r"[^a-z0-9\s]", "", given.lower()).strip()
    e_norm = re.sub(r"[^a-z0-9\s]", "", expected.lower()).strip()
    if g_norm == e_norm or e_norm in g_norm:
        return True

    stop_words = {"the", "a", "an", "is", "are", "of", "to", "in", "and", "or", "that", "it", "for", "with"}
    e_tokens = {w for w in e_norm.split() if w not in stop_words and len(w) > 2}
    g_tokens = {w for w in g_norm.split() if w not in stop_words and len(w) > 2}
    if not e_tokens:
        return g_norm == e_norm
    overlap = len(e_tokens & g_tokens) / len(e_tokens)
    return overlap >= 0.5
