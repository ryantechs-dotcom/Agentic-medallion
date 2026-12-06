"""Page 3: map one table's columns to OMOP with the single mapping agent."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from medrag_demo import backends, pipeline, replay, state


def spec_frame(specs: list[dict]) -> pd.DataFrame:
    rows = []
    for spec in specs:
        row = {"column": spec["source_column"],
               "target": f"{spec['target_table']}.{spec['target_field']}",
               "type": spec["target_type"], "rule": spec["transform_rule"],
               "confidence": spec["confidence"]}
        if "right" in spec:
            row["right"] = "right" if spec["right"] else "wrong"
        rows.append(row)
    return pd.DataFrame(rows)


def show_specs(result: dict, key: str, reset: bool = False) -> None:
    specs = result.get("specs") or []
    state.set_specs(specs, key, reset)
    st.session_state[state.MAP_RESULT] = {"key": key, "result": result}
    if result.get("error"):
        st.error(f"Agent error: {result['error']}")
    if result.get("warning"):
        st.warning(result["warning"])
    st.caption(f"Tool calls: {len(result.get('tool_calls') or [])}. "
               f"Model calls: {result.get('model_calls')}.")
    if not specs:
        st.info("The agent proposed no specs for this table.")
        return
    st.dataframe(spec_frame(specs), hide_index=True, width="stretch")
    for spec in specs:
        with st.expander(f"Evidence: {spec['source_column']}"):
            for item in spec.get("evidence", []):
                if "sql" in item:
                    st.code(item["sql"], language="sql")
                    st.caption(str(item.get("result", "")))
                else:
                    st.markdown(f"`{item.get('doc')}` / {item.get('section')}")
    st.caption(backends.RESULTS_CAVEAT)
    st.success("Specs are ready for review on page 4.")


def render_replay() -> None:
    run = replay.REPLAY_RUNS["map"]
    tables = state.replay_table_rows()
    if tables is None:
        st.info("The P2 ground truth is not available here, so the replay cannot be graded.")
        return
    st.info(f"Replayed from run `{run}` (claude-opus-5-5, test split, repeat 1). Specs and "
            "grades are as recorded, with no model calls.")
    table = st.selectbox("Table", sorted(tables))
    show_specs(tables[table], f"replay:{table}")


def render_live(ws) -> None:
    pairs = state.list_tables(ws)
    if not pairs:
        st.info("This workspace has no tables.")
        return
    if st.session_state.get(state.RETRIEVER) is None:
        st.info("Build the search index on page 2 first: the agent searches the manuals.")
        return
    choice, ollama_model = state.current_model()
    if choice == "ollama" and not ollama_model:
        st.info("Pick an Ollama model in the sidebar.")
        return
    schema, table = st.selectbox("Table", pairs, format_func=lambda p: f"{p[0]}.{p[1]}")
    description = st.text_input("Describe this system of record (one line)",
                                value="A clinical system of record loaded as Bronze.")
    if st.button("Run agent"):
        backend, settings = state.backend_for("map")
        with st.spinner("Running the mapping agent..."):
            result = pipeline.map_table(ws, table, schema, st.session_state[state.RETRIEVER],
                                        state.map_config(), backend, settings, description)
        show_specs(result, f"live:{schema}.{table}", reset=True)
    elif st.session_state.get(state.MAP_RESULT, {}).get("key") == f"live:{schema}.{table}":
        show_specs(st.session_state[state.MAP_RESULT]["result"], f"live:{schema}.{table}")


def render() -> None:
    st.header("3. Map columns")
    ws = state.get_workspace()
    if ws is None:
        st.info("Connect a workspace on page 1 first.")
        return
    if state.replay_mode(ws):
        if state.replay_status()["map"]:
            render_replay()
            return
        st.info("Saved mapping runs are not present; pick another model to run live.")
    render_live(ws)


state.guard(render)
