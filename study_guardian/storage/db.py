"""SQLite database layer for activity logs, study materials, notes, and quizzes."""

from __future__ import annotations

import json
import random
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


class StudyDatabase:
    """Thread-safe SQLite wrapper using short-lived connections per operation."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    study_topic TEXT NOT NULL,
                    window_title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    activity_summary TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    source TEXT NOT NULL,
                    escalation_level INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS materials (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_ref TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS study_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    material_id INTEGER NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    markdown_content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quizzes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    material_id INTEGER NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    questions_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quiz_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
                    score INTEGER NOT NULL,
                    total INTEGER NOT NULL,
                    answers_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    # --- Activity Logs ---

    def log_activity(
        self,
        timestamp: str,
        study_topic: str,
        window_title: str,
        status: str,
        confidence: float,
        activity_summary: str,
        reason: str,
        source: str,
        escalation_level: int = 0,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO activity_logs
                (timestamp, study_topic, window_title, status, confidence, activity_summary, reason, source, escalation_level)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    study_topic,
                    window_title,
                    status,
                    confidence,
                    activity_summary,
                    reason,
                    source,
                    escalation_level,
                ),
            )
            return int(cur.lastrowid)

    def get_recent_activity(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM activity_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_today_stats(self) -> Dict[str, Any]:
        today_prefix = datetime.now().strftime("%Y-%m-%d")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, escalation_level FROM activity_logs WHERE timestamp LIKE ?",
                (f"{today_prefix}%",),
            ).fetchall()

        total = len(rows)
        studying = sum(1 for r in rows if r["status"] == "studying")
        distracted = sum(1 for r in rows if r["status"] == "distracted")
        lockouts = sum(1 for r in rows if r["escalation_level"] >= 3)
        classified = studying + distracted
        focus_pct = round((studying / classified) * 100, 1) if classified > 0 else 100.0
        return {
            "total_checks": total,
            "studying_checks": studying,
            "distracted_checks": distracted,
            "lockout_count": lockouts,
            "focus_percent": focus_pct,
        }

    # --- Materials ---

    def add_material(
        self, title: str, source_type: str, source_ref: str, content: str
    ) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO materials (title, source_type, source_ref, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title, source_type, source_ref, content, now),
            )
            return int(cur.lastrowid)

    def list_materials(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, source_type, source_ref, length(content) AS char_count, created_at
                FROM materials
                ORDER BY id DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_material(self, material_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM materials WHERE id = ?", (material_id,)
            ).fetchone()
            return dict(row) if row else None

    def delete_material(self, material_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM materials WHERE id = ?", (material_id,))

    # --- Notes ---

    def save_note(self, material_id: int, title: str, markdown_content: str) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO study_notes (material_id, title, markdown_content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (material_id, title, markdown_content, now),
            )
            return int(cur.lastrowid)

    def list_notes(self, material_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if material_id is not None:
                rows = conn.execute(
                    "SELECT * FROM study_notes WHERE material_id = ? ORDER BY id DESC",
                    (material_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM study_notes ORDER BY id DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    # --- Quizzes ---

    def save_quiz(
        self,
        material_id: int,
        title: str,
        difficulty: str,
        questions: List[Dict[str, Any]],
    ) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO quizzes (material_id, title, difficulty, questions_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (material_id, title, difficulty, json.dumps(questions), now),
            )
            return int(cur.lastrowid)

    def list_quizzes(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM quizzes ORDER BY id DESC").fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["questions"] = json.loads(item.pop("questions_json"))
            out.append(item)
        return out

    def get_quiz(self, quiz_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        if not row:
            return None
        item = dict(row)
        item["questions"] = json.loads(item.pop("questions_json"))
        return item

    def save_quiz_attempt(
        self, quiz_id: int, score: int, total: int, answers: List[Dict[str, Any]]
    ) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO quiz_attempts (quiz_id, score, total, answers_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (quiz_id, score, total, json.dumps(answers), now),
            )
            return int(cur.lastrowid)

    def get_random_unlock_question(self) -> Optional[Dict[str, Any]]:
        """Return a random MCQ or True/False question from saved quizzes for lock screen verification."""
        quizzes = self.list_quizzes()
        candidates: List[Dict[str, Any]] = []
        for quiz in quizzes:
            for q in quiz.get("questions", []):
                if q.get("type") in {"mcq", "true_false"} and q.get("options"):
                    candidates.append(q)
        return random.choice(candidates) if candidates else None
