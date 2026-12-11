"""End-to-end tests for the 5-session Arun simulator and Session 1 vs Session 5 diff."""

from prep.coach.evaluator import Evaluator
from prep.coach.llm import LLMClient
from prep.coach.planner import Planner
from prep.coach.profile import ProfileEngine
from prep.coach.questioner import Questioner
from prep.db import Database
from prep.simulator import run_5_sessions


def test_simulator_runs_end_to_end_and_session5_differs_from_session1():
    db = Database(":memory:")
    llm = LLMClient(mock_mode=True)
    res = run_5_sessions(
        db=db,
        profile_engine=ProfileEngine(db),
        evaluator=Evaluator(llm),
        questioner=Questioner(),
        planner=Planner(llm),
        use_live_ai=False,
    )

    assert res["student"]["first_name"] == "Arun"
    assert res["sessions_run"] == 5
    assert res["profile"]["answer_length"] == "short"
    assert res["profile"]["difficulty"] >= 4
    assert res["profile"]["explanation_style"] == "example-first"
    assert "Welcome back, Arun" in res["welcome_banner"]

    # Clarifying questions dropped from 3 in Session 1 to 0 in Session 5
    s1_summary = res["session_summaries"][0]
    s5_summary = res["session_summaries"][4]
    assert s1_summary["clarifying_questions_asked"] == 3
    assert s5_summary["clarifying_questions_asked"] == 0

    # Same question q10 evaluated in Session 1 vs Session 5 must differ measurably
    s1_q10 = [a for a in db.list_answers(session_no=1) if a["question_id"] == "q10"][0]
    s5_q10 = [a for a in db.list_answers(session_no=5) if a["question_id"] == "q10"][0]

    s1_reply = s1_q10["coach_reply"]["coach_reply"]
    s5_reply = s5_q10["coach_reply"]["coach_reply"]

    assert len(s5_reply.split()) < len(s1_reply.split())
    assert s1_q10["coach_reply"]["profile_snapshot"]["difficulty"] < s5_q10["coach_reply"]["profile_snapshot"]["difficulty"]
    assert s1_q10["coach_reply"]["profile_snapshot"]["explanation_style"] == "theory-first"
    assert s5_q10["coach_reply"]["profile_snapshot"]["explanation_style"] == "example-first"
