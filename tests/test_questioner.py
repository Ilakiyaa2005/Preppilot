"""Tests for the ask-before-assuming Questioner."""

from prep.coach.questioner import Questioner


def test_vague_request_triggers_follow_up_questions():
    q = Questioner()
    profile = {"known_answers": {}}
    res = q.analyze_request("help me prepare for interviews", profile)
    assert res["is_vague"] is True
    assert res["needs_clarification"] is True
    assert len(res["questions"]) == 3
    assert res["skipped_count"] == 0


def test_known_answers_skip_questions_and_show_message():
    q = Questioner()
    profile = {
        "known_answers": {
            "target_role": "Software",
            "days_left": 14,
        }
    }
    res = q.analyze_request("help me prepare for interviews", profile)
    assert res["skipped_count"] == 2
    assert "Skipped 2 questions because I remember your answers" in res["skipped_message"]
    asked_keys = {item["key"] for item in res["questions"]}
    assert "target_role" not in asked_keys
    assert "days_left" not in asked_keys
    assert len(res["questions"]) == 2
