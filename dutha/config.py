"""Settings that differ between running locally and on Streamlit Community Cloud.

Each setting is read from the environment (.env locally) first, then from
st.secrets (the Secrets box on Streamlit Community Cloud).
"""
from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

load_dotenv()


def setting(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st
        value = st.secrets.get(name)  # raises if there is no secrets file at all
    except Exception:
        value = None
    return str(value) if value not in (None, "") else default


def api_key() -> str:
    return setting("ANTHROPIC_API_KEY")


def is_hosted() -> bool:
    """True on a server (e.g. Streamlit Community Cloud) rather than the user's own computer.

    Set DUTHA_HOSTED=true/false to force it. Otherwise a Linux machine with no display
    is treated as a server, which is what Streamlit Community Cloud is.
    """
    forced = setting("DUTHA_HOSTED").strip().lower()
    if forced in ("1", "true", "yes"):
        return True
    if forced in ("0", "false", "no"):
        return False
    return sys.platform.startswith("linux") and not os.getenv("DISPLAY") and not os.getenv("WAYLAND_DISPLAY")


def int_setting(name: str, default: int) -> int:
    try:
        return int(setting(name, str(default)))
    except ValueError:
        return default


SEARCHES_PER_SESSION = int_setting("DUTHA_SEARCHES_PER_SESSION", 3)
SEARCHES_PER_DAY = int_setting("DUTHA_SEARCHES_PER_DAY", 30)  # across all visitors, per server
