"""Small helpers shared by the Streamlit pages in pages/."""
from __future__ import annotations

import streamlit as st

from . import config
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
    """This session's profile; locally falls back to profile.json (never when hosted)."""
    saved = st.session_state.get("reg_profile")
    if saved is not None:
        return saved
    return RegistrationProfile() if config.is_hosted() else load_profile()


def api_key_or_stop() -> str:
    """The API key from .env or st.secrets, or a clear error and stop."""
    key = config.api_key()
    if not key:
        st.error("No Anthropic API key found. Add `ANTHROPIC_API_KEY=...` to the `.env` file "
                 "(or the app's Secrets on Streamlit Community Cloud), then restart Dutha.")
        st.stop()
    return key


def event_label(e: Event) -> str:
    when = e.start.strftime("%a %d %b, %H:%M") if e.start else "date unknown"
    return f"{e.name} ({when})"


def pick_event(events: list[Event], key: str) -> Event:
    i = st.selectbox("Event", range(len(events)), format_func=lambda i: event_label(events[i]), key=key)
    return events[i]
