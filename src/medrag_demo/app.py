"""Streamlit entry point: `streamlit run src/medrag_demo/app.py`."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from medrag_demo import backends, state

PAGES = Path(__file__).resolve().parent / "pages"

st.set_page_config(page_title="Bronze to Silver demo", layout="wide")

navigation = st.navigation([
    st.Page(PAGES / "1_connect.py", title="1. Connect (Bronze)", default=True),
    st.Page(PAGES / "2_rag.py", title="2. RAG + ask"),
    st.Page(PAGES / "3_map.py", title="3. Map columns"),
    st.Page(PAGES / "4_review.py", title="4. Review, Silver, Gold"),
])

with st.sidebar:
    ws = state.get_workspace()
    if ws is None:
        st.markdown("**Workspace:** none yet")
    else:
        st.markdown(f"**Workspace:** `{ws.root.name}`" + (" (sample)" if ws.is_sample else ""))
    choice, _ = state.model_picker()
    if choice == "claude_cli":
        st.warning(backends.CLOUD_NOTICE)
    st.caption(backends.RESULTS_CAVEAT)

navigation.run()
