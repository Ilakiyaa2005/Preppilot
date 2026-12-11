"""Learner Profile state, bounded validation, and deterministic rule engine."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from prep.config import (
    ANSWER_LENGTHS,
    DEFAULT_PROFILE,
    DIFFICULTY_MAX,
    DIFFICULTY_MIN,
    EXPLANATION_STYLES,
    FEEDBACK_TAGS,
    PACES,
)
from prep.db import Database, sanitize_text

ALLOWED_KNOWN_KEYS = {
    "target_role",
    "days_left",
    "weakest_area",
    "preferred_style",
    "asked_question_ids",
}


def bound_profile_value(key: str, value: Any) -> Any:
    """Validate and enforce strict bounds for a Learner Profile key."""
    if key == "answer_length":
        val = str(value).strip().lower()
        if val not in ANSWER_LENGTHS:
            raise ValueError(f"Invalid answer_length '{value}'. Must be one of {ANSWER_LENGTHS}.")
        return val
    if key == "difficulty":
        try:
            num = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid difficulty '{value}'. Must be integer 1..5.") from exc
        return max(DIFFICULTY_MIN, min(DIFFICULTY_MAX, num))
    if key == "explanation_style":
        val = str(value).strip().lower()
        if val not in EXPLANATION_STYLES:
            raise ValueError(f"Invalid explanation_style '{value}'. Must be one of {EXPLANATION_STYLES}.")
        return val
    if key == "pace":
        val = str(value).strip().lower()
        if val not in PACES:
            raise ValueError(f"Invalid pace '{value}'. Must be one of {PACES}.")
        return val
    if key == "weak_topics":
        if not isinstance(value, list):
            raise ValueError("weak_topics must be a list of strings.")
        cleaned: list[str] = []
        for item in value:
            s = sanitize_text(item, 60)
            if s and s not in cleaned:
                cleaned.append(s)
        return cleaned[:5]
    if key == "known_answers":
        if not isinstance(value, dict):
            raise ValueError("known_answers must be a dict.")
        out: dict[str, Any] = {}
        for k, v in value.items():
            if k not in ALLOWED_KNOWN_KEYS:
                continue
            if k == "days_left":
                try:
                    out[k] = max(1, min(365, int(v)))
                except (TypeError, ValueError):
                    continue
            elif k == "asked_question_ids":
                if isinstance(v, list):
                    out[k] = [sanitize_text(x, 40) for x in v if sanitize_text(x, 40)][:200]
            else:
                s = sanitize_text(v, 80)
                if s:
                    out[k] = s
        return out
    raise ValueError(f"Unknown profile key: {key}")


class ProfileEngine:
    """Manages Learner Profile persistence, deterministic rules, and explanations."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.ensure_initialized()

    def ensure_initialized(self) -> None:
        rows = self.db.get_profile_rows()
        for key, default_val in DEFAULT_PROFILE.items():
            if key not in rows:
                self.db.upsert_profile_key(key, deepcopy(default_val), [])

    def get_profile(self) -> dict[str, Any]:
        self.ensure_initialized()
        rows = self.db.get_profile_rows()
        profile: dict[str, Any] = {}
        meta: dict[str, Any] = {}
        for key in DEFAULT_PROFILE:
            row = rows[key]
            profile[key] = row["value"]
            meta[key] = {
                "caused_by_event_ids": row["caused_by_event_ids"],
                "updated_at": row["updated_at"],
            }
        profile["_meta"] = meta
        return profile

    def set_profile_key(self, key: str, value: Any, caused_by_event_ids: list[Any] | None = None) -> dict[str, Any]:
        bounded = bound_profile_value(key, value)
        causes = caused_by_event_ids if caused_by_event_ids is not None else []
        return self.db.upsert_profile_key(key, bounded, causes)

    def update_profile_manual(self, updates: dict[str, Any], session_no: int = 1) -> dict[str, Any]:
        """Allow the student to edit any bounded profile key manually."""
        self.ensure_initialized()
        changed: list[str] = []
        for key, raw_val in updates.items():
            if key not in DEFAULT_PROFILE:
                continue
            bounded = bound_profile_value(key, raw_val)
            self.db.upsert_profile_key(key, bounded, ["manual_edit"])
            changed.append(f"{key}={bounded}")
        if changed:
            self.db.log_event(
                session_no=session_no,
                step_type="profile_edit",
                tool_name="profile.update_manual",
                summary=f"Student edited profile: {', '.join(changed)}",
                details={"changes": changed},
            )
        return self.get_profile()

    def reset_profile(self, session_no: int = 1) -> dict[str, Any]:
        """Reset all Learner Profile keys to bounded defaults."""
        self.db.clear_profile()
        self.ensure_initialized()
        self.db.log_event(
            session_no=session_no,
            step_type="profile_reset",
            tool_name="profile.reset",
            summary="Learner profile reset to defaults.",
            details={},
        )
        return self.get_profile()

    def update_known_answers(self, updates: dict[str, Any], session_no: int = 1) -> dict[str, Any]:
        """Merge known intake answers or asked question IDs into known_answers."""
        current = self.get_profile()["known_answers"]
        merged = dict(current)
        for k, v in updates.items():
            if k not in ALLOWED_KNOWN_KEYS:
                continue
            if k == "asked_question_ids" and isinstance(v, list):
                existing = list(merged.get("asked_question_ids", []))
                for qid in v:
                    if qid not in existing:
                        existing.append(qid)
                merged["asked_question_ids"] = existing
            elif v is not None and str(v).strip() != "":
                merged[k] = v
        bounded = bound_profile_value("known_answers", merged)
        self.db.upsert_profile_key("known_answers", bounded, ["intake"])
        self.db.log_event(
            session_no=session_no,
            step_type="profile_memory",
            tool_name="profile.update_known_answers",
            summary=f"Remembered intake/question state ({len(bounded)} keys stored).",
            details={"known_answers": bounded},
        )
        return self.get_profile()

    def apply_feedback(
        self,
        session_no: int,
        stage: int,
        tag: str,
        sentiment: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        """Store feedback event and execute deterministic adaptation rules."""
        self.ensure_initialized()
        clean_tag = sanitize_text(tag, 50)
        if clean_tag not in FEEDBACK_TAGS and clean_tag not in ("Thumbs up", "Thumbs down"):
            clean_tag = "Loved it" if sentiment == "up" else "Too hard"

        event = self.db.add_feedback_event(
            session_no=session_no,
            stage=stage,
            tag=clean_tag,
            sentiment=sentiment,
            note=note,
        )
        event_id = event["id"]
        rows = self.db.get_profile_rows()
        events = self.db.list_feedback_events()
        changes: list[dict[str, Any]] = []

        def _record_change(key: str, new_val: Any, cause_ids: list[Any], reason: str) -> None:
            old_val = rows[key]["value"]
            bounded = bound_profile_value(key, new_val)
            self.db.upsert_profile_key(key, bounded, cause_ids)
            change_info = {
                "key": key,
                "from": old_val,
                "to": bounded,
                "caused_by_event_ids": cause_ids,
                "reason": reason,
            }
            changes.append(change_info)
            self.db.log_event(
                session_no=session_no,
                step_type="profile_update",
                tool_name="profile.rule_engine",
                summary=f"{key}: {old_val} -> {bounded} ({reason})",
                details=change_info,
            )

        if clean_tag == "Too long":
            # Count "Too long" events since the last "Too short" event
            since_opposite: list[int] = []
            for ev in reversed(events):
                if ev["tag"] == "Too short":
                    break
                if ev["tag"] == "Too long":
                    since_opposite.append(ev["id"])
            since_opposite.reverse()
            current_len = rows["answer_length"]["value"]
            if len(since_opposite) >= 2 and current_len != "short":
                _record_change(
                    "answer_length",
                    "short",
                    since_opposite,
                    f"Tagged 'Too long' {len(since_opposite)} times (events {since_opposite})",
                )
            elif len(since_opposite) == 1 and current_len == "long":
                _record_change(
                    "answer_length",
                    "medium",
                    since_opposite,
                    f"Tagged 'Too long' once from long (event #{event_id})",
                )
            else:
                self.db.log_event(
                    session_no=session_no,
                    step_type="feedback_recorded",
                    tool_name="profile.rule_engine",
                    summary=f"Recorded 'Too long' (event #{event_id}; {len(since_opposite)}/2 toward short)",
                    details={"event": event},
                )

        elif clean_tag == "Too short":
            since_opposite = []
            for ev in reversed(events):
                if ev["tag"] == "Too long":
                    break
                if ev["tag"] == "Too short":
                    since_opposite.append(ev["id"])
            since_opposite.reverse()
            current_len = rows["answer_length"]["value"]
            if len(since_opposite) >= 2 and current_len != "long":
                _record_change(
                    "answer_length",
                    "long",
                    since_opposite,
                    f"Tagged 'Too short' {len(since_opposite)} times (events {since_opposite})",
                )
            elif len(since_opposite) == 1 and current_len == "short":
                _record_change(
                    "answer_length",
                    "medium",
                    since_opposite,
                    f"Tagged 'Too short' once from short (event #{event_id})",
                )
            else:
                self.db.log_event(
                    session_no=session_no,
                    step_type="feedback_recorded",
                    tool_name="profile.rule_engine",
                    summary=f"Recorded 'Too short' (event #{event_id}; {len(since_opposite)}/2 toward long)",
                    details={"event": event},
                )

        elif clean_tag == "Too easy":
            cur_diff = int(rows["difficulty"]["value"])
            new_diff = min(DIFFICULTY_MAX, cur_diff + 1)
            causes = list(rows["difficulty"]["caused_by_event_ids"]) + [event_id]
            _record_change(
                "difficulty",
                new_diff,
                causes,
                f"Tagged 'Too easy' (event #{event_id})",
            )

        elif clean_tag == "Too hard":
            cur_diff = int(rows["difficulty"]["value"])
            new_diff = max(DIFFICULTY_MIN, cur_diff - 1)
            causes = list(rows["difficulty"]["caused_by_event_ids"]) + [event_id]
            _record_change(
                "difficulty",
                new_diff,
                causes,
                f"Tagged 'Too hard' (event #{event_id})",
            )

        elif clean_tag == "Need an example":
            causes = list(rows["explanation_style"]["caused_by_event_ids"]) + [event_id]
            _record_change(
                "explanation_style",
                "example-first",
                causes,
                f"Tagged 'Need an example' (event #{event_id})",
            )

        elif clean_tag == "Too fast":
            cur_pace = rows["pace"]["value"]
            next_pace = "normal" if cur_pace == "fast" else "slow"
            causes = list(rows["pace"]["caused_by_event_ids"]) + [event_id]
            _record_change(
                "pace",
                next_pace,
                causes,
                f"Tagged 'Too fast' (event #{event_id})",
            )

        else:
            self.db.log_event(
                session_no=session_no,
                step_type="feedback_recorded",
                tool_name="profile.rule_engine",
                summary=f"Recorded '{clean_tag}' (event #{event_id}) — reinforcing current coaching style.",
                details={"event": event},
            )

        return {
            "event": event,
            "changes": changes,
            "profile": self.get_profile(),
        }

    def update_weak_topics_from_answers(self, session_no: int) -> dict[str, Any]:
        """Set weak_topics based on the lowest average rubric score per topic."""
        answers = self.db.list_answers()
        if not answers:
            return self.get_profile()
        topic_totals: dict[str, list[float]] = {}
        topic_answer_ids: dict[str, list[int]] = {}
        for ans in answers:
            scores = ans["scores"]
            avg = (
                float(scores.get("clarity", 2))
                + float(scores.get("structure", 2))
                + float(scores.get("relevance", 2))
                + float(scores.get("confidence", 2))
            ) / 4.0
            topic = ans["topic"]
            topic_totals.setdefault(topic, []).append(avg)
            topic_answer_ids.setdefault(topic, []).append(ans["id"])

        ranked = sorted(
            topic_totals.items(),
            key=lambda kv: (sum(kv[1]) / len(kv[1]), kv[0]),
        )
        weak = [topic for topic, _ in ranked[:2]]
        lowest_topic = ranked[0][0]
        lowest_avg = round(sum(ranked[0][1]) / len(ranked[0][1]), 2)
        cause_ids = topic_answer_ids[lowest_topic]
        self.db.upsert_profile_key("weak_topics", bound_profile_value("weak_topics", weak), cause_ids)
        self.db.log_event(
            session_no=session_no,
            step_type="profile_update",
            tool_name="profile.weak_topic_detector",
            summary=f"Updated weak_topics to {weak} (lowest avg rubric: {lowest_topic} at {lowest_avg}/4)",
            details={"weak_topics": weak, "lowest_avg": lowest_avg, "caused_by_answer_ids": cause_ids},
        )
        return self.get_profile()

    def build_welcome_banner(self, first_name: str, session_no: int) -> str:
        """Create the session start banner explaining adaptations since previous sessions."""
        if session_no <= 1:
            return f"Welcome, {first_name}. Tell me your target role and timeline, and we will build your 5-stage prep plan."
        profile = self.get_profile()
        adaptations: list[str] = []
        if profile["answer_length"] == "short":
            adaptations.append("made answers shorter")
        elif profile["answer_length"] == "long":
            adaptations.append("made answers more detailed")
        if int(profile["difficulty"]) != DEFAULT_PROFILE["difficulty"]:
            adaptations.append(f"set difficulty to {profile['difficulty']}/5")
        if profile["explanation_style"] == "example-first":
            adaptations.append("switched to example-first coaching")
        if profile["pace"] == "slow":
            adaptations.append("slowed down the pace")
        known_count = sum(
            1 for k in ("target_role", "days_left", "weakest_area", "preferred_style")
            if profile["known_answers"].get(k)
        )
        if known_count:
            adaptations.append(f"skipped {known_count} intake question{'s' if known_count != 1 else ''}")
        if not adaptations:
            return f"Welcome back, {first_name}. Ready for Session {session_no} — let's keep building momentum."
        if len(adaptations) == 1:
            joined = adaptations[0]
        else:
            joined = ", ".join(adaptations[:-1]) + ", and " + adaptations[-1]
        return f"Welcome back, {first_name}. Since last time I {joined}."
