"""5-session synthetic persona simulator ("Arun") for PrepPilot demo & verification."""

from __future__ import annotations

from typing import Any

from prep.coach.evaluator import Evaluator
from prep.coach.planner import Planner
from prep.coach.profile import ProfileEngine
from prep.coach.questioner import Questioner
from prep.db import Database
from prep.tools.question_bank import QuestionBank, default_question_bank

ARUN_SESSIONS = [
    {
        "session_no": 1,
        "intake_msg": "help me prepare for interviews",
        "intake_answers": {
            "target_role": "Software",
            "days_left": 14,
            "weakest_area": "Data Structures",
        },
        "stages": [
            (1, "q02", "I am Arun, a final-year CSE student who built a campus attendance API in Python and wants a Software engineering role."),
            (2, "q10", "Hash maps store keys in buckets. When two keys collide they share a bucket using chaining or probing."),
            (3, "q17", "In my attendance project we hit a database lock bug under concurrent requests; I checked logs, reproduced it, and added connection pooling with tests."),
            (4, "q25", "My teammate wanted NoSQL and I preferred SQL. We benchmarked three queries together and agreed on SQLite with indexes."),
            (5, "q33", "We can iterate with two nested loops in O(n^2) or use a hash set to look up target minus current in O(n) time."),
        ],
        "feedbacks": [
            (2, "Too long", "down", "Keep explanations crisper"),
            (2, "Too easy", "down", "I know basic hashing already"),
            (3, "Need an example", "down", "Show a concrete example first"),
        ],
    },
    {
        "session_no": 2,
        "intake_msg": "help me prepare for interviews",
        "intake_answers": {
            "preferred_style": "Example-first",
        },
        "stages": [
            (1, "q06", "I am Arun, a backend-focused CSE senior. I built a FastAPI attendance service cutting API latency from 400ms to 60ms."),
            (2, "q11", "A B-Tree index lets SELECT use O(log n) lookups instead of full scans, while INSERT must update the sorted tree on disk."),
            (3, "q18", "We chose SQLite for relational integrity and added indexes after profiling slow read queries."),
            (4, "q26", "I once left integration tests too late before a demo; now I freeze features 48 hours early and run an end-to-end checklist."),
            (5, "q34", "First I reproduce the slow dashboard, check browser Network timing, inspect API logs, and profile slow database queries."),
        ],
        "feedbacks": [
            (2, "Too long", "down", "Still a bit wordy—make it short"),
            (2, "Too easy", "down", "Push difficulty up"),
        ],
    },
    {
        "session_no": 3,
        "intake_msg": "help me prepare for interviews",
        "intake_answers": {},
        "stages": [
            (2, "q12", "Processes have isolated virtual memory whereas threads share heap memory inside one process, so shared counters need mutex locks to prevent race conditions."),
            (3, "q19", "At 50x traffic our synchronous report export would block workers, so I would move exports to a background queue and cache hot reads."),
            (5, "q35", "Use Base62 encoding over auto-increment IDs, index short_code in the database, return 302 redirects, and cache hot links in Redis."),
        ],
        "feedbacks": [
            (2, "Too long", "down", "Keep it punchy"),
            (5, "Loved it", "up", "Example-first short replies work great"),
        ],
    },
    {
        "session_no": 4,
        "intake_msg": "help me prepare for interviews",
        "intake_answers": {},
        "stages": [
            (2, "q13", "Use a token bucket per API key stored atomically in Redis so short bursts work while sustained abuse gets HTTP 429 with Retry-After."),
            (3, "q20", "We cap user text at 1200 chars, strip control bytes, set a 15s timeout on external APIs, and fall back gracefully on 429 errors."),
            (5, "q36", "Cache identical prompts, retry transient 429s with exponential backoff and jitter, and degrade to deterministic offline mode if quota runs out."),
        ],
        "feedbacks": [
            (5, "Loved it", "up", "Great level of challenge"),
        ],
    },
    {
        "session_no": 5,
        "intake_msg": "help me prepare for interviews",
        "intake_answers": {},
        "stages": [
            (1, "q07", "Two things: reliability via automatic offline fallback with tests, and ownership by mentoring juniors to ship before deadline."),
            (2, "q10", "A hash map resolves collisions via separate chaining or open addressing; resizing at load factor 0.75 keeps amortized O(1) lookup, avoiding O(n) worst-case bucket scans."),
            (3, "q24", "My regret was coupling SQL directly in routes; today I would extract a repository layer first so business logic tests run cleanly in memory."),
            (4, "q30", "I triage tasks by hard deadline and team dependency, lock deep-work blocks, and communicate early if non-critical polish slips."),
            (5, "q37", "Separate deterministic bounded rules and an event ledger from LLM generation, store caused_by_event_ids, and fall back cleanly offline."),
        ],
        "feedbacks": [
            (5, "Loved it", "up", "Session 5 feels completely tailored to me"),
        ],
    },
]


def run_5_sessions(
    db: Database,
    profile_engine: ProfileEngine | None = None,
    evaluator: Evaluator | None = None,
    questioner: Questioner | None = None,
    planner: Planner | None = None,
    question_bank: QuestionBank | None = None,
    use_live_ai: bool = False,
) -> dict[str, Any]:
    """Run synthetic student Arun through 5 sessions and return full state + diff."""
    db.reset_all(first_name="Arun")
    pe = profile_engine or ProfileEngine(db)
    ev = evaluator or Evaluator()
    qer = questioner or Questioner()
    pln = planner or Planner(ev.llm)
    qb = question_bank or default_question_bank

    session_summaries: list[dict[str, Any]] = []

    for s_cfg in ARUN_SESSIONS:
        sno = s_cfg["session_no"]
        student = db.ensure_student("Arun")
        db.create_session(student["id"], session_no=sno, target_role="Software", days_left=14)

        current_profile = pe.get_profile()
        intake = qer.analyze_request(s_cfg["intake_msg"], current_profile)
        clarifying_count = len(intake["questions"]) if intake["needs_clarification"] else 0

        db.log_event(
            session_no=sno,
            step_type="intake_check",
            tool_name="questioner.analyze_request",
            summary=(
                f"Session {sno} intake: asked {clarifying_count} question(s), "
                f"skipped {intake['skipped_count']} remembered."
            ),
            details={
                "clarifying_questions_asked": clarifying_count,
                "skipped_count": intake["skipped_count"],
                "skipped_keys": intake["skipped_keys"],
            },
        )

        if s_cfg["intake_answers"]:
            pe.update_known_answers(s_cfg["intake_answers"], session_no=sno)

        for stage_no, qid, answer_text in s_cfg["stages"]:
            question = qb.get_by_id(qid)
            assert question is not None
            current_profile = pe.get_profile()
            db.log_event(
                session_no=sno,
                step_type="tool_call",
                tool_name="question_bank.search",
                summary=f"Stage {stage_no}: selected {qid} ({question['topic']}, diff {question['difficulty']}/5)",
                details={"question_id": qid, "stage": stage_no},
            )
            eval_res = ev.score(
                answer=answer_text,
                question=question,
                profile=current_profile,
                use_live_ai=use_live_ai,
            )
            db.add_answer(
                session_no=sno,
                stage=stage_no,
                question_id=qid,
                topic=question["topic"],
                answer_text=answer_text,
                scores=eval_res["scores"],
                coach_reply={
                    "tip": eval_res["tip"],
                    "coach_reply": eval_res["coach_reply"],
                    "mode": eval_res["mode"],
                    "profile_snapshot": eval_res["profile_snapshot"],
                },
            )
            pe.update_known_answers({"asked_question_ids": [qid]}, session_no=sno)
            pe.update_weak_topics_from_answers(session_no=sno)

        for fb_stage, fb_tag, fb_sentiment, fb_note in s_cfg["feedbacks"]:
            pe.apply_feedback(
                session_no=sno,
                stage=fb_stage,
                tag=fb_tag,
                sentiment=fb_sentiment,
                note=fb_note,
            )

        session_summaries.append(
            {
                "session_no": sno,
                "clarifying_questions_asked": clarifying_count,
                "skipped_count": intake["skipped_count"],
                "profile_after": pe.get_profile(),
            }
        )

    final_profile = pe.get_profile()
    roadmap = pln.build_roadmap(
        profile=final_profile,
        days_left=14,
        target_role="Software",
        current_stage=5,
        completed_stages=[1, 2, 3, 4],
        use_live_ai=use_live_ai,
    )
    return {
        "student": db.get_student(),
        "sessions_run": len(ARUN_SESSIONS),
        "session_summaries": session_summaries,
        "profile": final_profile,
        "roadmap": roadmap,
        "welcome_banner": pe.build_welcome_banner("Arun", 5),
        "offline_mode": ev.llm.offline_mode,
    }
