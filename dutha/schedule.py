"""Checks events against the user's free time and budget."""
from __future__ import annotations

from datetime import datetime, timedelta

from .models import Event, TimeWindow, UserProfile

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def describe_windows(windows: list[TimeWindow]) -> str:
    if not windows:
        return "any time"
    return "; ".join(
        f"{WEEKDAYS[w.weekday]} {w.start.strftime('%H:%M')}-{w.end.strftime('%H:%M')}"
        for w in windows
    )


def fits_schedule(event: Event, windows: list[TimeWindow]) -> bool | None:
    """True if the event sits inside a free window, None if we can't tell."""
    if event.start is None:
        return None
    if not windows:
        return True
    start = event.start.replace(tzinfo=None)
    end = (event.end or event.start + timedelta(hours=2)).replace(tzinfo=None)
    if end.date() != start.date():
        # Multi-day event (e.g. a hackathon): check the first day only.
        end = datetime.combine(start.date(), end.time()) if end.time() > start.time() else start + timedelta(hours=2)
    for w in windows:
        if w.weekday == start.weekday() and w.start <= start.time() and end.time() <= w.end:
            return True
    return False


def annotate(events: list[Event], profile: UserProfile) -> list[Event]:
    for e in events:
        e.fits_schedule = fits_schedule(e, profile.free_windows)
        total = e.total_cost_gbp
        e.within_budget = None if total is None else total <= profile.max_budget_gbp + 1e-9
    # Best first: fits schedule, within budget, then fit score
    def key(e: Event):
        return (e.fits_schedule is False, e.within_budget is False, -e.fit_score)
    return sorted(events, key=key)
