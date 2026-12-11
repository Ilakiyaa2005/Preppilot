"""Rubric evaluator for placement interview answers."""

from __future__ import annotations

from typing import Any

from prep.coach.llm import LLMClient
from prep.db import sanitize_text


class Evaluator:
    """Scores student answers on a 4-point rubric (clarity, structure, relevance, confidence)."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()

    def score(
        self,
        answer: str,
        question: dict[str, Any],
        profile: dict[str, Any] | None = None,
        use_live_ai: bool = True,
    ) -> dict[str, Any]:
        """Evaluate an answer against the question and current Learner Profile."""
        safe_answer = sanitize_text(answer)
        prof = profile or {
            "answer_length": "medium",
            "difficulty": 2,
            "explanation_style": "theory-first",
            "pace": "normal",
            "weak_topics": [],
        }
        res = self.llm.evaluate_answer(
            question=question,
            answer_text=safe_answer,
            profile=prof,
            use_live_ai=use_live_ai,
        )
        scores = res["scores"]
        avg = round(
            (scores["clarity"] + scores["structure"] + scores["relevance"] + scores["confidence"]) / 4.0,
            2,
        )
        res["average_score"] = avg
        return res
