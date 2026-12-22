"""Tests for configuration persistence and SQLite database operations."""

from datetime import datetime

from study_guardian.config import AppConfig, load_config, save_config
from study_guardian.storage.db import StudyDatabase


def test_config_roundtrip(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(
        vision_model="qwen2.5vl:3b",
        check_interval_seconds=15,
        current_study_topic="Linear Algebra",
        data_dir=str(tmp_path),
    )
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded.vision_model == "qwen2.5vl:3b"
    assert loaded.check_interval_seconds == 15
    assert loaded.current_study_topic == "Linear Algebra"


def test_database_crud_and_stats(tmp_path):
    db = StudyDatabase(tmp_path / "test.db")
    today = datetime.now().strftime("%Y-%m-%dT10:00:00")

    db.log_activity(
        timestamp=today,
        study_topic="Physics",
        window_title="Physics.pdf",
        status="studying",
        confidence=0.95,
        activity_summary="Reading physics textbook",
        reason="Textbook PDF",
        source="vlm",
        escalation_level=0,
    )
    db.log_activity(
        timestamp=today,
        study_topic="Physics",
        window_title="YouTube",
        status="distracted",
        confidence=0.9,
        activity_summary="Watching gaming stream",
        reason="Gaming video",
        source="vlm",
        escalation_level=3,
    )

    stats = db.get_today_stats()
    assert stats["total_checks"] == 2
    assert stats["studying_checks"] == 1
    assert stats["distracted_checks"] == 1
    assert stats["lockout_count"] == 1
    assert stats["focus_percent"] == 50.0

    mat_id = db.add_material("Thermodynamics", "manual", "pasted", "First law of thermodynamics...")
    assert db.get_material(mat_id)["title"] == "Thermodynamics"

    db.save_note(mat_id, "Notes: Thermodynamics", "# Summary\nEnergy is conserved.")
    assert len(db.list_notes(mat_id)) == 1

    quiz_id = db.save_quiz(
        mat_id,
        "Thermo Quiz",
        "easy",
        [
            {
                "id": 1,
                "type": "mcq",
                "question": "What does the 1st law state?",
                "options": ["Energy is conserved", "Entropy decreases"],
                "correct_answer": "Energy is conserved",
                "explanation": "Conservation of energy.",
                "topic_tag": "1st Law",
            }
        ],
    )
    assert db.get_quiz(quiz_id)["title"] == "Thermo Quiz"
    unlock_q = db.get_random_unlock_question()
    assert unlock_q is not None
    assert unlock_q["correct_answer"] == "Energy is conserved"
