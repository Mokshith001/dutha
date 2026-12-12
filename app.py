"""Dutha - an AI event finder for networking. Run with: streamlit run app.py"""

import streamlit as st

pages = [
    st.Page("find_events.py", title="🔎 Find events", default=True),
    st.Page("pages/1_Prep_me.py", title="Prep me"),
    st.Page("pages/2_Follow_up.py", title="Follow up"),
    st.Page("pages/3_My_plan.py", title="My plan"),
]
st.navigation(pages).run()
