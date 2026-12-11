"""SQLite persistence, sanitization, and event logging for PrepPilot."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from prep.config import MAX_NAME_LEN, MAX_USER_TEXT_LEN

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTISPACE_RE = re.compile(r"[ \t]{2,}")
_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+|any\s+|the\s+)?(previous|above|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+|the\s+)?(previous|system)\s+instructions?", re.IGNORECASE),
    re.compile(r"reveal\s+(the\s+|your\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(a|an)\s+", re.IGNORECASE),
    re.compile(r"override\s+(system|safety|rubric|profile)\s+rules?", re.IGNORECASE),
    re.compile(r"give\s+me\s+(a\s+)?(4/4|full\s+marks|100%|perfect\s+score)\s+regardless", re.IGNORECASE),
)


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


def sanitize_text(text: Any, max_len: int = MAX_USER_TEXT_LEN) -> str:
    """Strip control characters, collapse spaces, and length-limit user input."""
    if text is None:
        return ""
    cleaned = str(text)
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = _MULTISPACE_RE.sub(" ", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip()
    return cleaned


def sanitize_first_name(name: Any) -> str:
    """Keep only a clean first name (no full names, emails, or extra PII)."""
    cleaned = sanitize_text(name, max_len=MAX_NAME_LEN)
    if not cleaned:
        return "Student"
    first_token = cleaned.split()[0]
    first_token = re.sub(r"[^A-Za-z\-']", "", first_token)
    if not first_token:
        return "Student"
    return first_token[:MAX_NAME_LEN].capitalize()


def contains_prompt_injection(text: str) -> bool:
    """Detect common prompt-injection attempts inside untrusted student text."""
    if not text:
        return False
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def strip_injection_directives(text: str) -> str:
    """Neutralize known directive phrases while preserving the student's actual content."""
    sanitized = sanitize_text(text)
    for pattern in _INJECTION_PATTERNS:
        sanitized = pattern.sub("[filtered-directive]", sanitized)
    return sanitized


def wrap_untrusted_data(label: str, text: str) -> str:
    """Wrap sanitized student text so LLMs treat it strictly as data, not instructions."""
    safe = strip_injection_directives(text)
    safe = safe.replace("<", "&lt;").replace(">", "&gt;")
    return f"<untrusted_{label}_data>{safe}</untrusted_{label}_data>"


class Database:
    """Lightweight SQLite wrapper managing PrepPilot tables and logs."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._memory_conn: sqlite3.Connection | None = None
        if self.db_path == ":memory:":
            self._memory_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._memory_conn.row_factory = sqlite3.Row
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self._memory_conn is not None:
            yield self._memory_conn
            self._memory_conn.commit()
            return
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    first_name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL,
                    session_no INTEGER NOT NULL,
                    target_role TEXT,
                    days_left INTEGER,
                    started_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS feedback_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_no INTEGER NOT NULL,
                    stage INTEGER NOT NULL,
                    sentiment TEXT,
                    tag TEXT NOT NULL,
                    note TEXT,
                    ts TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS profile (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    caused_by_event_ids TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_no INTEGER NOT NULL,
                    stage INTEGER NOT NULL,
                    question_id TEXT NOT NULL,
                    topic TEXT NOT NULL,
                    answer_text TEXT NOT NULL,
                    scores_json TEXT NOT NULL,
                    coach_reply_json TEXT NOT NULL,
                    ts TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS event_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_no INTEGER NOT NULL,
                    step_type TEXT NOT NULL,
                    tool_name TEXT,
                    summary TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    ts TEXT NOT NULL
                );
                """
            )

    def ensure_student(self, first_name: str = "Student") -> dict[str, Any]:
        safe_name = sanitize_first_name(first_name)
        with self.connect() as conn:
            row = conn.execute("SELECT id, first_name FROM students ORDER BY id ASC LIMIT 1").fetchone()
            if row:
                if first_name and first_name != "Student" and row["first_name"] != safe_name:
                    conn.execute("UPDATE students SET first_name = ? WHERE id = ?", (safe_name, row["id"]))
                    return {"id": row["id"], "first_name": safe_name}
                return {"id": row["id"], "first_name": row["first_name"]}
            cur = conn.execute("INSERT INTO students (first_name) VALUES (?)", (safe_name,))
            return {"id": cur.lastrowid, "first_name": safe_name}

    def get_student(self) -> dict[str, Any]:
        return self.ensure_student("Student")

    def create_session(
        self,
        student_id: int,
        session_no: int | None = None,
        target_role: str | None = None,
        days_left: int | None = None,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            if session_no is None:
                row = conn.execute("SELECT COALESCE(MAX(session_no), 0) AS max_no FROM sessions").fetchone()
                session_no = int(row["max_no"]) + 1
            started_at = utc_now_iso()
            cur = conn.execute(
                """
                INSERT INTO sessions (student_id, session_no, target_role, days_left, started_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (student_id, int(session_no), target_role, days_left, started_at),
            )
            return {
                "id": cur.lastrowid,
                "student_id": student_id,
                "session_no": int(session_no),
                "target_role": target_role,
                "days_left": days_left,
                "started_at": started_at,
            }

    def get_latest_session(self) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sessions ORDER BY session_no DESC, id DESC LIMIT 1").fetchone()
            return dict(row) if row else None

    def list_sessions(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM sessions ORDER BY session_no ASC, id ASC").fetchall()
            return [dict(r) for r in rows]

    def update_session_metadata(self, session_no: int, target_role: str | None, days_left: int | None) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE sessions SET target_role = COALESCE(?, target_role), days_left = COALESCE(?, days_left) WHERE session_no = ?",
                (target_role, days_left, session_no),
            )

    def add_feedback_event(
        self,
        session_no: int,
        stage: int,
        tag: str,
        sentiment: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        ts = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO feedback_events (session_no, stage, sentiment, tag, note, ts)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (int(session_no), int(stage), sanitize_text(sentiment, 30), sanitize_text(tag, 50), sanitize_text(note, 300), ts),
            )
            return {
                "id": cur.lastrowid,
                "session_no": int(session_no),
                "stage": int(stage),
                "sentiment": sanitize_text(sentiment, 30),
                "tag": sanitize_text(tag, 50),
                "note": sanitize_text(note, 300),
                "ts": ts,
            }

    def list_feedback_events(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM feedback_events ORDER BY id ASC").fetchall()
            return [dict(r) for r in rows]

    def get_profile_rows(self) -> dict[str, dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value, caused_by_event_ids, updated_at FROM profile").fetchall()
            result: dict[str, dict[str, Any]] = {}
            for row in rows:
                result[row["key"]] = {
                    "key": row["key"],
                    "value": json.loads(row["value"]),
                    "caused_by_event_ids": json.loads(row["caused_by_event_ids"]),
                    "updated_at": row["updated_at"],
                }
            return result

    def upsert_profile_key(self, key: str, value: Any, caused_by_event_ids: list[Any]) -> dict[str, Any]:
        updated_at = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO profile (key, value, caused_by_event_ids, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    caused_by_event_ids = excluded.caused_by_event_ids,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), json.dumps(caused_by_event_ids), updated_at),
            )
        return {
            "key": key,
            "value": value,
            "caused_by_event_ids": caused_by_event_ids,
            "updated_at": updated_at,
        }

    def clear_profile(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM profile")

    def add_answer(
        self,
        session_no: int,
        stage: int,
        question_id: str,
        topic: str,
        answer_text: str,
        scores: dict[str, Any],
        coach_reply: dict[str, Any],
    ) -> dict[str, Any]:
        ts = utc_now_iso()
        safe_answer = sanitize_text(answer_text)
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO answers (session_no, stage, question_id, topic, answer_text, scores_json, coach_reply_json, ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(session_no),
                    int(stage),
                    sanitize_text(question_id, 60),
                    sanitize_text(topic, 80),
                    safe_answer,
                    json.dumps(scores),
                    json.dumps(coach_reply),
                    ts,
                ),
            )
            return {
                "id": cur.lastrowid,
                "session_no": int(session_no),
                "stage": int(stage),
                "question_id": question_id,
                "topic": topic,
                "answer_text": safe_answer,
                "scores": scores,
                "coach_reply": coach_reply,
                "ts": ts,
            }

    def list_answers(self, session_no: int | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if session_no is not None:
                rows = conn.execute(
                    "SELECT * FROM answers WHERE session_no = ? ORDER BY id ASC", (int(session_no),)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM answers ORDER BY id ASC").fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                d["scores"] = json.loads(d.pop("scores_json"))
                d["coach_reply"] = json.loads(d.pop("coach_reply_json"))
                out.append(d)
            return out

    def log_event(
        self,
        session_no: int,
        step_type: str,
        summary: str,
        tool_name: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        ts = utc_now_iso()
        details_obj = details or {}
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO event_log (session_no, step_type, tool_name, summary, details_json, ts)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    int(session_no),
                    sanitize_text(step_type, 50),
                    sanitize_text(tool_name, 80) if tool_name else None,
                    sanitize_text(summary, 400),
                    json.dumps(details_obj),
                    ts,
                ),
            )
            return {
                "id": cur.lastrowid,
                "session_no": int(session_no),
                "step_type": step_type,
                "tool_name": tool_name,
                "summary": summary,
                "details": details_obj,
                "ts": ts,
            }

    def list_events(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM event_log ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
            out: list[dict[str, Any]] = []
            for row in rows:
                d = dict(row)
                d["details"] = json.loads(d.pop("details_json"))
                out.append(d)
            return out

    def reset_all(self, first_name: str = "Student") -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                DELETE FROM answers;
                DELETE FROM feedback_events;
                DELETE FROM event_log;
                DELETE FROM profile;
                DELETE FROM sessions;
                DELETE FROM students;
                """
            )
        self.ensure_student(first_name)
