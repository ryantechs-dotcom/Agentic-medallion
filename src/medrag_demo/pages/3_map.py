"""Page 3: map one table's columns to OMOP with the single mapping agent."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from medrag_demo import backends, pipeline, replay, state


OFFLINE_NOTE = ("Offline placeholder specs (no model): one per column, unmapped - type a rule "
                "on page 4 to try the Silver preview; pick Ollama or Claude Code for real "
                "proposals.")


def spec_frame(specs: list[dict]) -> pd.DataFrame:
    rows = []
    for spec in specs:
        row = {"column": spec["source_column"]}
        if "grade" in spec:
            row["grade"] = spec["grade"]
        mapped = spec["target_table"] and spec["target_field"]
        row.update(target=(f"{spec['target_table']}.{spec['target_field']}" if mapped
                           else "(not mapped)"),
                   type=spec["target_type"] or "", rule=spec["transform_rule"],
                   confidence=spec["confidence"])
        rows.append(row)
    return pd.DataFrame(rows)


def grade_caption(tables: dict[str, dict]) -> str:
    """Grade counts over every replayed spec, beside the run's saved strict/lenient metrics."""
    grades = [spec["grade"] for output in tables.values() for spec in output.get("specs", [])]
    counts = {name: grades.count(name) for name in replay.GRADES}
    text = (f"Grades over all {len(grades)} replayed specs: {counts['gold']} gold, "
            f"{counts['alternative']} alternative, {counts['wrong']} wrong. Strict precision "
            "counts gold only; lenient also counts acceptable alternatives.")
    metrics = state.run_metrics("map")
    if metrics:
        overall = metrics["overall"]
        text += (f" Run metrics.json: strict precision {overall['precision']:.4f} / F1 "
                 f"{overall['f1']:.4f}; lenient precision {overall['precision_lenient']:.4f}"
                 f" / F1 {overall['f1_lenient']:.4f}.")
    return text


def show_specs(result: dict, key: str, reset: bool = False) -> None:
    specs = result.get("specs") or []
    state.set_specs(specs, key, reset)
    st.session_state[state.MAP_RESULT] = {"key": key, "result": result}
    if result.get("error"):
        st.error(f"Agent error: {result['error']}")
    # live results carry `warning`; saved P2 rows carry a `warnings` list
    warning = result.get("warning") or "; ".join(result.get("warnings") or [])
    if warning:
        st.warning(warning)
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
    st.info(f"Replayed from run `{run}` (claude-opus-5-5, test split, repeat 1). Specs are as "
            "recorded, with no model calls; grades are recomputed from the frozen ground truth.")
    table = st.selectbox("Table", sorted(tables))
    st.caption(grade_caption(tables))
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
    if choice == state.OFFLINE:
        st.info(OFFLINE_NOTE)
    schema, table = st.selectbox("Table", pairs, format_func=lambda p: f"{p[0]}.{p[1]}")
    if ws.is_sample:
        st.caption("The sample uses the frozen P2 prompt (base_v2), which already describes "
                   "MIMIC-IV, so no description is needed.")
        description = ""
    else:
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
