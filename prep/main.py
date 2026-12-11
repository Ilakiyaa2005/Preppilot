"""FastAPI application and REST API for PrepPilot."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from prep.coach.evaluator import Evaluator
from prep.coach.llm import LLMClient
from prep.coach.planner import Planner
from prep.coach.profile import ProfileEngine, bound_profile_value
from prep.coach.questioner import Questioner
from prep.config import BASE_DIR, STAGES, settings
from prep.db import Database, contains_prompt_injection, sanitize_first_name, sanitize_text
from prep.simulator import run_5_sessions
from prep.tools.calendar_export import create_ics
from prep.tools.notes_export import create_markdown
from prep.tools.question_bank import QuestionBank

UI_DIR = Path(__file__).resolve().parent / "ui"


class StudentIn(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=40)


class IntakeCheckIn(BaseModel):
    message: str = Field(..., max_length=600)


class IntakeSubmitIn(BaseModel):
    first_name: str | None = None
    target_role: str | None = None
    days_left: Any | None = None
    weakest_area: str | None = None
    preferred_style: str | None = None
    use_live_ai: bool = False


class AnswerIn(BaseModel):
    stage: int = Field(..., ge=1, le=5)
    question_id: str = Field(..., min_length=1, max_length=40)
    answer_text: str = Field(..., min_length=1, max_length=1200)
    use_live_ai: bool = True


class FeedbackIn(BaseModel):
    stage: int = Field(..., ge=1, le=5)
    tag: str = Field(..., min_length=1, max_length=50)
    sentiment: str = ""
    note: str = ""


class ProfileEditIn(BaseModel):
    answer_length: str | None = None
    difficulty: int | None = None
    explanation_style: str | None = None
    pace: str | None = None


class SimulatorRunIn(BaseModel):
    use_live_ai: bool = False


class AppContainer:
    """Dependency container so tests can isolate DB and LLM instances cleanly."""

    def __init__(self, db_path: str | Path | None = None, llm_client: LLMClient | None = None) -> None:
        self.db = Database(db_path or settings.db_path)
        self.llm = llm_client or LLMClient()
        self.profile_engine = ProfileEngine(self.db)
        self.evaluator = Evaluator(self.llm)
        self.questioner = Questioner()
        self.planner = Planner(self.llm)
        self.question_bank = QuestionBank()
        self.current_stage = 1
        self.completed_stages: list[int] = []
        self._ensure_initial_session()

    def _ensure_initial_session(self) -> dict[str, Any]:
        student = self.db.ensure_student("Student")
        latest = self.db.get_latest_session()
        if latest is None:
            latest = self.db.create_session(student["id"], session_no=1)
        return latest

    def current_session_no(self) -> int:
        latest = self._ensure_initial_session()
        return int(latest["session_no"])


def create_app(db_path: str | Path | None = None, llm_client: LLMClient | None = None) -> FastAPI:
    app = FastAPI(title="PrepPilot", version="1.0.0")
    ctx = AppContainer(db_path=db_path, llm_client=llm_client)
    app.state.ctx = ctx

    if UI_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")

    @app.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(UI_DIR / "index.html")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    def _build_state_payload() -> dict[str, Any]:
        student = ctx.db.get_student()
        session = ctx._ensure_initial_session()
        sno = int(session["session_no"])
        profile = ctx.profile_engine.get_profile()
        known = profile.get("known_answers") or {}
        role = session.get("target_role") or known.get("target_role") or "Software"
        days = int(session.get("days_left") or known.get("days_left") or 14)
        roadmap = ctx.planner.build_roadmap(
            profile=profile,
            days_left=days,
            target_role=role,
            current_stage=ctx.current_stage,
            completed_stages=ctx.completed_stages,
            use_live_ai=False,
        )
        return {
            "student": student,
            "session": session,
            "profile": profile,
            "welcome_banner": ctx.profile_engine.build_welcome_banner(student["first_name"], sno),
            "roadmap": roadmap,
            "stages": STAGES,
            "current_stage": ctx.current_stage,
            "completed_stages": list(ctx.completed_stages),
            "offline_mode": ctx.llm.offline_mode,
            "fallback_reason": ctx.llm.last_fallback_reason,
            "events": ctx.db.list_events(limit=50),
            "feedback_events": ctx.db.list_feedback_events(),
            "answers": ctx.db.list_answers(),
        }

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return _build_state_payload()

    @app.post("/api/student")
    def set_student(payload: StudentIn) -> dict[str, Any]:
        student = ctx.db.ensure_student(sanitize_first_name(payload.first_name))
        sno = ctx.current_session_no()
        ctx.db.log_event(
            session_no=sno,
            step_type="student_updated",
            tool_name="db.ensure_student",
            summary=f"Set student first name to {student['first_name']} (no PII stored).",
        )
        return {"student": student, "welcome_banner": ctx.profile_engine.build_welcome_banner(student["first_name"], sno)}

    @app.post("/api/intake/check")
    def intake_check(payload: IntakeCheckIn) -> dict[str, Any]:
        sno = ctx.current_session_no()
        clean_msg = sanitize_text(payload.message, 600)
        if contains_prompt_injection(clean_msg):
            ctx.db.log_event(
                session_no=sno,
                step_type="safety_guard",
                tool_name="db.contains_prompt_injection",
                summary="Detected and neutralized instruction-like text in intake message.",
            )
        profile = ctx.profile_engine.get_profile()
        analysis = ctx.questioner.analyze_request(clean_msg, profile)
        asked_count = len(analysis["questions"]) if analysis["needs_clarification"] else 0
        ctx.db.log_event(
            session_no=sno,
            step_type="intake_check",
            tool_name="questioner.analyze_request",
            summary=(
                f"Asked {asked_count} clarifying question(s); skipped {analysis['skipped_count']} remembered."
            ),
            details={
                "clarifying_questions_asked": asked_count,
                "skipped_count": analysis["skipped_count"],
                "skipped_keys": analysis["skipped_keys"],
            },
        )
        return analysis

    @app.post("/api/intake/submit")
    def intake_submit(payload: IntakeSubmitIn) -> dict[str, Any]:
        sno = ctx.current_session_no()
        if payload.first_name:
            ctx.db.ensure_student(payload.first_name)
        raw_dict = payload.model_dump(exclude_none=True)
        normalized = ctx.questioner.parse_intake_submission(raw_dict)
        if normalized:
            ctx.profile_engine.update_known_answers(normalized, session_no=sno)
            if "preferred_style" in normalized:
                pref_lower = normalized["preferred_style"].lower()
                if "example" in pref_lower:
                    ctx.profile_engine.set_profile_key("explanation_style", "example-first", ["intake"])
                elif "theory" in pref_lower:
                    ctx.profile_engine.set_profile_key("explanation_style", "theory-first", ["intake"])
                elif "short" in pref_lower:
                    ctx.profile_engine.set_profile_key("answer_length", "short", ["intake"])
                elif "detail" in pref_lower:
                    ctx.profile_engine.set_profile_key("answer_length", "long", ["intake"])

        ctx.db.update_session_metadata(
            sno,
            normalized.get("target_role"),
            normalized.get("days_left"),
        )
        ctx.current_stage = 1
        ctx.completed_stages = []
        state = _build_state_payload()
        ctx.db.log_event(
            session_no=sno,
            step_type="tool_call",
            tool_name="planner.build_roadmap",
            summary=f"Built 5-stage roadmap for {state['roadmap']['target_role']} ({state['roadmap']['days_left']} days).",
        )
        return state

    @app.post("/api/session/start")
    def start_new_session() -> dict[str, Any]:
        student = ctx.db.get_student()
        profile = ctx.profile_engine.get_profile()
        known = profile.get("known_answers") or {}
        next_no = ctx.current_session_no() + 1
        ctx.db.create_session(
            student["id"],
            session_no=next_no,
            target_role=known.get("target_role"),
            days_left=known.get("days_left"),
        )
        ctx.current_stage = 1
        ctx.completed_stages = []
        intake = ctx.questioner.analyze_request("help me prepare for interviews", profile)
        ctx.db.log_event(
            session_no=next_no,
            step_type="session_start",
            tool_name="session.start",
            summary=f"Started Session {next_no}; intake skipped {intake['skipped_count']} known answers.",
            details={
                "clarifying_questions_asked": len(intake["questions"]) if intake["needs_clarification"] else 0,
                "skipped_count": intake["skipped_count"],
            },
        )
        state = _build_state_payload()
        state["intake"] = intake
        return state

    @app.get("/api/stage/question")
    def get_stage_question(
        stage: int = Query(default=1, ge=1, le=5),
        question_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        sno = ctx.current_session_no()
        profile = ctx.profile_engine.get_profile()
        known = profile.get("known_answers") or {}
        role = known.get("target_role") or "Software"
        difficulty = int(profile.get("difficulty", 2))
        exclude_ids = list(known.get("asked_question_ids") or [])

        if question_id:
            q = ctx.question_bank.get_by_id(question_id)
            if not q:
                raise HTTPException(status_code=404, detail="Question not found")
        else:
            stage_meta = STAGES[stage - 1]
            results = ctx.question_bank.search(
                topic=stage_meta["topic"],
                difficulty=difficulty,
                exclude_ids=exclude_ids,
                stage=stage,
                role=role,
                limit=1,
            )
            q = results[0]

        ctx.current_stage = stage
        ctx.db.log_event(
            session_no=sno,
            step_type="tool_call",
            tool_name="question_bank.search",
            summary=f"Stage {stage}: served {q['id']} ({q['topic']}, difficulty {q['difficulty']}/5).",
            details={"question_id": q["id"], "stage": stage, "difficulty": q["difficulty"]},
        )
        return {
            "stage": stage,
            "stage_info": STAGES[stage - 1],
            "question": {
                "id": q["id"],
                "stage": q["stage"],
                "role": q["role"],
                "topic": q["topic"],
                "difficulty": q["difficulty"],
                "question": q["question"],
                "hint": q["hint"],
            },
        }

    @app.post("/api/stage/answer")
    def submit_stage_answer(payload: AnswerIn) -> dict[str, Any]:
        sno = ctx.current_session_no()
        q = ctx.question_bank.get_by_id(payload.question_id)
        if not q:
            raise HTTPException(status_code=404, detail="Question not found")

        profile = ctx.profile_engine.get_profile()
        eval_res = ctx.evaluator.score(
            answer=payload.answer_text,
            question=q,
            profile=profile,
            use_live_ai=payload.use_live_ai,
        )

        if eval_res.get("injection_detected"):
            ctx.db.log_event(
                session_no=sno,
                step_type="safety_guard",
                tool_name="evaluator.score",
                summary="Prompt-injection phrase in student answer neutralized and ignored.",
                details={"question_id": q["id"]},
            )

        ctx.db.log_event(
            session_no=sno,
            step_type="tool_call",
            tool_name="evaluator.score",
            summary=f"Scored {q['id']} avg {eval_res['average_score']}/4 ({eval_res['mode']} mode).",
            details={"scores": eval_res["scores"], "mode": eval_res["mode"], "cached": eval_res["cached"]},
        )

        ctx.db.add_answer(
            session_no=sno,
            stage=payload.stage,
            question_id=q["id"],
            topic=q["topic"],
            answer_text=payload.answer_text,
            scores=eval_res["scores"],
            coach_reply={
                "tip": eval_res["tip"],
                "coach_reply": eval_res["coach_reply"],
                "mode": eval_res["mode"],
                "profile_snapshot": eval_res["profile_snapshot"],
            },
        )
        ctx.profile_engine.update_known_answers({"asked_question_ids": [q["id"]]}, session_no=sno)
        updated_profile = ctx.profile_engine.update_weak_topics_from_answers(session_no=sno)

        if payload.stage not in ctx.completed_stages:
            ctx.completed_stages.append(payload.stage)
        next_stage = min(5, payload.stage + 1)
        ctx.current_stage = next_stage

        return {
            "evaluation": eval_res,
            "profile": updated_profile,
            "completed_stages": list(ctx.completed_stages),
            "next_stage": next_stage,
            "offline_mode": ctx.llm.offline_mode,
            "fallback_reason": ctx.llm.last_fallback_reason,
        }

    @app.post("/api/feedback")
    def submit_feedback(payload: FeedbackIn) -> dict[str, Any]:
        sno = ctx.current_session_no()
        res = ctx.profile_engine.apply_feedback(
            session_no=sno,
            stage=payload.stage,
            tag=payload.tag,
            sentiment=payload.sentiment,
            note=payload.note,
        )
        student = ctx.db.get_student()
        res["welcome_banner"] = ctx.profile_engine.build_welcome_banner(student["first_name"], sno)
        return res

    @app.put("/api/profile")
    def edit_profile(payload: ProfileEditIn) -> dict[str, Any]:
        updates = payload.model_dump(exclude_none=True)
        try:
            for k, v in updates.items():
                bound_profile_value(k, v)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        profile = ctx.profile_engine.update_profile_manual(updates, session_no=ctx.current_session_no())
        return {"profile": profile}

    @app.post("/api/profile/reset")
    def reset_profile() -> dict[str, Any]:
        profile = ctx.profile_engine.reset_profile(session_no=ctx.current_session_no())
        return {"profile": profile}

    @app.get("/api/roadmap")
    def get_roadmap() -> dict[str, Any]:
        return _build_state_payload()["roadmap"]

    @app.get("/api/export/ics")
    def export_ics() -> Response:
        sno = ctx.current_session_no()
        roadmap = _build_state_payload()["roadmap"]
        ics_content = create_ics(roadmap)
        ctx.db.log_event(
            session_no=sno,
            step_type="tool_call",
            tool_name="calendar_export.create_ics",
            summary=f"Exported {len(roadmap['daily_plan'])}-day study calendar (.ics).",
        )
        return Response(
            content=ics_content,
            media_type="text/calendar",
            headers={"Content-Disposition": "attachment; filename=preppilot-roadmap.ics"},
        )

    @app.get("/api/export/markdown")
    def export_markdown() -> Response:
        state = _build_state_payload()
        sno = state["session"]["session_no"]
        md = create_markdown(
            {
                "first_name": state["student"]["first_name"],
                "session_no": sno,
                "target_role": state["roadmap"]["target_role"],
                "profile": state["profile"],
                "answers": ctx.db.list_answers(),
            }
        )
        ctx.db.log_event(
            session_no=sno,
            step_type="tool_call",
            tool_name="notes_export.create_markdown",
            summary="Exported Markdown study notes and weak-area tips.",
        )
        return Response(
            content=md,
            media_type="text/markdown",
            headers={"Content-Disposition": "attachment; filename=preppilot-notes.md"},
        )

    @app.post("/api/simulator/run")
    def simulator_run(payload: SimulatorRunIn | None = None) -> dict[str, Any]:
        use_live = bool(payload.use_live_ai) if payload else False
        sim_res = run_5_sessions(
            db=ctx.db,
            profile_engine=ctx.profile_engine,
            evaluator=ctx.evaluator,
            questioner=ctx.questioner,
            planner=ctx.planner,
            question_bank=ctx.question_bank,
            use_live_ai=use_live,
        )
        ctx.current_stage = 5
        ctx.completed_stages = [1, 2, 3, 4, 5]
        state = _build_state_payload()
        state["simulator"] = sim_res
        state["diff"] = get_diff()
        return state

    @app.post("/api/simulator/reset")
    def simulator_reset() -> dict[str, Any]:
        ctx.db.reset_all(first_name="Student")
        ctx.profile_engine.ensure_initialized()
        ctx.current_stage = 1
        ctx.completed_stages = []
        ctx._ensure_initial_session()
        return _build_state_payload()

    @app.get("/api/diff")
    def get_diff(question_id: str = Query(default="q10")) -> dict[str, Any]:
        answers = ctx.db.list_answers()
        feedback_events = ctx.db.list_feedback_events()
        profile = ctx.profile_engine.get_profile()
        events = ctx.db.list_events(limit=300)

        q_obj = ctx.question_bank.get_by_id(question_id)
        if not q_obj:
            q_obj = ctx.question_bank.get_by_id("q10") or ctx.question_bank.all()[0]
            question_id = q_obj["id"]

        s1_answers = [a for a in answers if a["session_no"] == 1 and a["question_id"] == question_id]
        s5_answers = [a for a in answers if a["session_no"] >= 5 and a["question_id"] == question_id]

        # If manual user hasn't run 5 sessions yet, generate deterministic preview diff for the same question
        if s1_answers:
            s1_reply = s1_answers[0]["coach_reply"]
        else:
            s1_prof = {"answer_length": "medium", "difficulty": 2, "explanation_style": "theory-first", "pace": "normal"}
            s1_eval = ctx.evaluator.score("Hash maps use buckets and resolve collisions.", q_obj, profile=s1_prof, use_live_ai=False)
            s1_reply = {
                "coach_reply": s1_eval["coach_reply"],
                "tip": s1_eval["tip"],
                "profile_snapshot": s1_eval["profile_snapshot"],
            }

        if s5_answers:
            s5_reply = s5_answers[-1]["coach_reply"]
        else:
            s5_eval = ctx.evaluator.score("Hash maps use buckets and resolve collisions.", q_obj, profile=profile, use_live_ai=False)
            s5_reply = {
                "coach_reply": s5_eval["coach_reply"],
                "tip": s5_eval["tip"],
                "profile_snapshot": s5_eval["profile_snapshot"],
            }

        s1_text = s1_reply.get("coach_reply", "")
        s5_text = s5_reply.get("coach_reply", "")
        s1_snap = s1_reply.get("profile_snapshot", {"answer_length": "medium", "difficulty": 2, "explanation_style": "theory-first"})
        s5_snap = s5_reply.get("profile_snapshot", {
            "answer_length": profile["answer_length"],
            "difficulty": profile["difficulty"],
            "explanation_style": profile["explanation_style"],
        })

        # Extract clarifying questions asked in Session 1 vs Session 5 from event_log
        s1_clarify = 3
        s5_clarify = 0
        for ev in events:
            if ev["step_type"] == "intake_check":
                asked = ev["details"].get("clarifying_questions_asked")
                if asked is not None:
                    if ev["session_no"] == 1:
                        s1_clarify = int(asked)
                    elif ev["session_no"] >= 5:
                        s5_clarify = int(asked)

        def _why_for_tag(tag_name: str, fallback_msg: str) -> str:
            matching = [f"#{e['id']}" for e in feedback_events if e["tag"] == tag_name]
            if matching:
                return f"Because you tagged '{tag_name}' {len(matching)} time{'s' if len(matching) != 1 else ''} (events {', '.join(matching)})"
            return fallback_msg

        reasons = {
            "length": _why_for_tag("Too long", "Default answer length before feedback"),
            "difficulty": _why_for_tag("Too easy", "Adjusted from performance and feedback"),
            "style": _why_for_tag("Need an example", "Default theory-first before example request"),
            "clarifying": "Remembered target_role, days_left, weakest_area & style in known_answers",
        }

        return {
            "question": {
                "id": q_obj["id"],
                "topic": q_obj["topic"],
                "question": q_obj["question"],
            },
            "session_1": {
                "coach_reply": s1_text,
                "word_count": len(s1_text.split()),
                "answer_length": s1_snap.get("answer_length", "medium"),
                "difficulty": s1_snap.get("difficulty", 2),
                "explanation_style": s1_snap.get("explanation_style", "theory-first"),
                "clarifying_questions": s1_clarify,
            },
            "session_5": {
                "coach_reply": s5_text,
                "word_count": len(s5_text.split()),
                "answer_length": s5_snap.get("answer_length", profile["answer_length"]),
                "difficulty": s5_snap.get("difficulty", profile["difficulty"]),
                "explanation_style": s5_snap.get("explanation_style", profile["explanation_style"]),
                "clarifying_questions": s5_clarify,
            },
            "reasons": reasons,
            "has_live_comparison": bool(s1_answers and s5_answers),
        }

    @app.get("/api/progress")
    def get_progress() -> dict[str, Any]:
        answers = ctx.db.list_answers()
        by_session: dict[int, list[dict[str, Any]]] = {}
        for a in answers:
            by_session.setdefault(int(a["session_no"]), []).append(a)

        points: list[dict[str, Any]] = []
        for sno in sorted(by_session.keys()):
            items = by_session[sno]
            avg_scores = [
                (
                    a["scores"]["clarity"]
                    + a["scores"]["structure"]
                    + a["scores"]["relevance"]
                    + a["scores"]["confidence"]
                )
                / 4.0
                for a in items
            ]
            reply_words = [len(a["coach_reply"].get("coach_reply", "").split()) for a in items]
            points.append(
                {
                    "session_no": sno,
                    "avg_rubric": round(sum(avg_scores) / len(avg_scores), 2),
                    "avg_coach_words": round(sum(reply_words) / len(reply_words), 1),
                    "answers_count": len(items),
                }
            )
        return {"sessions": points}

    @app.get("/api/proof")
    def get_proof() -> dict[str, Any]:
        feedback_events = ctx.db.list_feedback_events()
        profile = ctx.profile_engine.get_profile()
        events = ctx.db.list_events(limit=150)

        # Build feedback -> profile change -> effect ledger
        ledger: list[dict[str, Any]] = []
        ev_map = {e["id"]: e for e in feedback_events}
        for key in ("answer_length", "difficulty", "explanation_style", "pace", "weak_topics"):
            causes = profile["_meta"][key]["caused_by_event_ids"]
            cause_tags = [ev_map[cid]["tag"] for cid in causes if isinstance(cid, int) and cid in ev_map]
            ledger.append(
                {
                    "profile_key": key,
                    "current_value": profile[key],
                    "caused_by_event_ids": causes,
                    "trigger_tags": cause_tags,
                    "updated_at": profile["_meta"][key]["updated_at"],
                }
            )

        test_results_path = BASE_DIR / "docs" / "test_results.txt"
        test_summary = ""
        if test_results_path.exists():
            raw_bytes = test_results_path.read_bytes()
            if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
                test_summary = raw_bytes.decode("utf-16", errors="replace")[:4000]
            else:
                test_summary = raw_bytes.decode("utf-8-sig", errors="replace")[:4000]

        return {
            "event_log": events,
            "feedback_events": feedback_events,
            "ledger": ledger,
            "test_results_summary": test_summary,
        }

    return app


app = create_app()
