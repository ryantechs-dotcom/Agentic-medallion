"""Tests for medrag_demo tools and the ask pipeline (scripted backend, no model calls)."""

from __future__ import annotations

import pytest

from medrag.config import load_config
from medrag_demo import docs, pipeline, tools, workspace

PLAN = {"queries": ["SELECT COUNT(*) FROM bronze.patients"]}
MANUAL = (b"# Patients\n\nThe patients table has id and gender columns.\n\n"
          b"# Visits\n\nVisits are not loaded.\n")


def scripted_backend(plan: dict):
    """Fake backend: the planning schema gets `plan`, the answer schema a fixed answer."""
    def backend(system, user, schema, settings):
        if "queries" in schema["properties"]:
            data = plan
        else:
            data = {"answer": "scripted", "citations": [], "abstain": False}
        return {"data": data, "usage": {"input_tokens": 1, "output_tokens": 1},
                "model": settings["model"], "cost_usd": None, "error": None}
    return backend


@pytest.fixture
def setup(tmp_path):
    config = load_config("c4_rag_verify")
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id,gender\n1,F\n2,M\n3,F\n")])
    records, _ = docs.records_from_upload("manual.md", MANUAL)
    retriever = docs.build_index(docs.to_chunks(records, 200), config, kind="bm25")
    return ws, retriever, config


def row_count(ws) -> int:
    con = workspace.connect(ws)
    try:
        return con.execute("SELECT COUNT(*) FROM bronze.patients").fetchone()[0]
    finally:
        con.close()


def test_ask_runs_sql_and_answers(setup):
    ws, retriever, config = setup
    settings = {"model": "fake", "effort": "low", "timeout_s": 5, "max_turns": 1}
    result = pipeline.ask("How many patients?", ws, retriever, config,
                          scripted_backend(PLAN), settings)
    assert result["sql"][0]["result"]["rows"] == [[3]]
    assert result["answer"] == "scripted"
    assert result["error"] is None
    assert result["passages"]


def test_ask_plan_error_still_answers(setup):
    ws, retriever, config = setup
    settings = {"model": "fake", "effort": "low", "timeout_s": 5, "max_turns": 1}
    result = pipeline.ask("How many patients?", ws, retriever, config,
                          scripted_backend({}), settings)
    assert "plan" in result["error"]
    assert result["answer"] == "scripted"
    assert result["sql"] == []


def test_ask_keeps_host_setting(setup):
    ws, retriever, config = setup
    seen = []

    def backend(system, user, schema, settings):
        seen.append(settings)
        return scripted_backend(PLAN)(system, user, schema, settings)

    settings = {"model": "m", "effort": "low", "timeout_s": 7, "max_turns": 1, "host": "h:1"}
    pipeline.ask("How many patients?", ws, retriever, config, backend, settings)
    assert seen and all(s["host"] == "h:1" and s["model"] == "m" for s in seen)
    assert all(s["timeout_s"] == 7 for s in seen)


def test_tools_reject_other_schema_and_writes(setup):
    ws, retriever, config = setup
    p2 = load_config("p2")["p2"]
    caller = tools.make_tool_caller(ws, retriever, {**config, **load_config("p2")}, p2)
    out = caller("profile_column", {"schema": "main", "table": "patients", "column": "id"})
    assert "rejected" in out["error"]
    out = caller("run_sql", {"sql": "DELETE FROM bronze.patients"})
    assert out["error"]
    assert row_count(ws) == 3
    out = caller("run_sql", {"sql": "SELECT COUNT(*) FROM bronze.patients"})
    assert out["rows"] == [[3]]
    out = caller("profile_column", {"schema": "bronze", "table": "patients",
                                    "column": "gender"})
    assert out.get("error") is None
    out = caller("search_docs", {"query": "gender", "filters": {"source": "nhanes"}})
    assert out["chunks"]


def test_demo_p2_blocks_nothing_for_uploads(setup):
    ws, _, _ = setup
    p2 = load_config("p2")["p2"]
    assert tools.demo_p2(ws, p2)["blocked_sql_terms"] == []
    assert tools.demo_p2(ws, p2)["source_schemas"] == ws.schemas
    assert p2["blocked_sql_terms"]    # the original is not mutated


def test_workspace_hints_lists_tables(setup):
    ws, _, _ = setup
    con = workspace.connect(ws)
    try:
        assert "bronze.patients: id, gender" in tools.workspace_hints(con, ws.schemas, 80)
        assert "(1 more)" in tools.workspace_hints(con, ws.schemas, 1)
        assert tools.workspace_hints(con, ["nope"], 80) == tools.NO_TABLES
    finally:
        con.close()


def test_tool_caller_holds_no_connection_across_reupload(setup):
    ws, retriever, config = setup
    p2 = load_config("p2")["p2"]
    caller = tools.make_tool_caller(ws, retriever, {**config, **load_config("p2")}, p2)
    assert caller("run_sql", {"sql": "SELECT COUNT(*) FROM bronze.patients"})["rows"] == [[3]]
    new_ws = workspace.load_files(ws.root, [("visits.csv", b"id\n1\n2\n")])
    out = caller("run_sql", {"sql": "SELECT COUNT(*) FROM bronze.visits"})
    assert out["error"] is None and out["rows"] == [[2]]
    assert new_ws.db_path == ws.db_path
