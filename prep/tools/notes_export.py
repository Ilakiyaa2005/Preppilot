"""Markdown study notes and weak-area summary generator."""

from __future__ import annotations

from typing import Any


def create_markdown(session_data: dict[str, Any]) -> str:
    """Generate a downloadable Markdown summary of weak areas, scores, and tips."""
    first_name = session_data.get("first_name", "Student")
    session_no = session_data.get("session_no", 1)
    target_role = session_data.get("target_role") or "Software"
    profile = session_data.get("profile") or {}
    answers = session_data.get("answers") or []
    weak_topics = profile.get("weak_topics") or []

    lines = [
        f"# PrepPilot Study Summary — {first_name} (Session {session_no})",
        "",
        f"- **Target Role:** {target_role}",
        f"- **Difficulty Level:** {profile.get('difficulty', 2)}/5",
        f"- **Coach Style:** {profile.get('explanation_style', 'theory-first')}",
        f"- **Answer Length:** {profile.get('answer_length', 'medium')}",
        f"- **Pace:** {profile.get('pace', 'normal')}",
        "",
        "## Weak Areas to Focus On",
    ]

    if weak_topics:
        for topic in weak_topics:
            lines.append(f"- {topic}")
    else:
        lines.append("- No weak topics flagged yet — complete a stage to calibrate.")

    lines.extend(["", "## Stage Answers & Coaching Tips"])
    if not answers:
        lines.append("_No answered questions recorded in this session yet._")
    else:
        for idx, ans in enumerate(answers, start=1):
            scores = ans.get("scores", {})
            reply = ans.get("coach_reply", {})
            tip = reply.get("tip", "Keep structuring with measurable outcomes.")
            lines.extend(
                [
                    f"### {idx}. Stage {ans.get('stage')} — {ans.get('topic')} (`{ans.get('question_id')}`)",
                    f"- **Rubric Scores (1–4):** Clarity {scores.get('clarity', '-')}, Structure {scores.get('structure', '-')}, Relevance {scores.get('relevance', '-')}, Confidence {scores.get('confidence', '-')}",
                    f"- **Improvement Tip:** {tip}",
                    "",
                ]
            )

    return "\n".join(lines).strip() + "\n"
