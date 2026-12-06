"""Page 1: connect a system of record (Bronze) and its manuals."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from medrag_demo import docs, state, workspace


def load_uploads(name: str, data_files: list, manuals: list) -> None:
    """Load the uploaded tables into a new workspace and parse the manuals."""
    if not data_files:
        st.warning("Upload at least one CSV or Parquet file.")
        return
    ws_dir = workspace.create(name or "my-workspace")
    try:
        ws = workspace.load_files(ws_dir, [(f.name, f.getvalue()) for f in data_files])
    except ValueError as exc:
        st.error(str(exc))
        return
    state.set_workspace(ws)
    state.parse_manuals(manuals)


def open_database(path: str) -> None:
    try:
        ws = workspace.open_existing(path)
    except Exception as exc:  # duckdb.Error, missing file: show the reason, keep the app up
        st.error(f"Could not open {path}: {str(exc)[:200]}")
        return
    state.set_workspace(ws)


def show_profile(ws) -> None:
    rows = state.cached_profile(ws)
    frame = pd.DataFrame(rows)
    # min/max mix types across source columns; Arrow needs one type per column
    for column in ("min", "max") if len(frame) else ():
        frame[column] = frame[column].astype(str)
    left, right = st.columns(2)
    left.metric("Tables", len(frame[["schema", "table"]].drop_duplicates()) if len(frame) else 0)
    right.metric("Columns", len(frame))
    st.dataframe(frame.drop(columns=["special_codes"], errors="ignore"),
                 width="stretch", hide_index=True)


def render() -> None:
    st.header("1. Connect (Bronze)")
    st.write("Bronze is the system of record exactly as loaded. Pick the sample or bring "
             "your own tables and manuals.")
    if st.button(state.SAMPLE_LABEL):
        state.use_sample()
    with st.expander("Or upload your own files", expanded=not state.get_workspace()):
        name = st.text_input("Workspace name", value="my-workspace")
        data_files = st.file_uploader("Tables (CSV or Parquet)", type=["csv", "parquet"],
                                      accept_multiple_files=True)
        manuals = st.file_uploader("Manuals (md, txt, pdf)", type=list(
            ext.lstrip(".") for ext in docs.SUPPORTED), accept_multiple_files=True)
        if st.button("Load files"):
            load_uploads(name, data_files, manuals)
        current = state.get_workspace()
        on_sample = current is not None and current.is_sample
        if on_sample:
            st.caption("The sample searches the project corpus, so parsed manuals are used "
                       "only for your own files or a DuckDB file.")
        if st.button("Parse manuals (for your files or a DuckDB file)", disabled=on_sample):
            if state.get_workspace() is None:
                st.warning("Connect a workspace first.")
            elif not manuals:
                st.warning("Choose manuals to parse.")
            else:
                state.parse_manuals(manuals)
        path = st.text_input("...or a path to a DuckDB file (opened read-only)")
        # Windows "Copy as path" wraps the path in quotes
        path = path.strip().strip("\"'").strip()
        if st.button("Open database") and path:
            open_database(path)
    st.checkbox("Add the OMOP target spec to the search index", key=state.INCLUDE_OMOP,
                value=st.session_state.get(state.USE_OMOP, False))
    # widget state is dropped on other pages, so keep a plain copy for the index
    st.session_state[state.USE_OMOP] = st.session_state.get(state.INCLUDE_OMOP, False)
    for message in st.session_state.get(state.MANUAL_SKIPS, []):
        st.warning(message)
    ws = state.get_workspace()
    if ws is None:
        st.info("No workspace yet: use the sample or upload files above.")
        return
    suffix = " (project sample)" if ws.is_sample else ""
    st.success(f"Workspace `{ws.root.name}` ready{suffix}")
    show_profile(ws)


state.guard(render)
