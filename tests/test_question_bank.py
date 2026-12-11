"""Tests for the 40-question synthetic question bank."""

from prep.tools.question_bank import QuestionBank, search


def test_question_bank_has_40_questions_across_5_stages():
    qb = QuestionBank()
    all_q = qb.all()
    assert len(all_q) == 40
    stages = {q["stage"] for q in all_q}
    assert stages == {1, 2, 3, 4, 5}
    for q in all_q:
        assert 1 <= int(q["difficulty"]) <= 5
        assert q["hint"]
        assert q["question"]


def test_question_bank_search_excludes_ids_and_matches_difficulty():
    results = search(topic="Data Structures", difficulty=2, exclude_ids=["q10"], stage=2, role="Software", limit=3)
    assert len(results) >= 1
    assert all(q["id"] != "q10" for q in results)
    assert results[0]["topic"] == "Data Structures"
