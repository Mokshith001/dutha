"""Builds a .ics calendar file so users can add chosen events to their calendar."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib

from .models import Event


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def build_ics(events: list[Event]) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Dutha//Event Finder//EN",
        "CALSCALE:GREGORIAN",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for e in events:
        if e.start is None:
            continue
        end = e.end or e.start + timedelta(hours=2)
        uid = hashlib.md5(f"{e.name}{e.start}".encode()).hexdigest() + "@dutha"
        desc_parts = []
        if e.what_you_gain:
            desc_parts.append("What you'll gain: " + "; ".join(e.what_you_gain))
        if e.networking_tip:
            desc_parts.append("Tip: " + e.networking_tip)
        if e.url:
            desc_parts.append(e.url)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_fmt(e.start.replace(tzinfo=None))}",
            f"DTEND:{_fmt(end.replace(tzinfo=None))}",
            f"SUMMARY:{_escape(e.name)}",
            f"LOCATION:{_escape(e.location or '')}",
            f"DESCRIPTION:{_escape(chr(10).join(desc_parts))}",
        ]
        if e.url:
            lines.append(f"URL:{e.url}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
