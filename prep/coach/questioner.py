"""Ask-before-assuming intake questioner with profile memory skipping."""

from __future__ import annotations

import re
from typing import Any

from prep.db import sanitize_text

INTAKE_QUESTIONS: list[dict[str, Any]] = [
    {
        "key": "target_role",
        "prompt": "Which placement role are you targeting?",
        "chips": ["Software", "Data", "Core", "HR"],
        "allow_text": True,
    },
    {
        "key": "days_left",
        "prompt": "How many days until your placement drive?",
        "chips": ["7 days", "14 days", "30 days", "60 days"],
        "allow_text": True,
    },
    {
        "key": "weakest_area",
        "prompt": "Which area feels weakest right now?",
        "chips": ["Self-Introduction", "Data Structures", "Projects", "HR & Behavioral"],
        "allow_text": True,
    },
    {
        "key": "preferred_style",
        "prompt": "How should I explain feedback?",
        "chips": ["Example-first", "Theory-first", "Short & crisp", "Detailed"],
        "allow_text": True,
    },
]

_DAYS_RE = re.compile(r"\b(\d{1,3})\s*(?:days?|d)\b", re.IGNORECASE)


def extract_cues_from_message(message: str) -> dict[str, Any]:
    """Extract explicit role/timeline/style cues if the student provided them in free text."""
    clean = sanitize_text(message, 600).lower()
    extracted: dict[str, Any] = {}

    if any(w in clean for w in ("software", "sde", "swe", "backend", "frontend", "fullstack", "coding")):
        extracted["target_role"] = "Software"
    elif any(w in clean for w in ("data", "analytics", "ml", "machine learning", "analyst")):
        extracted["target_role"] = "Data"
    elif any(w in clean for w in ("core", "embedded", "mechanical", "electrical", "vlsi", "ece")):
        extracted["target_role"] = "Core"
    elif "hr" in clean or "human resource" in clean or "people ops" in clean:
        extracted["target_role"] = "HR"

    m = _DAYS_RE.search(clean)
    if m:
        days = max(1, min(365, int(m.group(1))))
        extracted["days_left"] = days

    if "example" in clean:
        extracted["preferred_style"] = "Example-first"
    elif "theory" in clean:
        extracted["preferred_style"] = "Theory-first"

    return extracted


def is_vague_request(message: str) -> bool:
    """Detect whether a student's request lacks enough context to begin coaching directly."""
    clean = sanitize_text(message, 600).lower()
    if not clean:
        return True
    cues = extract_cues_from_message(clean)
    word_count = len(clean.split())
    vague_phrases = (
        "help me prepare",
        "prepare for interview",
        "placement prep",
        "coach me",
        "i need help",
        "start",
        "hi",
        "hello",
    )
    if any(p in clean for p in vague_phrases) and len(cues) < 2:
        return True
    if word_count <= 10 and len(cues) < 2:
        return True
    return len(cues) < 2


class Questioner:
    """Asks targeted follow-up questions before assuming, skipping already-known facts."""

    def analyze_request(self, message: str, profile: dict[str, Any]) -> dict[str, Any]:
        clean_msg = sanitize_text(message, 600)
        known = dict(profile.get("known_answers") or {})
        cues = extract_cues_from_message(clean_msg)

        skipped_keys: list[str] = []
        questions_to_ask: list[dict[str, Any]] = []

        for q in INTAKE_QUESTIONS:
            key = q["key"]
            if known.get(key) is not None and str(known.get(key)).strip() != "":
                skipped_keys.append(key)
                continue
            if key in cues:
                continue
            questions_to_ask.append(q)

        # Keep clarifying prompts crisp: ask at most 3 follow-ups per turn
        questions_to_ask = questions_to_ask[:3]
        skipped_count = len(skipped_keys)

        skipped_message = ""
        if skipped_count > 0:
            skipped_message = (
                f"Skipped {skipped_count} question{'s' if skipped_count != 1 else ''} "
                "because I remember your answers"
            )

        vague = is_vague_request(clean_msg)
        needs_clarification = len(questions_to_ask) > 0 and (vague or len(cues) < 2)

        if needs_clarification:
            coach_message = (
                "Before I build your placement plan, let me quickly confirm a few details "
                "(pick a chip or type your own):"
            )
        else:
            coach_message = (
                "Got everything I need from your profile — building your 5-stage placement roadmap now."
            )

        return {
            "is_vague": vague,
            "needs_clarification": needs_clarification,
            "questions": questions_to_ask,
            "skipped_count": skipped_count,
            "skipped_keys": skipped_keys,
            "skipped_message": skipped_message,
            "extracted_cues": cues,
            "coach_message": coach_message,
        }

    @staticmethod
    def parse_intake_submission(answers: dict[str, Any]) -> dict[str, Any]:
        """Normalize chip or free-text intake answers into bounded profile/session fields."""
        normalized: dict[str, Any] = {}
        if "target_role" in answers and answers["target_role"]:
            raw_role = sanitize_text(answers["target_role"], 60)
            cues = extract_cues_from_message(raw_role)
            normalized["target_role"] = cues.get("target_role", raw_role.title())

        if "days_left" in answers and answers["days_left"] is not None:
            raw_days = str(answers["days_left"]).strip()
            digits = re.findall(r"\d+", raw_days)
            if digits:
                normalized["days_left"] = max(1, min(365, int(digits[0])))

        if "weakest_area" in answers and answers["weakest_area"]:
            normalized["weakest_area"] = sanitize_text(answers["weakest_area"], 80)

        if "preferred_style" in answers and answers["preferred_style"]:
            raw_style = sanitize_text(answers["preferred_style"], 60)
            normalized["preferred_style"] = raw_style

        return normalized
