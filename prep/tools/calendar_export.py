"""RFC 5545 .ics study calendar generator from a PrepPilot roadmap."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _escape_ics(text: str) -> str:
    return (
        str(text)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def create_ics(roadmap: dict[str, Any]) -> str:
    """Generate a valid iCalendar (.ics) string for the roadmap daily plan."""
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    role = roadmap.get("target_role", "Placement")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//PrepPilot//Placement Coach//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape_ics(f'PrepPilot {role} Study Plan')}",
    ]

    for item in roadmap.get("daily_plan", []):
        day_no = int(item.get("day", 1))
        date_str = str(item.get("date", "2026-12-12")).replace("-", "")
        stage_name = item.get("stage_name", f"Stage {item.get('stage', 1)}")
        focus = item.get("focus", "Interview Practice")
        task = item.get("task", "Practice 2 placement questions.")
        duration = int(item.get("duration_minutes", 30))
        summary = f"PrepPilot Day {day_no}: {stage_name} ({focus})"
        uid = f"preppilot-day-{day_no}-{date_str}@preppilot.local"

        end_hour = 18 + (duration // 60)
        end_min = duration % 60
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{dtstamp}",
                f"DTSTART:{date_str}T180000Z",
                f"DTEND:{date_str}T{end_hour:02d}{end_min:02d}00Z",
                f"SUMMARY:{_escape_ics(summary)}",
                f"DESCRIPTION:{_escape_ics(task)}",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
