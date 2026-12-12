"""My plan: the best set of events that don't clash, fit your free time and budget."""
import pandas as pd
import streamlit as st

from dutha.ics import build_ics
from dutha.planner import best_plan, cost_unknown, known_cost
from dutha.ui import event_label, events_or_stop

st.set_page_config(page_title="My plan - Dutha", page_icon="🗓️", layout="wide")
st.title("🗓️ My plan")
st.caption("The combination of events with the highest total fit score that don't clash, "
           "fit your free time and stay within your budget.")

events = events_or_stop()

c1, c2 = st.columns([2, 1])
budget = c1.slider("Total budget for all events (tickets + travel), £", 0, 200, 40, step=5)
only_free = c2.toggle("Only events in my free time", value=True,
                      help="Uses the free-time table on the main page.")
unknown_ok = c2.toggle("Include events with an unknown price", value=True,
                       help="Unknown ticket prices are counted as £0 and flagged.")

plan = best_plan(events, float(budget), only_free_time=only_free, include_unknown_cost=unknown_ok)

if not plan.events:
    st.warning("No events fit these settings. Try a bigger budget, or turn off "
               "**Only events in my free time**.")
else:
    m1, m2, m3 = st.columns(3)
    m1.metric("Events", len(plan.events))
    m2.metric("Total fit score", plan.total_fit)
    unknown = plan.unknown_cost_events
    m3.metric("Total cost", f"£{plan.total_cost:.2f}" + (" + ?" if unknown else ""),
              help=f"Budget £{budget}. Travel is counted at the high end of its estimate.")
    st.caption("Travel is counted at the high end of each estimate, to be safe.")
    if unknown:
        st.caption(f"{len(unknown)} event(s) have an unknown ticket price, counted as £0: "
                   + ", ".join(e.name for e in unknown) + ".")

    rows = [{
        "When": e.start.strftime("%a %d %b, %H:%M") if e.start else "",
        "Event": e.name,
        "Type": e.event_type or "",
        "Where": e.location or "",
        "Fit": e.fit_score,
        "Cost": "£{:.2f}{}".format(known_cost(e), " + ?" if cost_unknown(e) else ""),
        "Link": e.url or "",
    } for e in plan.events]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open")})

    st.download_button(f"📆 Download all {len(plan.events)} to my calendar (.ics)",
                       data=build_ics(plan.events), file_name="dutha_best_plan.ics",
                       mime="text/calendar", type="primary")

if plan.excluded:
    with st.expander(f"Left out ({len(plan.excluded)})"):
        for e, reason in plan.excluded:
            st.markdown(f"- **{event_label(e)}**: {reason}")
