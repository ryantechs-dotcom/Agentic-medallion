"""Page 4: review proposed specs into a Silver preview; Gold is shown as a proposal."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from medrag_demo import pipeline, state

GOLD_NOTE = ("**Gold** - Proposed, not built: business aggregates over approved Silver "
             "tables (report 4.1).")


def review_one(ws, spec: dict, reviewer: str) -> None:
    qid = f"{spec['source_schema']}.{spec['source_table']}"
    reviews = st.session_state.setdefault(state.REVIEWS, {})
    mapped = spec["target_table"] and spec["target_field"]
    target = f"{spec['target_table']}.{spec['target_field']}" if mapped else "(not mapped)"
    with st.expander(f"{spec['spec_id']} -> {target}"):
        st.code(pipeline.card_text(spec, qid), language="text")
        rule = st.text_input("Transform rule", value=spec["transform_rule"],
                             key=f"rule_{spec['spec_id']}")
        approve, reject = st.columns(2)
        action = "approve" if approve.button("Approve", key=f"ok_{spec['spec_id']}") else (
            "reject" if reject.button("Reject", key=f"no_{spec['spec_id']}") else None)
        if action and not reviewer.strip():
            st.warning("Enter a reviewer name above first.")
        elif action:
            reviews[spec["spec_id"]] = pipeline.review(ws, spec, action, reviewer, rule,
                                                       source=state.review_source())
        outcome = reviews.get(spec["spec_id"])
        if outcome is None:
            return
        applied, decision = outcome["applied"], outcome["decision"]
        if decision is None:
            st.warning(f"This rule cannot run: {applied.get('reason')}. Edit it or reject.")
        else:
            st.success(f"Recorded: {decision['action']} ({decision['status']}).")
        if decision is not None and applied and applied.get("rows"):
            st.markdown("**Silver preview**")
            st.dataframe(pd.DataFrame(applied["rows"]), hide_index=True,
                         width="stretch")


def render() -> None:
    st.header("4. Review -> Silver -> Gold")
    specs = st.session_state.get(state.SPECS)
    ws = state.get_workspace()
    if not specs or ws is None:
        st.info("Run the mapping agent first (page 3), then review its specs here.")
        return
    reviewer = st.text_input("Reviewer name")
    for spec in specs:
        review_one(ws, spec, reviewer)
    log = ws.root / "decisions.jsonl"
    if log.is_file():
        st.download_button("Download decisions.jsonl", log.read_bytes(),
                           file_name="decisions.jsonl", mime="application/jsonl")
    st.divider()
    st.markdown(GOLD_NOTE)


state.guard(render)
