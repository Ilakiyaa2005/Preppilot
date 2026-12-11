"""5-stage placement roadmap and per-day study planner."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from prep.coach.llm import LLMClient
from prep.config import STAGES


class Planner:
    """Builds the 5-stage placement roadmap and day-by-day schedule."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm = llm_client or LLMClient()

    def build_roadmap(
        self,
        profile: dict[str, Any],
        days_left: int = 14,
        target_role: str = "Software",
        current_stage: int = 1,
        completed_stages: list[int] | None = None,
        start_date: date | None = None,
        use_live_ai: bool = False,
    ) -> dict[str, Any]:
        days = max(1, min(90, int(days_left or 14)))
        role = (target_role or "Software").strip()
        done_set = set(completed_stages or [])
        difficulty = int(profile.get("difficulty", 2))
        style = profile.get("explanation_style", "theory-first")
        weak_topics = list(profile.get("weak_topics") or [])
        known_weak = (profile.get("known_answers") or {}).get("weakest_area")
        if known_weak and known_weak not in weak_topics:
            weak_topics.append(known_weak)

        stages_out: list[dict[str, Any]] = []
        for s in STAGES:
            sno = s["stage"]
            if sno in done_set:
                status = "completed"
            elif sno == current_stage:
                status = "active"
            else:
                status = "pending"
            stages_out.append(
                {
                    "stage": sno,
                    "name": s["name"],
                    "topic": s["topic"],
                    "goal": s["goal"],
                    "status": status,
                    "recommended_difficulty": difficulty,
                }
            )

        base_date = start_date or date.today()
        daily_plan: list[dict[str, Any]] = []
        plan_days = min(days, 14)
        for day_idx in range(plan_days):
            stage_obj = STAGES[day_idx % len(STAGES)]
            focus_topic = weak_topics[0] if (weak_topics and day_idx % 2 == 1) else stage_obj["topic"]
            day_date = base_date + timedelta(days=day_idx)
            daily_plan.append(
                {
                    "day": day_idx + 1,
                    "date": day_date.isoformat(),
                    "stage": stage_obj["stage"],
                    "stage_name": stage_obj["name"],
                    "focus": focus_topic,
                    "task": (
                        f"Practice 2 {role} questions on {focus_topic} "
                        f"(difficulty {difficulty}/5, {style}) and review 1 improvement tip."
                    ),
                    "duration_minutes": 45 if profile.get("pace") == "slow" else 30,
                }
            )

        summary_res = self.llm.generate_roadmap_summary(
            profile=profile,
            days_left=days,
            target_role=role,
            use_live_ai=use_live_ai,
        )

        return {
            "target_role": role,
            "days_left": days,
            "current_stage": current_stage,
            "stages": stages_out,
            "daily_plan": daily_plan,
            "summary": summary_res["summary"],
            "offline_mode": summary_res["offline_mode"],
            "weak_topics": weak_topics,
        }


def build_roadmap(
    profile: dict[str, Any],
    days_left: int = 14,
    target_role: str = "Software",
    use_live_ai: bool = False,
) -> dict[str, Any]:
    """Module-level helper matching planner.build_roadmap(profile, days_left)."""
    return Planner().build_roadmap(
        profile=profile,
        days_left=days_left,
        target_role=target_role,
        use_live_ai=use_live_ai,
    )
