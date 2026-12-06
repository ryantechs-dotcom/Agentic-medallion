"""Page 2: build the search index over the manuals and ask questions."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from medrag_demo import backends, pipeline, replay, state

ABSTAIN_BADGE = ":orange-badge[Abstained: not enough evidence]"


def show_result(result: dict) -> None:
    """Passages, SQL, answer, citations, abstain badge, tokens and latency."""
    if result.get("error"):
        st.warning(f"Model reported: {result['error']}")
    if result.get("gold_answer") is not None:
        st.markdown(f"**Gold answer:** {result['gold_answer']}")
        st.markdown(f"**Judge verdict:** `{result.get('verdict')}`. "
                    f"{result.get('rationale') or ''}")
    if result.get("abstained"):
        st.markdown(ABSTAIN_BADGE)
    st.markdown("**Answer**")
    st.write(result.get("answer") or "(no answer)")
    if result.get("citations"):
        st.markdown("**Citations:** " + "; ".join(
            f"`{c}`" for c in result["citations"]))
    with st.expander(f"Passages ({len(result.get('passages', []))})"):
        for passage in result.get("passages", []):
            st.markdown(f"**{passage['doc']}** / {passage['section']}")
            if passage.get("text"):
                st.text(passage["text"][:800])
    with st.expander(f"SQL checks ({len(result.get('sql', []))})"):
        for item in result.get("sql", []):
            st.code(item["query"], language="sql")
            if item.get("result") is not None:
                st.json(item["result"], expanded=False)
            elif item.get("summary"):
                st.caption(item["summary"])
    usage = result.get("usage") or {}
    st.caption(f"Tokens in/out: {usage.get('input_tokens', 0)} / "
               f"{usage.get('output_tokens', 0)}. Latency: {result.get('latency_s')} s.")


def render_replay() -> None:
    run = replay.REPLAY_RUNS["ask"]
    st.info(f"Replayed from run `{run}` (claude-opus-5-5, test split, repeat 1). Answers and "
            "verdicts are as recorded, with no model calls.")
    questions = state.replay_question_rows()
    metrics = state.run_metrics()
    accuracy = replay.replay_accuracy(questions)
    recorded = metrics["answerable"]["accuracy"] if metrics else None
    shown_accuracy = "n/a" if accuracy is None else f"{accuracy:.3f}"
    st.caption(f"Answerable accuracy of this replay: {shown_accuracy}"
               + (f" (run metrics.json: {recorded:.3f})" if recorded is not None else ""))
    only_bad = st.checkbox("Show wrong / abstained only")
    shown = [q for q in questions if not only_bad or q["verdict"] != "correct"
             or q["output"].get("abstained")]
    if not shown:
        st.info("No questions match the filter.")
        return
    picked = st.selectbox("Question", shown,
                          format_func=lambda q: f"{q['qid']} [{q['verdict']}] {q['question']}")
    st.markdown(f"**Question:** {picked['question']}")
    show_result(replay.replay_ask(picked))


def render_live(ws) -> None:
    choice, ollama_model = state.current_model()
    if choice == "ollama" and not ollama_model:
        st.info("Pick an Ollama model in the sidebar.")
        return
    if st.button("Build index"):
        with st.spinner("Building the search index..."):
            try:
                state.build_index(ws)
            except ValueError as exc:
                st.error(str(exc))
    for message in st.session_state.get(state.MANUAL_SKIPS, []):
        st.warning(message)
    retriever = st.session_state.get(state.RETRIEVER)
    if retriever is None:
        st.info("Build the index to search the manuals and ask questions. For your own files, "
                "upload manuals on page 1 and press 'Parse manuals' first.")
        return
    st.caption(f"Index ready: {st.session_state[state.N_CHUNKS]} chunks from "
               f"{len(st.session_state[state.INDEXED_DOCS])} documents.")
    if st.session_state.get(state.INDEX_NOTE):
        st.caption(st.session_state[state.INDEX_NOTE])
    config = state.ask_config()
    query = st.text_input("Search the manuals")
    if query.strip():
        found = state.search(retriever, query, config["retrieval"]["k"])
        st.dataframe(pd.DataFrame([{"doc": c["doc"], "section": c["section"],
                                    "score": round(c["score"], 4)} for c in found]),
                     hide_index=True, width="stretch")
    question = st.text_area("Ask a question")
    if st.button("Ask") and question.strip():
        backend, settings = state.backend_for("ask")
        with st.spinner("Asking..."):
            result = pipeline.ask(question.strip(), ws, retriever, config, backend, settings)
        st.session_state[state.LAST_ASK] = result
    if state.LAST_ASK in st.session_state:
        show_result(st.session_state[state.LAST_ASK])
        st.caption(backends.RESULTS_CAVEAT)


def render() -> None:
    st.header("2. RAG + ask")
    ws = state.get_workspace()
    if ws is None:
        st.info("Connect a workspace on page 1 first.")
        return
    if state.replay_mode(ws):
        if state.replay_status()["ask"]:
            render_replay()
            return
        st.info("Saved runs for the replay are not present; pick another model to build an "
                "index and ask live.")
    render_live(ws)


state.guard(render)
