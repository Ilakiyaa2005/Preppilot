"""API integration tests for PrepPilot FastAPI endpoints."""

from fastapi.testclient import TestClient

from prep.coach.llm import LLMClient
from prep.main import create_app


def _make_client(tmp_path) -> TestClient:
    app = create_app(db_path=tmp_path / "api_test.db", llm_client=LLMClient(mock_mode=True))
    return TestClient(app)


def test_full_api_flow_stages_feedback_exports_and_diff(tmp_path):
    client = _make_client(tmp_path)

    assert client.get("/api/health").status_code == 200

    # Vague request asks 3 clarifying questions
    check1 = client.post("/api/intake/check", json={"message": "help me prepare for interviews"}).json()
    assert check1["needs_clarification"] is True
    assert len(check1["questions"]) == 3

    # Submit intake
    sub = client.post(
        "/api/intake/submit",
        json={"first_name": "Arun", "target_role": "Software", "days_left": 14, "weakest_area": "Data Structures"},
    ).json()
    assert sub["student"]["first_name"] == "Arun"
    assert len(sub["roadmap"]["stages"]) == 5

    # Stages advance 1 -> 2 -> 3 -> 4 -> 5 in order
    for stage_no in range(1, 6):
        q_resp = client.get(f"/api/stage/question?stage={stage_no}").json()
        assert q_resp["stage"] == stage_no
        ans_resp = client.post(
            "/api/stage/answer",
            json={
                "stage": stage_no,
                "question_id": q_resp["question"]["id"],
                "answer_text": "I built a FastAPI project with SQLite indexes and automated tests.",
                "use_live_ai": False,
            },
        ).json()
        assert ans_resp["evaluation"]["offline_mode"] is True
        assert stage_no in ans_resp["completed_stages"]

    # Feedback updates profile & invalid profile edit rejected with 422
    client.post("/api/feedback", json={"stage": 2, "tag": "Too long", "sentiment": "down"})
    fb2 = client.post("/api/feedback", json={"stage": 2, "tag": "Too long", "sentiment": "down"}).json()
    assert fb2["profile"]["answer_length"] == "short"

    bad_edit = client.put("/api/profile", json={"answer_length": "invalid-size"})
    assert bad_edit.status_code == 422

    # Exports are valid
    ics_resp = client.get("/api/export/ics")
    assert ics_resp.status_code == 200
    assert "BEGIN:VCALENDAR" in ics_resp.text

    md_resp = client.get("/api/export/markdown")
    assert md_resp.status_code == 200
    assert "# PrepPilot Study Summary" in md_resp.text

    # Simulator + Diff + Progress + Proof + Reset
    sim = client.post("/api/simulator/run", json={"use_live_ai": False}).json()
    diff = sim["diff"]
    assert diff["session_5"]["word_count"] < diff["session_1"]["word_count"]
    assert diff["session_5"]["difficulty"] > diff["session_1"]["difficulty"]
    assert diff["session_5"]["explanation_style"] == "example-first"
    assert diff["session_5"]["clarifying_questions"] < diff["session_1"]["clarifying_questions"]

    prog = client.get("/api/progress").json()
    assert len(prog["sessions"]) == 5

    proof = client.get("/api/proof").json()
    assert len(proof["event_log"]) > 0
    assert len(proof["ledger"]) == 5

    reset = client.post("/api/simulator/reset").json()
    assert reset["student"]["first_name"] == "Student"
    assert reset["session"]["session_no"] == 1
