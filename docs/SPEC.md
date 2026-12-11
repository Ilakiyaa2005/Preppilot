# PrepPilot — Technical Specification

## 1. Product Summary
**PrepPilot** is a placement-interview coach for college students ("Beyond the Chat Box" — Sidekick Track). It asks before assuming when a student's request is vague, guides the student step-by-step through a 5-stage placement roadmap, and learns from explicit feedback and rubric scores so that **Session 5 is visibly and measurably different from Session 1**, with every adaptation explained on screen.

## 2. Core Principles & Constraints
- **Stack:** Python (3.10+/3.11), FastAPI, SQLite, plain HTML/CSS/JS (no npm, no build step).
- **LLM:** Google Gemini via the official `google-genai` SDK (`gemini-4-hydrogen` default, configurable via `GEMINI_MODEL`), using `GEMINI_API_KEY` from `.env`.
- **Offline / Mock Mode:** Deterministic `PREP_MOCK=1` mode and automatic fallback on missing key, rate limits (429), timeouts, or API errors — displaying a visible **"Offline mode"** badge and never crashing.
- **Privacy:** Synthetic data only. Stores only a student's `first_name` (no email, phone, or PII).
- **Safety:** All user input (answers, notes, intake text) is sanitized, length-limited, and framed strictly as untrusted data so prompt-injection text (e.g., `"ignore previous instructions"`) cannot override coach instructions or profile state.

## 3. Architecture & Module Layout
```text
prep/
  __init__.py
  config.py               # Environment config, bounds, retry & cache settings
  db.py                   # SQLite schema, connection helper, sanitization, event log
  main.py                 # FastAPI app, REST endpoints, static UI serving
  simulator.py            # 5-session synthetic persona ("Arun") runner & demo reset
  coach/
    __init__.py
    llm.py                # Gemini SDK wrapper, response cache, backoff retry, mock fallback
    profile.py            # Learner Profile state, validation bounds, deterministic rule engine
    questioner.py         # Vague-intent detector & adaptive follow-up question skipper
    planner.py            # 5-stage roadmap & per-day study plan builder
    evaluator.py          # 4-point rubric scorer (clarity, structure, relevance, confidence)
  tools/
    __init__.py
    question_bank.py      # Search & filter over 40 synthetic interview questions
    calendar_export.py    # RFC 5545 .ics study schedule generator
    notes_export.py       # Markdown session notes & weak-area exporter
  data/
    question_bank.json    # 40 synthetic questions across 5 stages & 4 roles
  ui/
    index.html            # Single-page SaaS workspace (no build step)
    style.css             # Light-theme SaaS styling (Inter, #f6f7fb, #4f46e5)
    app.js                # Interactive stepper, Learner DNA sliders, charts, diff, proof
tests/                    # One pytest module per component (offline mock mode)
docs/                     # SPEC.md, WRITEUP.md, DEMO_SCRIPT.md, test_results.txt, screens/
```

## 4. Database Schema (SQLite)
1. `students(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL)`
2. `sessions(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL, session_no INTEGER NOT NULL, target_role TEXT, days_left INTEGER, started_at TEXT NOT NULL)`
3. `feedback_events(id INTEGER PRIMARY KEY, session_no INTEGER NOT NULL, stage INTEGER NOT NULL, sentiment TEXT, tag TEXT NOT NULL, note TEXT, ts TEXT NOT NULL)`
4. `profile(key TEXT PRIMARY KEY, value TEXT NOT NULL, caused_by_event_ids TEXT NOT NULL, updated_at TEXT NOT NULL)`
5. `answers(id INTEGER PRIMARY KEY, session_no INTEGER NOT NULL, stage INTEGER NOT NULL, question_id TEXT NOT NULL, answer_text TEXT NOT NULL, scores_json TEXT NOT NULL, coach_reply_json TEXT NOT NULL, ts TEXT NOT NULL)`
6. `event_log(id INTEGER PRIMARY KEY, session_no INTEGER NOT NULL, step_type TEXT NOT NULL, tool_name TEXT, summary TEXT NOT NULL, details_json TEXT NOT NULL, ts TEXT NOT NULL)`

## 5. Learner Profile & Deterministic Rule Engine
| Key | Allowed / Bounded Values | Default | Deterministic Update Rule |
|---|---|---|---|
| `answer_length` | `short`, `medium`, `long` | `medium` | 2+ `"Too long"` events -> `short` (1st from `long` -> `medium`); 2+ `"Too short"` -> `long` |
| `difficulty` | integer `1..5` | `2` | `"Too easy"` -> `min(5, d + 1)`; `"Too hard"` -> `max(1, d - 1)` |
| `explanation_style` | `example-first`, `theory-first` | `theory-first` | `"Need an example"` -> `example-first` |
| `pace` | `slow`, `normal`, `fast` | `normal` | `"Too fast"` -> step slower (`fast -> normal -> slow`) |
| `weak_topics` | JSON list of topic strings (max 5) | `[]` | Topic with lowest average rubric score across `answers` |
| `known_answers` | JSON object (`target_role`, `days_left`, `weakest_area`, `preferred_style`, `asked_question_ids`) | `{}` | Updated on intake & question asking to skip redundant questions |

Every profile change stores the list of `caused_by_event_ids` and appends a human-readable entry to `event_log` so the UI can show **"Why?"** chips and the **Welcome back** banner.

## 6. Three Core Judge Behaviours
1. **Ask Before Assuming (`coach/questioner.py`):** Vague inputs (e.g., `"help me prepare for interviews"`) trigger up to 4 concise intake follow-ups (`target_role`, `days_left`, `weakest_area`, `preferred_style`) rendered as tappable chips + free-text input. Any field already in `known_answers` is skipped, displaying `"Skipped N questions because I remember your answers"`.
2. **Guide Step by Step (`coach/planner.py` + `coach/evaluator.py`):** Generates a 5-stage roadmap (`1 Self-introduction`, `2 Technical basics`, `3 Projects deep-dive`, `4 HR questions`, `5 Mock interview`), displays one stage at a time with a stepper, serves a question from `question_bank`, provides optional hints, scores the answer on a 4-point rubric (`clarity`, `structure`, `relevance`, `confidence` from 1–4) with one actionable tip, and advances sequentially.
3. **Learn From Feedback (`coach/profile.py`):** Feedback bar after each stage captures thumbs up/down + tags (`Too long`, `Too short`, `Too easy`, `Too hard`, `Need an example`, `Too fast`, `Loved it`) + optional note. Rules mutate the profile, animate the right-hand **Learner DNA** sliders, and inject the updated profile into subsequent coach prompts and mock responses so Session 5 visibly differs from Session 1.

## 7. API Endpoints (`prep/main.py`)
- `GET /` — Serves `prep/ui/index.html` (static assets at `/static/*`)
- `GET /api/state` — Full current state (student, session, profile, DNA metadata, event_log, offline flag)
- `POST /api/intake/check` — Evaluates message for vagueness; returns questions to ask + skipped count
- `POST /api/intake/submit` — Saves intake answers, creates/updates session, builds roadmap, returns welcome banner
- `POST /api/session/start` — Starts a new session (incrementing `session_no`) and returns welcome-back diff banner
- `GET /api/stage/question` — Fetches next stage question from `question_bank` (excluding already-asked IDs)
- `POST /api/stage/answer` — Evaluates answer (`evaluator.score`), logs answer + tool steps, returns rubric & profile-adapted coach reply
- `POST /api/feedback` — Stores feedback event, runs rule engine, updates profile, returns updated DNA + explanation
- `PUT /api/profile` / `POST /api/profile/reset` — Edit or reset Learner Profile
- `GET /api/roadmap` — Returns current 5-stage + per-day roadmap
- `GET /api/export/ics` — Downloads `.ics` study calendar
- `GET /api/export/markdown` — Downloads `.md` session summary
- `POST /api/simulator/run` / `POST /api/simulator/reset` — Runs 5-session Arun simulation or resets demo
- `GET /api/diff` — Compares Session 1 vs Session 5 for the same question with `"Why?"` cause chips
- `GET /api/progress` — Returns per-session rubric averages and coach response word-count trends
- `GET /api/proof` — Returns event log, feedback-to-change ledger, and pytest summary
