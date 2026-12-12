"""Dutha - an AI event finder for networking. Run with: streamlit run app.py"""
from __future__ import annotations

import os
from datetime import date, time, timedelta

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from dutha.agent import find_events, load_sample_events
from dutha.autofill import AutofillResult, attend, window_open
from dutha.ics import build_ics
from dutha.models import EVENT_TYPES, TimeWindow, UserProfile
from dutha.profile import RegistrationProfile, load_profile, save_profile
from dutha.schedule import WEEKDAYS, annotate

load_dotenv()
st.set_page_config(page_title="Dutha - networking event finder", page_icon="🕊️", layout="wide")

st.title("🕊️ Dutha")
st.caption("Your messenger for networking: tell it when you're free, it finds events worth going to.")

# ---------- Sidebar: who you are ----------
with st.sidebar:
    st.header("About you")
    city = st.text_input("Where are you based?", "")
    max_travel = st.selectbox("How far will you travel?",
                              ["same town only", "within 30 minutes", "within 1 hour by train",
                               "anywhere in London", "online only"], index=2)
    interests = st.multiselect(
        "Interests",
        ["Tech & AI", "Business & startups", "Finance", "Marketing", "Design & creative",
         "Healthcare", "Law", "Engineering", "Education", "Social impact", "Arts & culture"],
        default=["Tech & AI"])
    extra = st.text_input("Anything else? (comma separated)", "")
    if extra:
        interests += [x.strip() for x in extra.split(",") if x.strip()]
    goals = st.multiselect(
        "What do you want from events?",
        ["Find an internship", "Meet engineers in my field", "Learn new skills",
         "Find hackathon teammates", "Practise networking", "Meet founders", "Free food & fun"],
        default=["Find an internship", "Meet engineers in my field"])
    event_types = st.multiselect("Event types", EVENT_TYPES, default=EVENT_TYPES)
    budget = st.slider("Max cost per event (ticket + travel), GBP", 0, 100, 20)
    about_me = st.text_area("One line about you", "")

    st.divider()
    st.header("My profile")
    st.caption("Used to fill in event registration forms. Saved only on this computer (profile.json).")
    if "reg_profile" not in st.session_state:
        st.session_state["reg_profile"] = load_profile()
    saved = st.session_state["reg_profile"]
    with st.form("profile_form", border=False):
        full_name = st.text_input("Full name", saved.full_name)
        email = st.text_input("Email", saved.email)
        phone = st.text_input("Phone (optional)", saved.phone)
        university = st.text_input("University", saved.university)
        course = st.text_input("Course", saved.course)
        year = st.text_input("Year (e.g. Final year, 2nd year)", saved.year)
        linkedin_url = st.text_input("LinkedIn URL", saved.linkedin_url)
        github_url = st.text_input("GitHub URL", saved.github_url)
        bio = st.text_area("Short bio", saved.bio, height=80)
        if st.form_submit_button("Save profile", width="stretch"):
            st.session_state["reg_profile"] = RegistrationProfile(
                full_name=full_name.strip(), email=email.strip(), phone=phone.strip(),
                university=university.strip(), course=course.strip(), year=year.strip(),
                linkedin_url=linkedin_url.strip(), github_url=github_url.strip(), bio=bio.strip())
            save_profile(st.session_state["reg_profile"])
            st.success("Profile saved.")
    reg_profile = st.session_state["reg_profile"]

    st.divider()
    api_key = st.text_input("Anthropic API key", value=os.getenv("ANTHROPIC_API_KEY", ""), type="password")
    demo = st.toggle("Demo mode (sample events, no API calls)", value=not bool(api_key))

# ---------- Main: when you're free ----------
st.subheader("1. When are you free?")
c1, c2 = st.columns(2)
start_date = c1.date_input("From", date.today())
end_date = c2.date_input("To", date.today() + timedelta(days=14))

default_free = pd.DataFrame({
    "Day": WEEKDAYS,
    "Free": [False, False, True, True, False, True, True],
    "From": [time(18, 0)] * 5 + [time(10, 0)] * 2,
    "To": [time(22, 0)] * 5 + [time(20, 0)] * 2,
})
free = st.data_editor(
    default_free, hide_index=True, width="stretch",
    column_config={
        "Day": st.column_config.TextColumn(disabled=True),
        "Free": st.column_config.CheckboxColumn(),
        "From": st.column_config.TimeColumn(format="HH:mm"),
        "To": st.column_config.TimeColumn(format="HH:mm"),
    },
    key="free_table",
)
windows = [
    TimeWindow(weekday=i, start=row["From"], end=row["To"])
    for i, row in free.iterrows() if row["Free"] and row["From"] and row["To"]
]

profile = UserProfile(
    city=city, max_travel=max_travel, start_date=start_date, end_date=end_date,
    free_windows=windows, interests=interests, goals=goals, event_types=event_types,
    max_budget_gbp=float(budget), about_me=about_me,
)

# ---------- Run the agent ----------
st.subheader("2. Find events")
if st.button("🔎 Send Dutha out", type="primary", width="stretch"):
    if demo:
        events = load_sample_events()
        st.info("Demo mode: these are made-up sample events. Add an API key for real ones.")
    else:
        with st.status("Dutha is searching the web...", expanded=True) as status:
            try:
                events = find_events(profile, api_key=api_key, on_progress=status.write)
                status.update(label=f"Found {len(events)} events", state="complete")
            except Exception as exc:  # show the error instead of crashing the app
                status.update(label="Something went wrong", state="error")
                st.error(str(exc))
                events = []
    st.session_state["events"] = annotate(events, profile)

events = st.session_state.get("events", [])

# ---------- Results ----------
def show_autofill(res: AutofillResult, i: int) -> None:
    show = {"filled": st.success, "no_form": st.warning, "login": st.warning,
            "blocked": st.warning, "error": st.error}.get(res.status, st.info)
    show(res.message)
    if res.filled:
        st.markdown("**Filled in**")
        st.dataframe(pd.DataFrame(res.filled).rename(columns=str.capitalize),
                     hide_index=True, width="stretch", key=f"filled_{i}")
    if res.skipped:
        st.markdown("**Skipped**")
        st.dataframe(pd.DataFrame(res.skipped).rename(columns=str.capitalize),
                     hide_index=True, width="stretch", key=f"skipped_{i}")
    if res.show_copy_box and res.copy_text:
        with st.expander("📋 Copy my details", expanded=res.status != "filled"):
            st.caption("Paste these into the form yourself (use the copy icon).")
            st.code(res.copy_text, language=None, wrap_lines=True)



if events:
    st.subheader("3. Your picks")
    chosen = []
    for i, e in enumerate(events):
        with st.container(border=True):
            top_l, top_r = st.columns([4, 1])
            top_l.markdown(f"### {e.name}")
            top_r.metric("Fit", f"{e.fit_score}/100")

            when = e.start.strftime("%a %d %b, %H:%M") if e.start else "Date not found"
            badges = []
            if e.fits_schedule is True:
                badges.append(":green-badge[Fits your free time]")
            elif e.fits_schedule is False:
                badges.append(":orange-badge[Clashes with your schedule]")
            if e.within_budget is True:
                badges.append(":green-badge[Within budget]")
            elif e.within_budget is False:
                badges.append(":red-badge[Over budget]")
            if e.event_type:
                badges.append(f":violet-badge[{e.event_type}]")
            if e.format:
                badges.append(f":blue-badge[{e.format}]")
            st.markdown(f"📅 **{when}** · 📍 {e.location or 'TBC'}  \n" + " ".join(badges))

            a, b = st.columns(2)
            with a:
                st.markdown("**What you'll gain**")
                for g in e.what_you_gain:
                    st.markdown(f"- {g}")
                if e.who_you_will_meet:
                    st.markdown(f"**Who you'll meet:** {e.who_you_will_meet}")
            with b:
                total = e.total_cost_gbp
                st.markdown("**Cost**")
                st.markdown(
                    f"- Ticket: {'unknown' if e.ticket_cost_gbp is None else f'£{e.ticket_cost_gbp:.2f}'}\n"
                    f"- Travel (est.): {'unknown' if e.travel_cost_gbp is None else f'£{e.travel_cost_gbp:.2f}'}\n"
                    f"- **Total: {'unknown' if total is None else f'£{total:.2f}'}**")
                if e.cost_notes:
                    st.caption(e.cost_notes)
            if e.why_it_fits:
                st.markdown(f"**Why it fits you:** {e.why_it_fits}")
            if e.networking_tip:
                st.info(f"💡 {e.networking_tip}")
            l, m, r = st.columns([1, 1, 1])
            if e.url:
                l.link_button("Open event page", e.url)
            again = window_open(e) and f"autofill_{i}" in st.session_state
            if m.button("🔁 Scan & fill again" if again else "✍️ I want to attend", key=f"attend_{i}",
                        disabled=not e.url, help="Opens the registration page in a browser window and "
                        "fills in your details. Dutha never submits or pays."):
                if reg_profile.is_empty():
                    st.warning("Add your name and email under **My profile** in the sidebar first.")
                else:
                    with st.spinner("Opening the registration page and filling it in..."):
                        st.session_state[f"autofill_{i}"] = attend(
                            e, reg_profile, api_key="" if demo else api_key)
                    st.rerun()  # redraw so the button switches to "Scan & fill again"
            if r.checkbox("Add to my plan", key=f"pick_{i}"):
                chosen.append(e)
            if f"autofill_{i}" in st.session_state:
                show_autofill(st.session_state[f"autofill_{i}"], i)

    if chosen:
        st.download_button(
            f"📆 Download {len(chosen)} event(s) to my calendar (.ics)",
            data=build_ics(chosen), file_name="dutha_plan.ics", mime="text/calendar",
            type="primary", width="stretch")
