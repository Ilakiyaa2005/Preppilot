# PrepPilot — Hackathon Writeup (Beyond the Chat Box, Track 2: Sidekick)

## Problem
College students preparing for campus placements face two failures with generic chatbots:
1. **Assumptions instead of listening:** Type *"help me prepare for interviews"* and a chatbot dumps a wall of generic advice without knowing your target role, days left, or weak spots.
2. **Groundhog Day amnesia:** Even when you tell a chatbot *"too long"* or *"too easy"*, Session 5 still responds identically to Session 1—and gives zero explanation of why anything changed.

## Solution: PrepPilot
**PrepPilot** is an adaptive placement-interview sidekick that:
1. **Asks before assuming:** Detects vague requests and asks up to 3 short tappable follow-ups (`target_role`, `days_left`, `weakest_area`, `preferred_style`), while skipping questions already remembered from earlier sessions (`"Skipped N questions because I remember your answers"`).
2. **Guides step by step:** Runs a structured 5-stage placement journey (`1 Self-introduction`, `2 Technical basics`, `3 Projects deep-dive`, `4 HR questions`, `5 Mock interview`) with a progress stepper, optional hints, and a 4-point rubric (`clarity`, `structure`, `relevance`, `confidence`).
3. **Learns deterministically from feedback:** Every feedback tag (`Too long`, `Too easy`, `Need an example`, `Too fast`, etc.) is stored in SQLite, evaluated by a bounded rule engine (`profile.py`) that records `caused_by_event_ids`, animates the live **Learner DNA** sliders, and changes subsequent prompts so **Session 5 visibly differs from Session 1**.

## Architecture

```mermaid
flowchart LR
    UI["Plain HTML/CSS/JS SaaS UI"] --> API["FastAPI Backend (prep/main.py)"]
    API --> QER["Questioner (Ask & Skip)"]
    API --> PLN["Planner (5-Stage Roadmap)"]
    API --> EV["Evaluator (4-Point Rubric)"]
    API --> PE["Profile Rule Engine (Bounded DNA)"]
    API --> SIM["5-Session Simulator (Arun)"]
    QER --> DB["SQLite (students, sessions, feedback_events, profile, answers, event_log)"]
    PE --> DB
    EV --> LLM["Gemini SDK Client (google-genai) + Cache + Backoff + Offline Mock Fallback"]
    API --> TOOLS["Tools: question_bank.json, .ics Calendar, .md Notes"]
```

## Safety, Reliability & Offline Guarantee
- **Prompt-injection defense:** User answers and notes are length-capped, stripped of control characters, filtered for override phrases, and wrapped in `<untrusted_answer_data>` tags so Gemini treats them strictly as data.
- **Quota & error resilience:** Identical `(question + profile)` evaluations are cached; live calls are capped at one per user action with exponential backoff; any `429`, timeout, or missing key automatically falls back to deterministic **Offline mode** with a visible UI badge.
- **Auditability:** Every tool call, intake check, safety guard, and profile mutation is written to `event_log` and surfaced in the **Proof** tab and **Session Diff** tab.
