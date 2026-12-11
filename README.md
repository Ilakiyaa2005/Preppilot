# PrepPilot — Placement Interview Sidekick

PrepPilot is an adaptive placement-interview coach built for the **vlinder AI Agent Hackathon ("Beyond the Chat Box", Track 2: Sidekick)**. It asks before assuming, guides students through a 5-stage placement roadmap, and learns deterministically from feedback so **Session 5 is visibly different from Session 1**, with every change explained on screen.

## Quick Start

```bash
# 1. Create virtual environment & install dependencies
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Configure environment (optional for live Gemini; works 100% offline in mock mode)
cp .env.example .env

# 3. Run the app (mock mode by default if GEMINI_API_KEY is empty)
bash run_demo.sh
```

Open `http://127.0.0.1:8000` in your browser and click **Play 5 sessions** for the instant Arun walkthrough, or chat manually!

## Running Tests (100% Offline)

```bash
PREP_MOCK=1 pytest -v
```

Test results are saved in [`docs/test_results.txt`](docs/test_results.txt).

## Key Features
- **Ask Before Assuming:** Detects vague prompts and asks 3 short follow-ups via tappable chips + free text, skipping any known answers on Session 2+.
- **5-Stage Guided Stepper:** `1 Self-introduction` → `2 Technical basics` → `3 Projects deep-dive` → `4 HR questions` → `5 Mock interview`, with 4-point rubric scoring (`clarity`, `structure`, `relevance`, `confidence`) and hints.
- **Learner DNA + Rule Engine:** Bounded deterministic rules (`Too long`, `Too short`, `Too easy`, `Too hard`, `Need an example`, `Too fast`, `Loved it`) update SQLite profile state with `caused_by_event_ids` and animate live sliders.
- **Session Diff & Proof:** Side-by-side Session 1 vs Session 5 comparison on the same question with `"Why?"` chips, SVG progress charts, `.ics` calendar export, `.md` notes export, and live agent event log.

## Libraries & Credits
- **[FastAPI](https://fastapi.tiangolo.com/)** — REST API and static frontend serving
- **[Uvicorn](https://www.uvicorn.org/)** — ASGI server
- **[Google GenAI Python SDK (`google-genai`)](https://googleapis.github.io/python-genai/)** — Gemini API (`gemini-4-hydrogen`) integration via `client.interactions.create`
- **[Pydantic](https://docs.pydantic.dev/)** — Request/response validation and bounds checking
- **[python-dotenv](https://github.com/theskumar/python-dotenv)** — `.env` environment variable loading
- **[pytest](https://docs.pytest.org/)** & **[HTTPX](https://www.python-httpx.org/)** — Automated offline test suite
- **[SQLite](https://www.sqlite.org/)** (Python standard library `sqlite3`) — Local persistence
- **[Inter Font](https://fonts.google.com/specimen/Inter)** — Clean SaaS UI typography
