"""Search limits, so visitors to a public deployment can't drain the API credit.

- Per session: at most config.SEARCHES_PER_SESSION searches (tracked in st.session_state).
- Per server: at most config.SEARCHES_PER_DAY searches a day across all visitors,
  because a visitor can start a new session just by refreshing the page.
  This counter lives in memory, so it resets if the app restarts.
"""
from __future__ import annotations

import threading
from datetime import date

from . import config

_lock = threading.Lock()
_day = date.today()
_count = 0


def searches_left_today() -> int:
    with _lock:
        return max(0, config.SEARCHES_PER_DAY - (_count if _day == date.today() else 0))


def use_daily_search() -> bool:
    """Count one search against today's server-wide limit. False if the limit is reached."""
    global _day, _count
    with _lock:
        if _day != date.today():
            _day, _count = date.today(), 0
        if _count >= config.SEARCHES_PER_DAY:
            return False
        _count += 1
        return True


def session_searches_left(session_state) -> int:
    return max(0, config.SEARCHES_PER_SESSION - session_state.get("searches_used", 0))


def use_session_search(session_state) -> None:
    session_state["searches_used"] = session_state.get("searches_used", 0) + 1
