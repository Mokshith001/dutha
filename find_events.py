"""Dutha main page: find networking events. Loaded by app.py (streamlit run app.py)."""
from __future__ import annotations

from datetime import date, time, timedelta
from html import escape
from urllib.parse import urlencode

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from dutha import config, limits, location
from dutha.agent import explain_error, find_events
from dutha.autofill import AutofillResult, attend, window_open
from dutha.ics import build_ics
from dutha.models import EVENT_TYPES, TimeWindow, UserProfile
from dutha.profile import STATUSES, RegistrationProfile, load_profile, save_profile
from dutha.schedule import WEEKDAYS, annotate

load_dotenv()
st.set_page_config(page_title="Dutha - networking event finder", page_icon="🕊️", layout="wide")

st.html("""
<style>
.stMainBlockContainer {max-width: 1120px; padding-top: 4rem}
.dutha-hero {
    border-radius: 22px; padding: clamp(24px, 4vw, 44px);
    background: radial-gradient(circle at 95% 130%, transparent 22%, #ffffff16 22.2%,
        transparent 22.5% 31%, #ffffff16 31.2%, transparent 31.5%),
        linear-gradient(115deg, #C8A49F, #D8C4AC);
    color: #3B2F2A;
}
.dutha-hero h1 {display:flex; align-items:center; gap:16px; color:#3B2F2A;
    font-size:clamp(38px, 5vw, 58px); letter-spacing:-.05em; padding:0}
.dutha-logo {background:#3B2F2A; width:1.04em; height:1.04em;
    clip-path:polygon(0 36%,100% 0,64% 100%,45% 57%,79% 21%,36% 49%)}
.dutha-tag {font-size:clamp(18px, 2vw, 24px); color:#3B2F2A; margin-top:6px}
.dutha-steps {display:grid; grid-template-columns:repeat(3,1fr); gap:16px;
    list-style:none; padding:0; margin:0 0 12px}
.dutha-steps li {display:flex; gap:12px; margin:0; font-size:14px; color:#51585d}
.dutha-steps b {display:block; color:#222629; font-size:16px}
.dutha-steps span {background:#C8A49F; color:#3B2F2A; border-radius:50%;
    flex:0 0 34px; height:34px; text-align:center; line-height:34px; font-weight:bold}
.dutha-name {margin:0; padding:0; font-size:1.5rem; line-height:1.25}
.dutha-fit, .dutha-cost div {display:flex; justify-content:space-between; gap:8px}
.dutha-badges {display:flex; flex-wrap:wrap; gap:8px}
.dutha-badges span {border-radius:20px; padding:4px 12px; font-size:14px;
    font-weight:600; background:#EEE4DA; color:#3B2F2A}
.dutha-badges .warning {background:#D8C4AC; color:#3B2F2A}
.dutha-badges .danger {background:#C8A49F; color:#3B2F2A}
.dutha-badges .format {background:white; border:1px solid #D8C4AC; color:#3B2F2A}
.dutha-tip {background:#EEE4DA; border-left:4px solid #C8A49F;
    border-radius:8px; padding:12px 16px; color:#3B2F2A}
.dutha-track {background:#e9ebed; height:9px; border-radius:8px; margin-top:7px}
.dutha-track div {height:100%; border-radius:inherit}
.dutha-cost {padding:16px 18px; background:#f5f6f7; border-radius:14px; font-size:15px}
.dutha-cost div + div {margin-top:8px}
.dutha-cost .leg {font-size:14px; padding-left:4px}
.dutha-cost .label {font-size:13px; font-weight:600; opacity:.75}
.dutha-cost .sub {font-weight:600}
.dutha-cost div:last-child {border-top:1px solid #d6d9db; padding-top:10px;
    font-size:18px; font-weight:700}
@media (max-width:760px) {.dutha-steps {grid-template-columns:1fr}}
</style>
<header class="dutha-hero">
    <h1><span class="dutha-logo" aria-hidden="true"></span>Dutha</h1>
    <div class="dutha-tag">Your messenger for networking</div>
</header>
""")

st.subheader("How it works")
st.html("""
<ol class="dutha-steps">
    <li><span>1</span><div><b>Set your preferences</b>Share your interests, goals and budget in the sidebar.</div></li>
    <li><span>2</span><div><b>Choose your free time</b>Pick dates and tick the days that work.</div></li>
    <li><span>3</span><div><b>Build your plan</b>Compare matches and save picks to your calendar.</div></li>
</ol>
""")


def price(amount: float | None) -> str:
    """£ amount, 'Free' for 0 and 'Unknown' for missing."""
    if amount is None:
        return "Unknown"
    return "Free" if amount == 0 else f"£{amount:.2f}"

LEG_ICONS = {"bus": "🚌", "coach": "🚍", "train": "🚆", "rail": "🚆", "tube": "🚇",
             "underground": "🚇", "overground": "🚆", "dlr": "🚈", "tram": "🚊",
             "walk": "🚶", "ferry": "⛴️", "taxi": "🚕"}


def leg_label(leg) -> str:
    mode = (leg.mode or "").strip()
    icon = next((v for k, v in LEG_ICONS.items() if k in mode.lower()), "🚏")
    text = f"{mode.capitalize() or 'Travel'} to {leg.to}" if leg.to else (mode.capitalize() or "Travel")
    return f"{icon} {escape(text)}"


def money(amount: float) -> str:
    """£11, £3.50 (whole pounds without pence)."""
    return f"£{amount:.0f}" if abs(amount - round(amount)) < 0.005 else f"£{amount:.2f}"


def money_range(lo: float | None, hi: float | None, unknown: str = "Unknown") -> str:
    """'£11–£18', or one amount when both ends match; 'Free' for 0."""
    if lo is None or hi is None:
        return unknown
    if abs(hi - lo) < 0.005:
        return "Free" if hi == 0 else money(hi)
    return f"{money(lo)}–{money(hi)}"


# ---------- Sidebar: who you are ----------
with st.sidebar:
    st.header("About you")
    postcode = st.text_input("Your postcode", placeholder="e.g. AL10 9AB or AL10").strip()
    st.caption("Your postcode is only used for this visit.")
    place = None
    city = ""
    if postcode:
        # Remember this visitor's lookup in their session only (never in a shared cache),
        # so reruns don't call postcodes.io again.
        key = postcode.upper().replace(" ", "")
        found_place = st.session_state.get("postcode_lookup", (None, None))[1] \
            if st.session_state.get("postcode_lookup", (None,))[0] == key else None
        if found_place is None:
            found_place = location.lookup(postcode)
            if not found_place.retry:
                st.session_state["postcode_lookup"] = (key, found_place)
        if found_place.place:
            place = found_place.place
            city = place.label
            # The full postcode is only for the directions links: it stays in this
            # session and is never sent to Claude, saved or logged.
            st.session_state["directions_from"] = found_place.full_postcode or place.outcode
            st.caption(f"📍 {place.label}")
        else:
            st.warning(f"{found_place.error} Check it, or type your town instead.")
            city = st.text_input("Your town", placeholder="e.g. Hatfield").strip()
            st.session_state["directions_from"] = city
    else:
        st.session_state.pop("directions_from", None)
        st.session_state.pop("postcode_lookup", None)
    max_travel = st.selectbox("How far will you travel?",
                              ["same town only", "within 30 minutes", "within 1 hour by train",
                               "anywhere in London", "online only"], index=2)
    interests = st.multiselect(
        "Interests",
        ["Tech & AI", "Business & startups", "Finance", "Marketing", "Design & creative",
         "Healthcare", "Law", "Engineering", "Education", "Social impact", "Arts & culture"])
    extra = st.text_input("Anything else? (comma separated)", "")
    if extra:
        interests += [x.strip() for x in extra.split(",") if x.strip()]
    goals = st.multiselect(
        "What do you want from events?",
        ["Find an internship", "Meet engineers in my field", "Learn new skills",
         "Find hackathon teammates", "Practise networking", "Meet founders", "Free food & fun"])
    event_types = st.multiselect("Event types", EVENT_TYPES, default=EVENT_TYPES)
    budget = st.slider("Max cost per event (ticket + travel), GBP", 0, 100, 20)
    about_me = st.text_area("One line about you",
                            placeholder="e.g. Final-year CS student looking for internships").strip()

    st.divider()
    st.header("My profile")
    # Hosted, profile.json would be shared by every visitor: keep it in this session only.
    hosted = config.is_hosted()
    st.caption("Used for Prep me, Follow up and registration forms. Kept only for this visit, "
               "never saved on the server." if hosted else
               "Used to fill in event registration forms. Saved only on this computer (profile.json).")
    if "reg_profile" not in st.session_state:
        st.session_state["reg_profile"] = RegistrationProfile() if hosted else load_profile()
    saved = st.session_state["reg_profile"]
    # Outside the form so the fields below switch as soon as it changes.
    if "status_select" not in st.session_state:  # start from the saved profile, once
        st.session_state["status_select"] = saved.status if saved.status in STATUSES else None
    status = st.selectbox("I am a...", STATUSES, key="status_select", placeholder="Choose one")
    if (status or "") != saved.status:
        saved = st.session_state["reg_profile"] = saved.model_copy(update={"status": status or ""})
        if not hosted:
            save_profile(saved)
    with st.form("profile_form", border=False):
        full_name = st.text_input("Full name", saved.full_name)
        email = st.text_input("Email", saved.email)
        phone = st.text_input("Phone (optional)", saved.phone)
        university, course, year = saved.university, saved.course, saved.year
        industry, job_title, company = saved.industry, saved.job_title, saved.company
        if saved.is_student:
            university = st.text_input("University (optional)", saved.university)
            course = st.text_input("Course (optional)", saved.course)
            year = st.text_input("Year (optional, e.g. Final year, 2nd year)", saved.year)
        else:
            industry = st.text_input("Field or industry", saved.industry,
                                     placeholder="e.g. Finance, Healthcare, Software")
            job_title = st.text_input("Job title (optional)", saved.job_title)
            company = st.text_input("Company (optional)", saved.company)
        linkedin_url = st.text_input("LinkedIn URL", saved.linkedin_url)
        github_url = st.text_input("GitHub URL", saved.github_url)
        bio = st.text_area("Short bio", saved.bio, height=80)
        if st.form_submit_button("Save profile", width="stretch"):
            st.session_state["reg_profile"] = RegistrationProfile(
                full_name=full_name.strip(), email=email.strip(), phone=phone.strip(),
                status=saved.status,
                university=university.strip(), course=course.strip(), year=year.strip(),
                industry=industry.strip(), job_title=job_title.strip(), company=company.strip(),
                linkedin_url=linkedin_url.strip(), github_url=github_url.strip(), bio=bio.strip())
            if not hosted:
                save_profile(st.session_state["reg_profile"])
            st.success("Profile saved for this visit." if hosted else "Profile saved.")
    reg_profile = st.session_state["reg_profile"]

api_key = config.api_key()  # .env locally, st.secrets on Streamlit Community Cloud

# ---------- Main: when you're free ----------
st.subheader("When are you free?")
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
    city=city,
    **({"town": place.town, "district": place.district,
        "latitude": place.latitude, "longitude": place.longitude} if place else {}),
    max_travel=max_travel, start_date=start_date, end_date=end_date,
    free_windows=windows, interests=interests, goals=goals, event_types=event_types,
    max_budget_gbp=float(budget), about_me=about_me,
    status=reg_profile.status, field=reg_profile.field,
)

# ---------- Run the agent ----------
left = limits.session_searches_left(st.session_state)
if not api_key:
    st.error("No Anthropic API key found. Add `ANTHROPIC_API_KEY=...` to the `.env` file "
             "(or the app's Secrets on Streamlit Community Cloud), then restart Dutha.")
elif left == 0:
    st.warning(f"You've used all {config.SEARCHES_PER_SESSION} searches for this visit. "
               "Your results are still here, and Prep me, Follow up and My plan still work.")
elif not city:
    st.info("Fill in **Your postcode** in the sidebar (or your town) to find events near you.")
else:
    st.caption(f"{left} of {config.SEARCHES_PER_SESSION} searches left for this visit.")
if st.button("Find my events", type="primary", width="stretch",
             disabled=not api_key or left == 0 or not city):
    st.session_state.pop("search_error", None)
    if not limits.use_daily_search():
        st.session_state["search_error"] = ("Dutha has reached today's search limit for everyone "
                                            "using this site. Please try again tomorrow.")
    else:
        limits.use_session_search(st.session_state)
        with st.status("Dutha is searching the web... (usually 1-2 minutes)", expanded=True) as status:
            try:
                stats = {}
                found = find_events(profile, api_key=api_key, on_progress=status.write, stats=stats)
                st.session_state["left_out"] = stats.get("left_out", 0)
                st.session_state["events"] = annotate(found, profile)
                status.update(label=f"Found {len(found)} event(s)", state="complete", expanded=False)
            except Exception as exc:  # never fall back to fake events: say what went wrong
                st.session_state["events"] = []
                st.session_state["left_out"] = 0
                st.session_state["search_error"] = explain_error(exc)
                status.update(label="Search failed", state="error", expanded=False)
        st.session_state["searched"] = True
    st.rerun()  # redraw the "searches left" line and button state

events = st.session_state.get("events", [])
if st.session_state.get("search_error"):
    st.error(st.session_state["search_error"])
elif st.session_state.get("searched") and not events:
    st.info("Dutha couldn't confirm any events for these dates and interests. Try a wider "
            "date range, more interests, a bigger budget, or travelling further.")
if not st.session_state.get("search_error") and st.session_state.get("left_out"):
    n = st.session_state["left_out"]
    st.caption(f"{n} event{' was' if n == 1 else 's were'} left out because their details "
               "couldn't be confirmed.")

# ---------- Results ----------
def is_online(e) -> bool:
    fmt = (e.format or "").lower()
    if "person" in fmt or "hybrid" in fmt:
        return False
    return "online" in fmt or "virtual" in fmt or (e.location or "").strip().lower() in ("online", "virtual")


def directions_url(origin: str, destination: str) -> str:
    return "https://www.google.com/maps/dir/?" + urlencode(
        {"api": 1, "origin": origin, "destination": destination, "travelmode": "transit"})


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
    st.subheader("Your picks")
    chosen = []
    for i, e in enumerate(events):
        with st.container(border=True):
            top_l, top_r = st.columns([3, 1], vertical_alignment="center")
            top_l.html(f'<h3 class="dutha-name">{escape(e.name)}</h3>')
            score = max(0, min(100, e.fit_score))
            colour = "#8E6460" if score >= 80 else "#C8A49F" if score >= 60 else "#D8C4AC"
            top_r.html(f"""
                <div class="dutha-fit"><b>Fit</b><strong>{score}/100</strong></div>
                <div class="dutha-track" role="progressbar" aria-label="Event fit"
                     aria-valuenow="{score}" aria-valuemin="0" aria-valuemax="100">
                    <div style="width:{score}%; background:{colour}"></div>
                </div>
            """)

            when = e.start.strftime("%a %d %b, %H:%M") if e.start else "Date not found"
            incomplete = e.ticket_cost_gbp is None or e.travel_cost_gbp is None
            badges = []
            if e.fits_schedule is True:
                badges.append("<span>Fits your free time</span>")
            elif e.fits_schedule is False:
                badges.append('<span class="warning">Clashes with your schedule</span>')
            if e.within_budget is False:  # even the low end is over budget
                badges.append('<span class="danger">Over budget</span>')
            elif e.may_be_over_budget:  # low end fits, high end doesn't
                badges.append('<span class="warning">May be over budget</span>')
            elif incomplete:
                badges.append('<span class="warning">Cost incomplete</span>')
            elif e.within_budget is True:
                badges.append("<span>Within budget</span>")
            if e.format:
                badges.append(f'<span class="format">{escape(e.format)}</span>')
            if e.event_type:
                badges.append(f'<span class="format">{escape(e.event_type)}</span>')
            st.markdown(f"📅 **{when}** · 📍 {e.location or 'TBC'}")
            if badges:
                st.html(f'<div class="dutha-badges">{"".join(badges)}</div>')

            a, b = st.columns([3, 2])
            with a:
                st.markdown("**What you'll gain**")
                for g in e.what_you_gain:
                    st.markdown(f"- {g}")
                if e.who_you_will_meet:
                    st.markdown(f"**Who you'll meet:** {e.who_you_will_meet}")
            with b:
                travel_range = money_range(e.travel_cost_min, e.travel_cost_max)
                if e.ticket_cost_gbp is None and e.travel_cost_min is None:
                    total = "Unknown"
                elif e.ticket_cost_gbp is None:
                    total = f"{travel_range} + ticket" if e.travel_cost_max else "Unknown"
                elif e.travel_cost_min is None:
                    total = f"{price(e.ticket_cost_gbp)} + travel"
                else:
                    total = money_range(e.total_min, e.total_max)
                if e.travel_legs:
                    legs = "".join(
                        f'<div class="leg">{leg_label(leg)} '
                        f'<span>{money_range(leg.cost_min, leg.cost_max, unknown="?")}</span></div>'
                        for leg in e.travel_legs)
                    travel = (f'<div class="label">Travel, return (estimated)</div>{legs}'
                              f'<div class="sub">Travel total <b>{travel_range}</b></div>')
                else:
                    travel = f'<div>Travel (estimated) <b>{travel_range}</b></div>'
                st.html(f"""
                    <div class="dutha-cost">
                        {travel}
                        <div>Ticket <b>{price(e.ticket_cost_gbp)}</b></div>
                        <div>Total <span>{escape(total)}</span></div>
                    </div>
                """)
                if e.cost_notes:
                    st.caption(e.cost_notes)
            if e.why_it_fits:
                st.markdown(f"**Why it fits you:** {e.why_it_fits}")
            if e.networking_tip:
                st.html(f'<div class="dutha-tip"><b>Networking tip</b> · {escape(e.networking_tip)}</div>')
            l, d, m, r = st.columns(4)
            if e.url:
                l.link_button("Open event page", e.url)
            origin = st.session_state.get("directions_from")
            if origin and e.location and not is_online(e):
                d.link_button("🚌 Get directions", directions_url(origin, e.location))
            again = window_open(e) and f"autofill_{i}" in st.session_state
            if m.button("🔁 Scan & fill again" if again else "✍️ I want to attend", key=f"attend_{i}",
                        disabled=not e.url, help="Opens the registration page in a browser window and "
                        "fills in your details. Dutha never submits or pays."):
                if reg_profile.is_empty():
                    st.warning("Add your name and email under **My profile** in the sidebar first.")
                else:
                    with st.spinner("Opening the registration page and filling it in..."):
                        st.session_state[f"autofill_{i}"] = attend(
                            e, reg_profile, api_key=api_key)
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
