"""Tests for local file ingestion, web fetching, and StudyService note/quiz generation."""

from unittest.mock import MagicMock, patch

from docx import Document
from PIL import Image

from study_guardian.ai.ollama_client import OllamaClient
from study_guardian.config import AppConfig
from study_guardian.ingestion.file_loader import load_local_file
from study_guardian.ingestion.web_fetcher import extract_youtube_video_id, fetch_url_content
from study_guardian.monitor.screen_capture import encode_image_for_vlm
from study_guardian.storage.db import StudyDatabase
from study_guardian.study_service import StudyService


def test_load_local_txt_html_and_docx(tmp_path):
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("Binary trees have at most two children per node.", encoding="utf-8")
    mat_txt = load_local_file(txt_file)
    assert "Binary trees" in mat_txt.content

    html_file = tmp_path / "lesson.html"
    html_file.write_text(
        "<html><body><h1>Photosynthesis</h1><p>Converts light into chemical energy.</p></body></html>",
        encoding="utf-8",
    )
    mat_html = load_local_file(html_file)
    assert "Photosynthesis" in mat_html.content

    docx_file = tmp_path / "chapter.docx"
    doc = Document()
    doc.add_paragraph("Newton's second law: F = m * a.")
    doc.save(str(docx_file))
    mat_docx = load_local_file(docx_file)
    assert "Newton's second law" in mat_docx.content


def test_encode_image_resizes_and_encodes():
    img = Image.new("RGB", (2560, 1440), color=(20, 40, 80))
    b64 = encode_image_for_vlm(img, max_width=1280)
    assert isinstance(b64, str)
    assert len(b64) > 100


def test_youtube_id_parsing():
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtu.be/abc123XYZ") == "abc123XYZ"
    assert extract_youtube_video_id("https://example.com/article") is None


def test_fetch_url_content_html():
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
    fake_resp.text = (
        "<html><head><title>Merge Sort</title></head><body>"
        "<article><h1>Merge Sort</h1>"
        "<p>Merge sort is a divide-and-conquer sorting algorithm with O(n log n) time complexity.</p>"
        "</article></body></html>"
    )
    with patch("study_guardian.ingestion.web_fetcher.requests.get", return_value=fake_resp):
        mat = fetch_url_content("https://example.com/merge-sort")
    assert "Merge Sort" in mat.title
    assert "divide-and-conquer" in mat.content


class _StubStudyOllama(OllamaClient):
    def generate_notes(
        self,
        title,
        content,
        text_model,
        focus_hint="",
        max_chars=24000,
        num_ctx=4096,
        keep_alive=None,
    ):
        return f"# {title}\n\n- Key takeaway from: {content[:40]}"

    def generate_quiz(
        self,
        title,
        content,
        text_model,
        num_questions=8,
        difficulty="medium",
        question_types=None,
        max_chars=24000,
        num_ctx=4096,
        keep_alive=None,
    ):
        return {
            "title": f"{title} Quiz",
            "questions": [
                {
                    "id": 1,
                    "type": "mcq",
                    "question": "What is the complexity of Merge Sort?",
                    "options": ["O(n)", "O(n log n)", "O(n^2)"],
                    "correct_answer": "O(n log n)",
                    "explanation": "Divide and conquer splits log n levels doing O(n) work per level.",
                    "topic_tag": "Complexity",
                },
                {
                    "id": 2,
                    "type": "true_false",
                    "question": "Merge sort uses divide and conquer.",
                    "options": ["True", "False"],
                    "correct_answer": "True",
                    "explanation": "Yes, it splits and merges.",
                    "topic_tag": "Concept",
                },
                {
                    "id": 3,
                    "type": "short_answer",
                    "question": "Name the two main phases of merge sort.",
                    "options": [],
                    "correct_answer": "divide and merge",
                    "explanation": "Divide the array then merge sorted halves.",
                    "topic_tag": "Phases",
                },
            ],
        }


def test_study_service_notes_quiz_and_grading(tmp_path):
    cfg = AppConfig(data_dir=str(tmp_path))
    db = StudyDatabase(cfg.db_path)
    svc = StudyService(cfg, db, ollama=_StubStudyOllama())

    mat_id = svc.import_pasted_text(
        "Merge Sort", "Merge sort splits arrays in half and merges them in O(n log n)."
    )
    note = svc.generate_notes(mat_id)
    assert "Merge Sort" in note["markdown_content"]

    quiz = svc.generate_quiz(mat_id, num_questions=3, difficulty="medium")
    assert len(quiz["questions"]) == 3

    graded = svc.grade_quiz(
        quiz["id"],
        {1: "O(n log n)", 2: "True", 3: "First you divide then merge them"},
    )
    assert graded["score"] == 3
    assert graded["percent"] == 100.0
