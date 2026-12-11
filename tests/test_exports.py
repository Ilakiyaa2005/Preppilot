"""Tests for .ics calendar and .md notes export tools."""

from prep.coach.planner import build_roadmap
from prep.tools.calendar_export import create_ics
from prep.tools.notes_export import create_markdown


def test_ics_export_is_valid_icalendar():
    profile = {"difficulty": 3, "explanation_style": "example-first", "pace": "normal", "weak_topics": ["Projects"]}
    roadmap = build_roadmap(profile, days_left=5, target_role="Software")
    ics = create_ics(roadmap)
    assert ics.startswith("BEGIN:VCALENDAR\r\n")
    assert "VERSION:2.0\r\n" in ics
    assert ics.count("BEGIN:VEVENT\r\n") == 5
    assert ics.count("END:VEVENT\r\n") == 5
    assert ics.strip().endswith("END:VCALENDAR")


def test_markdown_export_contains_weak_areas_and_tips():
    session_payload = {
        "first_name": "Arun",
        "session_no": 3,
        "target_role": "Software",
        "profile": {
            "difficulty": 3,
            "explanation_style": "example-first",
            "answer_length": "short",
            "pace": "normal",
            "weak_topics": ["Data Structures"],
        },
        "answers": [
            {
                "stage": 2,
                "topic": "Data Structures",
                "question_id": "q10",
                "scores": {"clarity": 3, "structure": 2, "relevance": 3, "confidence": 3},
                "coach_reply": {"tip": "Mention O(n) worst-case collision chaining."},
            }
        ],
    }
    md = create_markdown(session_payload)
    assert "# PrepPilot Study Summary — Arun (Session 3)" in md
    assert "Data Structures" in md
    assert "Mention O(n) worst-case collision chaining." in md
