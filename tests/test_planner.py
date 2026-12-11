"""Tests for 5-stage roadmap and per-day study planner."""

from prep.coach.planner import build_roadmap


def test_planner_builds_5_stages_in_order_and_daily_plan():
    profile = {
        "answer_length": "short",
        "difficulty": 3,
        "explanation_style": "example-first",
        "pace": "normal",
        "weak_topics": ["Data Structures"],
        "known_answers": {"target_role": "Software", "days_left": 10},
    }
    roadmap = build_roadmap(profile, days_left=10, target_role="Software")
    assert [s["stage"] for s in roadmap["stages"]] == [1, 2, 3, 4, 5]
    assert [s["name"] for s in roadmap["stages"]] == [
        "Self-introduction",
        "Technical basics",
        "Projects deep-dive",
        "HR questions",
        "Mock interview",
    ]
    assert len(roadmap["daily_plan"]) == 10
    assert roadmap["target_role"] == "Software"
