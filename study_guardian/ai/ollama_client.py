"""Local Ollama REST client for vision screen analysis, notes, quizzes, and OCR."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import requests

from study_guardian.ai.prompts import (
    NOTES_SYSTEM_PROMPT,
    OCR_SYSTEM_PROMPT,
    QUIZ_SYSTEM_PROMPT,
    SCREEN_ANALYSIS_SYSTEM_PROMPT,
    build_notes_user_prompt,
    build_quiz_user_prompt,
    build_screen_analysis_user_prompt,
)


class OllamaError(RuntimeError):
    """Raised when communicating with the local Ollama server fails."""


@dataclass
class ScreenAnalysisResult:
    status: str  # studying | distracted | idle | uncertain
    confidence: float
    activity_summary: str
    reason: str
    nudge_message: str
    raw_response: str = ""


def extract_json_object(text: str) -> Dict[str, Any]:
    """Extract a JSON object from model output, tolerating markdown code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    raise OllamaError(f"Model did not return valid JSON: {text[:300]}")


class OllamaClient:
    """Thin, dependency-light client for local Ollama HTTP API."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        timeout: int = 90,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def is_server_running(self) -> bool:
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=3)
            return resp.status_code == 200
        except requests.RequestException:
            return False

    def list_models(self) -> List[str]:
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=5)
            resp.raise_for_status()
            data = resp.json()
            return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        except requests.RequestException as exc:
            raise OllamaError(f"Failed to list Ollama models at {self.base_url}: {exc}") from exc

    def has_model(self, model_name: str) -> bool:
        models = self.list_models()
        if model_name in models:
            return True
        base = model_name.split(":")[0]
        return any(m == model_name or m.startswith(f"{base}:") for m in models)

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        format_json: bool = False,
        temperature: float = 0.2,
        num_ctx: Optional[int] = None,
        keep_alive: Optional[str] = None,
    ) -> str:
        options: Dict[str, Any] = {"temperature": temperature}
        if num_ctx is not None and num_ctx > 0:
            options["num_ctx"] = int(num_ctx)

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": options,
        }
        if format_json:
            payload["format"] = "json"
        if keep_alive is not None:
            payload["keep_alive"] = keep_alive

        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
            if resp.status_code == 404:
                raise OllamaError(
                    f"Model '{model}' not found in Ollama. Run: ollama pull {model}"
                )
            resp.raise_for_status()
            data = resp.json()
            return data.get("message", {}).get("content", "").strip()
        except requests.Timeout as exc:
            raise OllamaError(
                f"Ollama timed out after {self.timeout}s using model '{model}'."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaError(f"Could not reach Ollama at {self.base_url}: {exc}") from exc

    def analyze_screen(
        self,
        image_base64: str,
        study_topic: str,
        window_title: str,
        vision_model: str,
        num_ctx: Optional[int] = 2048,
        keep_alive: Optional[str] = None,
    ) -> ScreenAnalysisResult:
        messages = [
            {"role": "system", "content": SCREEN_ANALYSIS_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_screen_analysis_user_prompt(study_topic, window_title),
                "images": [image_base64],
            },
        ]
        raw = self.chat(
            model=vision_model,
            messages=messages,
            format_json=True,
            temperature=0.1,
            num_ctx=num_ctx,
            keep_alive=keep_alive,
        )
        data = extract_json_object(raw)

        status = str(data.get("status", "uncertain")).lower().strip()
        if status not in {"studying", "distracted", "idle", "uncertain"}:
            status = "uncertain"

        try:
            confidence = float(data.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5
        confidence = max(0.0, min(1.0, confidence))

        return ScreenAnalysisResult(
            status=status,
            confidence=confidence,
            activity_summary=str(data.get("activity_summary", "Screen analyzed")).strip(),
            reason=str(data.get("reason", "")).strip(),
            nudge_message=str(data.get("nudge_message", "")).strip(),
            raw_response=raw,
        )

    def ocr_image(
        self,
        image_base64: str,
        vision_model: str,
        num_ctx: Optional[int] = 3072,
        keep_alive: Optional[str] = None,
    ) -> str:
        messages = [
            {"role": "system", "content": OCR_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": "Extract the study content from this image.",
                "images": [image_base64],
            },
        ]
        return self.chat(
            model=vision_model,
            messages=messages,
            format_json=False,
            temperature=0.1,
            num_ctx=num_ctx,
            keep_alive=keep_alive,
        )

    def generate_notes(
        self,
        title: str,
        content: str,
        text_model: str,
        focus_hint: str = "",
        max_chars: int = 24000,
        num_ctx: Optional[int] = 4096,
        keep_alive: Optional[str] = None,
    ) -> str:
        truncated = content[:max_chars]
        messages = [
            {"role": "system", "content": NOTES_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_notes_user_prompt(title=title, content=truncated, focus_hint=focus_hint),
            },
        ]
        return self.chat(
            model=text_model,
            messages=messages,
            format_json=False,
            temperature=0.3,
            num_ctx=num_ctx,
            keep_alive=keep_alive,
        )

    def generate_quiz(
        self,
        title: str,
        content: str,
        text_model: str,
        num_questions: int = 8,
        difficulty: str = "medium",
        question_types: Optional[List[str]] = None,
        max_chars: int = 24000,
        num_ctx: Optional[int] = 4096,
        keep_alive: Optional[str] = None,
    ) -> Dict[str, Any]:
        truncated = content[:max_chars]
        messages = [
            {"role": "system", "content": QUIZ_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_quiz_user_prompt(
                    title=title,
                    content=truncated,
                    num_questions=num_questions,
                    difficulty=difficulty,
                    question_types=question_types,
                ),
            },
        ]
        raw = self.chat(
            model=text_model,
            messages=messages,
            format_json=True,
            temperature=0.25,
            num_ctx=num_ctx,
            keep_alive=keep_alive,
        )
        quiz = extract_json_object(raw)
        questions = quiz.get("questions", [])
        if not isinstance(questions, list) or not questions:
            raise OllamaError("Quiz generation returned no questions.")

        normalized_questions = []
        for idx, q in enumerate(questions, start=1):
            if not isinstance(q, dict):
                continue
            q_type = str(q.get("type", "mcq")).lower().strip()
            if q_type not in {"mcq", "true_false", "short_answer"}:
                q_type = "mcq"
            options = q.get("options") or []
            if q_type == "true_false":
                options = ["True", "False"]
            elif q_type == "short_answer":
                options = []
            normalized_questions.append(
                {
                    "id": idx,
                    "type": q_type,
                    "question": str(q.get("question", "")).strip(),
                    "options": [str(opt) for opt in options],
                    "correct_answer": str(q.get("correct_answer", "")).strip(),
                    "explanation": str(q.get("explanation", "")).strip(),
                    "topic_tag": str(q.get("topic_tag", "General")).strip(),
                }
            )

        return {
            "title": str(quiz.get("title") or f"{title} Practice Test"),
            "questions": normalized_questions,
        }
