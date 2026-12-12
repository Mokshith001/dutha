"""Prep me: a 30-second intro, questions to ask, who to look for, what to research."""
import streamlit as st

from dutha.prep import make_prep
from dutha.ui import api_key_toggle, events_or_stop, pick_event, profile

st.set_page_config(page_title="Prep me - Dutha", page_icon="🎤", layout="wide")
st.title("🎤 Prep me")
st.caption("Walk in ready: an intro that fits the event, questions worth asking, and who to find.")

events = events_or_stop()
me = profile()
event = pick_event(events, key="prep_event")
api_key = api_key_toggle()
if me.is_empty():
    st.warning("Your profile is empty, so the intro will be generic. Fill in **My profile** on the main page.")

cache_key = f"prep::{event.url or event.name}::{bool(api_key)}"
if st.button("✨ Prep me for this event", type="primary"):
    with st.spinner("Writing your prep notes..."):
        try:
            st.session_state[cache_key] = make_prep(event, me, api_key)
        except Exception as exc:  # show the problem instead of crashing the page
            st.error(f"Couldn't write prep notes: {exc}")

if cache_key in st.session_state:
    pack, source = st.session_state[cache_key]
    if source == "template":
        st.caption("Template version. Turn on **Use Claude** for notes tailored by Claude.")
    st.subheader("Your 30-second intro")
    st.code(pack.intro, language=None, wrap_lines=True)
    st.subheader("3 questions to ask")
    for i, q in enumerate(pack.questions, 1):
        st.markdown(f"{i}. {q}")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Who to look for")
        st.write(pack.who_to_look_for)
    with c2:
        st.subheader("Research beforehand")
        st.write(pack.research)
