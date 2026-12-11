"""Deterministic search and retrieval over the 40-question synthetic bank."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from prep.config import BASE_DIR

QUESTION_BANK_PATH = BASE_DIR / "prep" / "data" / "question_bank.json"


class QuestionBank:
    """Loads and queries synthetic placement-interview questions."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else QUESTION_BANK_PATH
        with self.path.open("r", encoding="utf-8") as f:
            self.questions: list[dict[str, Any]] = json.load(f)
        self._by_id: dict[str, dict[str, Any]] = {q["id"]: q for q in self.questions}

    def all(self) -> list[dict[str, Any]]:
        return list(self.questions)

    def get_by_id(self, question_id: str) -> dict[str, Any] | None:
        return self._by_id.get(question_id)

    def search(
        self,
        topic: str | None = None,
        difficulty: int = 2,
        exclude_ids: list[str] | set[str] | None = None,
        stage: int | None = None,
        role: str | None = None,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """Search questions by topic/stage/role and closest difficulty, excluding asked IDs."""
        excluded = set(exclude_ids or [])
        target_diff = max(1, min(5, int(difficulty)))
        topic_q = (topic or "").strip().lower()
        role_q = (role or "").strip().lower()

        candidates = [q for q in self.questions if q["id"] not in excluded]
        if stage is not None:
            stage_matches = [q for q in candidates if int(q["stage"]) == int(stage)]
            if stage_matches:
                candidates = stage_matches

        if not candidates:
            # Fallback if all questions in that stage were exhausted
            candidates = [q for q in self.questions if (stage is None or int(q["stage"]) == int(stage))]

        def _score_candidate(q: dict[str, Any]) -> tuple[int, int, int, str]:
            # Lower tuple = better match
            topic_miss = 0
            if topic_q:
                q_topic = q["topic"].lower()
                if topic_q in q_topic or q_topic in topic_q:
                    topic_miss = 0
                else:
                    topic_miss = 1

            role_miss = 0
            if role_q:
                q_role = q["role"].lower()
                if q_role == role_q:
                    role_miss = 0
                elif q_role == "all":
                    role_miss = 1
                else:
                    role_miss = 2

            diff_dist = abs(int(q["difficulty"]) - target_diff)
            return (topic_miss, role_miss, diff_dist, q["id"])

        ranked = sorted(candidates, key=_score_candidate)
        return ranked[: max(1, int(limit))]


default_question_bank = QuestionBank()


def search(
    topic: str | None = None,
    difficulty: int = 2,
    exclude_ids: list[str] | set[str] | None = None,
    stage: int | None = None,
    role: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Module-level search helper matching tool signature question_bank.search(topic, difficulty, exclude_ids)."""
    return default_question_bank.search(
        topic=topic,
        difficulty=difficulty,
        exclude_ids=exclude_ids,
        stage=stage,
        role=role,
        limit=limit,
    )
