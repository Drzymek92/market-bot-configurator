"""Streamlit reviewer UI (D20/D21) — a THIN layer over the tested core in `scripts/`.

No business logic lives here: the queue, prioritisation, decisions, and feedback all come from
`scripts.review` / `scripts.feedback`. Streamlit is an optional dependency (requirements-app.txt)
and is never imported by `scripts/` or the offline test suite, so CI stays offline (D22/D15).

Run:  streamlit run app/reviewer_app.py
Tested headlessly via streamlit.testing AppTest (tests/test_reviewer_app.py).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project root on path

import streamlit as st

from app.demo import banner
from config.settings import EVENT_STORE
from scripts.feedback import record_user_feedback
from scripts.review import queue_from_store, submit_review

STORE = os.getenv("MBC_EVENT_STORE", EVENT_STORE)

st.set_page_config(page_title="Market-Bot Reviewer", layout="centered")
st.title("Market-Bot Reviewer — Inspector queue")
banner()

queue = queue_from_store(STORE)
st.metric("Pending reviews", len(queue))

if not queue:
    st.success("Queue empty — nothing to review.")
else:
    item = queue[0]  # highest priority first (non-English + severity)
    st.subheader(f"{item.market} · {item.intent}")
    st.caption(f"priority {item.priority} · detected language: {item.detected_language or 'n/a'}")
    # Rendered as inline code, not plain text: a reason like `guardrail:legal_advice` contains a
    # colon, and Streamlit's markdown treats `:name` as an emoji shortcode and silently drops it --
    # the page showed a bare "guardrail", hiding which category actually fired. Code spans are
    # exempt from that substitution, so the reason survives verbatim.
    st.write("**Flagged reasons:** " + (", ".join(f"`{r}`" for r in item.reasons) or "—"))
    st.text_area("Bot response", value=item.response, key="response_view", disabled=True)

    reviewer = st.text_input("Reviewer", value="reviewer1", key="reviewer")
    corrected = st.text_area("Corrected text (required for Edit)", key="corrected")

    c1, c2, c3 = st.columns(3)
    if c1.button("Approve"):
        submit_review(item, "approve", reviewer=reviewer, path=STORE)
        st.rerun()
    if c2.button("Reject"):
        submit_review(item, "reject", reviewer=reviewer, path=STORE)
        st.rerun()
    if c3.button("Edit"):
        if corrected.strip():
            submit_review(item, "edit", reviewer=reviewer, corrected_text=corrected, path=STORE)
            st.rerun()
        else:
            st.error("Edit requires corrected text.")

st.divider()
with st.expander("Submit end-user feedback (thumbs)"):
    fb_market = st.text_input("Market", value="de-DE", key="fb_market")
    fb_intent = st.text_input("Intent", value="order_status", key="fb_intent")
    fb_response = st.text_area("Response the user rated", key="fb_response")
    fb_col1, fb_col2 = st.columns(2)
    if fb_col1.button("👍 Up"):
        record_user_feedback(fb_market, fb_intent, fb_response, "up", path=STORE)
        st.success("Recorded 👍")
    if fb_col2.button("👎 Down"):
        record_user_feedback(fb_market, fb_intent, fb_response, "down", path=STORE)
        st.success("Recorded 👎")
