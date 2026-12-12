"""Follow-up: a LinkedIn note and an email for someone you met."""
import streamlit as st

from dutha.followup import LINKEDIN_LIMIT, make_followup
from dutha.ui import api_key_toggle, events_or_stop, pick_event, profile

st.set_page_config(page_title="Follow up - Dutha", page_icon="🤝", layout="wide")
st.title("🤝 Follow up")
st.caption("Met someone good? Send a note while they still remember you.")

events = events_or_stop()
me = profile()
event = pick_event(events, key="followup_event")
person = st.text_input("Who did you meet?", placeholder="e.g. Priya Shah")
note = st.text_area("A note about them", height=100,
                    placeholder="e.g. ML engineer at a fintech startup; talked about evaluating LLM agents; "
                                "she said they hire interns in spring")
api_key = api_key_toggle()

if st.button("✍️ Draft my follow-up", type="primary", disabled=not person.strip()):
    with st.spinner("Drafting..."):
        try:
            st.session_state["followup_result"] = make_followup(event, person, note, me, api_key)
        except Exception as exc:  # show the problem instead of crashing the page
            st.error(f"Couldn't draft messages: {exc}")

if "followup_result" in st.session_state:
    out, source = st.session_state["followup_result"]
    if source == "template":
        st.caption("Template version. Turn on **Use Claude** for messages written by Claude.")
    st.subheader("LinkedIn connection note")
    st.code(out.linkedin_message, language=None, wrap_lines=True)
    st.caption(f"{len(out.linkedin_message)}/{LINKEDIN_LIMIT} characters · use the copy icon")
    st.subheader("Follow-up email")
    st.text_input("Subject", out.email_subject, disabled=True)
    st.code(out.email_body, language=None, wrap_lines=True)
    st.caption("Check the details before sending: Dutha only knows what you wrote in the note.")
