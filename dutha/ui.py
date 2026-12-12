"""Small helpers shared by the Streamlit pages in pages/."""
from __future__ import annotations

import os

import streamlit as st
from dotenv import load_dotenv

from .models import Event
from .profile import RegistrationProfile, load_profile


def events_or_stop() -> list[Event]:
    """Events from the main page's last search, or a message and stop."""
    events = st.session_state.get("events") or []
    if not events:
        st.info("Run a search on the main page first.")
        st.stop()
    return events


def profile() -> RegistrationProfile:
    """The saved profile (profile.json), preferring the copy edited this session."""
    return st.session_state.get("reg_profile") or load_profile()


def api_key_toggle() -> str:
    """Returns the API key to use, or "" for demo mode (templates, no API calls)."""
    load_dotenv()
    key = os.getenv("ANTHROPIC_API_KEY", "")
    use = st.toggle("Use Claude", value=bool(key), disabled=not key,
                    help="Off, or with no API key in .env, Dutha uses a simple template instead.")
    if not use:
        st.caption("Demo mode: using a template, no API calls.")
    return key if use else ""


def event_label(e: Event) -> str:
    when = e.start.strftime("%a %d %b, %H:%M") if e.start else "date unknown"
    return f"{e.name} ({when})"


def pick_event(events: list[Event], key: str) -> Event:
    i = st.selectbox("Event", range(len(events)), format_func=lambda i: event_label(events[i]), key=key)
    return events[i]
