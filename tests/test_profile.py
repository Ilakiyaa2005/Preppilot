"""Tests for Learner Profile deterministic rule engine and bounds."""

import pytest

from prep.coach.profile import ProfileEngine, bound_profile_value
from prep.db import Database


def test_profile_bounds_enforced():
    assert bound_profile_value("difficulty", 99) == 5
    assert bound_profile_value("difficulty", -3) == 1
    assert bound_profile_value("answer_length", "short") == "short"

    with pytest.raises(ValueError):
        bound_profile_value("answer_length", "mega-long")
    with pytest.raises(ValueError):
        bound_profile_value("explanation_style", "random")
    with pytest.raises(ValueError):
        bound_profile_value("pace", "warp-speed")


def test_feedback_rules_update_profile_and_store_cause_ids():
    db = Database(":memory:")
    engine = ProfileEngine(db)

    # 2x "Too long" -> answer_length = short with both event IDs
    r1 = engine.apply_feedback(session_no=1, stage=1, tag="Too long")
    assert r1["profile"]["answer_length"] == "medium"
    r2 = engine.apply_feedback(session_no=1, stage=2, tag="Too long")
    assert r2["profile"]["answer_length"] == "short"
    assert r2["profile"]["_meta"]["answer_length"]["caused_by_event_ids"] == [r1["event"]["id"], r2["event"]["id"]]

    # "Too easy" raises difficulty capped at 5
    for _ in range(6):
        res = engine.apply_feedback(session_no=2, stage=2, tag="Too easy")
    assert res["profile"]["difficulty"] == 5
    assert len(res["profile"]["_meta"]["difficulty"]["caused_by_event_ids"]) == 6

    # "Too hard" lowers difficulty floored at 1
    for _ in range(7):
        res = engine.apply_feedback(session_no=3, stage=2, tag="Too hard")
    assert res["profile"]["difficulty"] == 1

    # "Need an example" -> example-first
    res = engine.apply_feedback(session_no=3, stage=3, tag="Need an example")
    assert res["profile"]["explanation_style"] == "example-first"
    assert res["event"]["id"] in res["profile"]["_meta"]["explanation_style"]["caused_by_event_ids"]

    # "Too fast" -> slow
    res = engine.apply_feedback(session_no=3, stage=4, tag="Too fast")
    assert res["profile"]["pace"] == "slow"


def test_weak_topic_from_lowest_average_rubric():
    db = Database(":memory:")
    engine = ProfileEngine(db)
    db.add_answer(1, 1, "q1", "Self-Introduction", "My name is Arun.", {"clarity": 4, "structure": 4, "relevance": 4, "confidence": 4}, {})
    db.add_answer(1, 2, "q2", "Data Structures", "Hash maps use keys.", {"clarity": 2, "structure": 1, "relevance": 2, "confidence": 2}, {})
    profile = engine.update_weak_topics_from_answers(session_no=1)
    assert profile["weak_topics"][0] == "Data Structures"


def test_manual_edit_and_reset():
    db = Database(":memory:")
    engine = ProfileEngine(db)
    p = engine.update_profile_manual({"difficulty": 4, "answer_length": "short"}, session_no=1)
    assert p["difficulty"] == 4
    assert p["answer_length"] == "short"
    p_reset = engine.reset_profile(session_no=1)
    assert p_reset["difficulty"] == 2
    assert p_reset["answer_length"] == "medium"
