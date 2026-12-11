"""Configuration and constants for PrepPilot."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Application settings loaded from environment variables."""

    def __init__(self) -> None:
        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
        self.prep_mock: bool = os.getenv("PREP_MOCK", "0").strip().lower() in ("1", "true", "yes", "on")
        self.db_path: str = os.getenv("PREP_DB_PATH", str(BASE_DIR / "prep_pilot.db"))
        self.llm_timeout_seconds: float = float(os.getenv("PREP_LLM_TIMEOUT", "15.0"))
        self.llm_max_retries: int = int(os.getenv("PREP_LLM_RETRIES", "2"))

    def reload(self) -> None:
        load_dotenv(BASE_DIR / ".env", override=True)
        self.__init__()


settings = Settings()

MAX_USER_TEXT_LEN = 1200
MAX_NOTE_LEN = 300
MAX_NAME_LEN = 40

ANSWER_LENGTHS = ("short", "medium", "long")
EXPLANATION_STYLES = ("example-first", "theory-first")
PACES = ("slow", "normal", "fast")
DIFFICULTY_MIN = 1
DIFFICULTY_MAX = 5

DEFAULT_PROFILE = {
    "answer_length": "medium",
    "difficulty": 2,
    "explanation_style": "theory-first",
    "pace": "normal",
    "weak_topics": [],
    "known_answers": {},
}

STAGES = [
    {"stage": 1, "name": "Self-introduction", "topic": "Self-Introduction", "goal": "Deliver a crisp 60-second pitch."},
    {"stage": 2, "name": "Technical basics", "topic": "Technical Basics", "goal": "Demonstrate clear fundamentals."},
    {"stage": 3, "name": "Projects deep-dive", "topic": "Projects", "goal": "Explain architecture, trade-offs, and impact."},
    {"stage": 4, "name": "HR questions", "topic": "HR & Behavioral", "goal": "Use structured STAR stories."},
    {"stage": 5, "name": "Mock interview", "topic": "Mock Interview", "goal": "Handle a realistic placement scenario."},
]

FEEDBACK_TAGS = (
    "Too long",
    "Too short",
    "Too easy",
    "Too hard",
    "Need an example",
    "Too fast",
    "Loved it",
)
