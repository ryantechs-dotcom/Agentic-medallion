# medrag_demo - Streamlit demo front end

Future-work prototype: your tables and manuals -> RAG -> OMOP mapping -> Silver preview. It is
not part of the evaluated results (see the decision entry "Demo front end with an Ollama
backend"). Install and run from the repo root:
```
pip install -e ".[demo,dense]"
streamlit run src/medrag_demo/app.py
```
No file in `src/medrag`, `src/medrag_p2` or `src/medrag_p3` was changed; the demo only imports them.

## Module map
- `workspace.py` - a workspace is a DuckDB file plus its Bronze schemas. `load_files` writes a
  new `workspace.duckdb` from uploaded CSV/Parquet (the only writable connection; it refuses
  paths under the data snapshot); `sample()` points at the project snapshot; `open_existing`
  opens another DuckDB file and keeps its review output in its own folder under
  `demo-workspace/`, never beside the file; all other access is read-only through
  `medrag.db.connect`.
- `docs.py` - uploaded manuals (md, txt, pdf) to corpus-style records and chunks with source
  `custom`, then a retriever via `medrag.retrieval.build_retriever` (an uploaded workspace
  caches its embeddings in `<workspace>/index`, not in the repo's `corpus/index`).
- `backends.py` - the three model choices (offline, Claude Code, Ollama), the Ollama call, the
  offline mapping stand-in, the results caveat and the cloud notice.
- `tools.py` - the agent tools (`search_docs`, `run_sql`, `profile_column`) pointed at a
  workspace, behind the P2 source-only guard.
- `pipeline.py` - `ask` (C4 path), `map_table` (single agent), `review` (decision plus Silver CSV).
- `replay.py` - reads the saved P1 C4 and P2 single test runs from `results/` and grades them
  with no model call.
- `state.py` - Streamlit session state, cached profile and index, the sidebar model picker.
- `app.py` - entry point: navigation, sidebar (workspace, model, caveat).
- `pages/1_connect.py`, `2_rag.py`, `3_map.py`, `4_review.py` - the four screens.
- `prompts/base_demo_v1.txt` - base prompt for mapping uploaded data (the sample keeps the
  frozen `base_v2`).

## What each screen reuses
- **1 Connect:** the Bronze column profile is `medrag.verify.profile.profile_column` over the
  columns listed by `medrag_p3.bronze_profile` (`list_columns`, `flatten`, `validate_profile`).
- **2 RAG + ask:** the hybrid retriever is `medrag.retrieval.build_retriever` (the chunks come
  from `docs.py` for uploads or from the project corpus for the sample); the C4 path is
  `medrag.verify.checks.plan_queries` and `run_checks`, then `medrag.generation.llm.answer`.
  Parameters come from `load_config("c4_rag_verify")`. In replay mode the saved answers, SQL
  summaries and judge verdicts are shown instead.
- **3 Map columns:** the single agent `medrag_p2.agents.run_single` with the tool caller from
  `tools.py` (built on `medrag_p2.tools.make_caller`) and `medrag_p2.run.describe_table`.
  Parameters come from `load_config("p2")`. In replay mode each saved spec is graded against
  the frozen ground truth (`medrag_p2.scoring.gold_index`): `gold` (counted by strict
  precision), `alternative` (an acceptable alternative, counted by lenient precision only) or
  `wrong`, next to the run's strict and lenient precision and F1 from `metrics.json`.
- **4 Review:** decision cards from `medrag_p2.decision_card` (`render_card` for the text,
  `apply_rule` for the Silver preview, `decide` for the logged decision). Decisions are appended
  to `decisions.jsonl` in the workspace and approved rules write
  `silver/<spec_id>__<rule hash>.csv`, so a re-approval with another rule keeps the earlier
  preview. Gold is not built.

## Model modes and limits
Offline replays the saved test runs for the sample (needs
`results/2026-11-27_p1_c4_rag_verify_test_r1/` and `results/2026-12-05_p2_single_test_r1/` from
Drive `04_results/`) and uses scripted stand-ins for uploads: the fake answer backend, and for
mapping one unmapped placeholder spec per column (type a rule on page 4 to try the Silver
preview). Claude Code is `medrag.generation.llm.claude_cli_complete`. Ollama is a local
model, not evaluated and not registered in `medrag.generation.llm.BACKENDS`. Workspaces are
written to `demo-workspace/` next to the data dir (set `MEDRAG_DATA_DIR` outside OneDrive, D3).
