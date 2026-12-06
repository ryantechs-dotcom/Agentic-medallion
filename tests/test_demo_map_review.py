"""Tests for the demo's map and review steps (fake backends, no model calls)."""

from __future__ import annotations

import csv
import json

import pytest

from medrag.config import load_config
from medrag.contracts import validate
from medrag.generation import load_prompt
from medrag_demo import PROMPT_DIR, backends, docs, pipeline, workspace
from medrag_p2 import PROMPT_DIR as P2_PROMPT_DIR

MANUAL = b"# Patients\n\nThe patients table has id and gender columns.\n"
SETTINGS = {"model": "fake", "timeout_s": 5}


@pytest.fixture
def setup(tmp_path):
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id,gender\n1,F\n2,M\n3,F\n")])
    config = load_config("p2")
    records, _ = docs.records_from_upload("manual.md", MANUAL)
    retriever = docs.build_index(docs.to_chunks(records, 200), config, kind="bm25")
    return ws, retriever, config


@pytest.fixture
def spec():
    return validate({
        "spec_id": "patients.gender", "source_schema": "bronze", "source_table": "patients",
        "source_column": "gender", "target_table": "person",
        "target_field": "gender_concept_id", "mapping_type": "concept_lookup",
        "target_type": "integer", "transform_rule": "F -> 8532, M -> 8507, else 0",
        "evidence": [], "confidence": 0.9, "status": "proposed", "agent": "single",
    }, "p2_spec")


def bad_backend(system, user, schema, settings):
    return {"data": None, "usage": {"input_tokens": 0, "output_tokens": 0}, "model": "x",
            "cost_usd": None, "error": "bad JSON"}


def test_map_table_fake_backend(setup):
    ws, retriever, config = setup
    result = pipeline.map_table(ws, "patients", "bronze", retriever, config,
                                backends.offline_map_complete, SETTINGS, "a toy file")
    for key in ("specs", "tool_calls", "usage", "model_calls", "latency_s", "error", "warning",
                "n_dropped_specs"):
        assert key in result
    assert result["error"] is None
    assert [s["source_column"] for s in result["specs"]] == ["id", "gender"]
    assert {s["mapping_type"] for s in result["specs"]} == {"not_mapped"}


def test_map_table_bad_model_output(setup):
    ws, retriever, config = setup
    result = pipeline.map_table(ws, "patients", "bronze", retriever, config, bad_backend,
                                SETTINGS, "a toy file")
    assert result["specs"] == []
    assert result["error"]


def test_review_approve_value_mapping(setup, spec):
    ws = setup[0]
    out = pipeline.review(ws, spec, "approve", "tester", "F -> 8532, M -> 8507, else 0")
    assert out["applied"]["executable"] is True
    assert out["decision"]["action"] == "approve"
    lines = (ws.root / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["spec_id"] == "patients.gender"
    with (ws.root / "silver" / out["decision"]["preview_csv"]).open(encoding="utf-8") as fh:
        silver = {row["source_value"]: row["silver_value"] for row in csv.DictReader(fh)}
    assert silver == {"F": "8532", "M": "8507"}


def test_reapproval_with_another_rule_keeps_both_previews(setup, spec):
    ws = setup[0]
    first = pipeline.review(ws, spec, "approve", "tester", "F -> 8532, M -> 8507, else 0")
    second = pipeline.review(ws, spec, "approve", "tester", "F -> 1, else 0")
    names = [first["decision"]["preview_csv"], second["decision"]["preview_csv"]]
    assert names[0] != names[1]
    assert all(name.startswith("patients.gender__") for name in names)
    assert sorted(p.name for p in (ws.root / "silver").iterdir()) == sorted(names)


def test_review_replayed_spec_logs_run_and_drops_grade(setup, spec):
    ws = setup[0]
    out = pipeline.review(ws, {**spec, "grade": "gold"}, "reject", "tester", None,
                          source="2026-12-05_p2_single_test_r1")
    decision = out["decision"]
    assert decision["source"] == "2026-12-05_p2_single_test_r1"
    assert "grade" not in decision["spec"]
    logged = json.loads((ws.root / "decisions.jsonl").read_text(encoding="utf-8"))
    assert "grade" not in logged["spec"] and logged["source"] == decision["source"]
    assert pipeline.review(ws, spec, "reject", "tester", None)["decision"]["source"] == "ws"


def test_review_unexecutable_rule(setup, spec):
    ws = setup[0]
    out = pipeline.review(ws, spec, "approve", "tester", "look it up")
    assert out["applied"]["executable"] is False
    assert out["decision"] is None
    assert not (ws.root / "silver").exists()
    assert not (ws.root / "decisions.jsonl").exists()


def test_review_reject_logs_without_silver(setup, spec):
    ws = setup[0]
    out = pipeline.review(ws, spec, "reject", "tester", None)
    assert out["decision"]["status"] == "rejected" and out["applied"] is None
    assert len((ws.root / "decisions.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    assert not (ws.root / "silver").exists()


def test_card_text_mentions_spec(spec):
    assert "patients.gender" in pipeline.card_text(spec, "bronze.patients")
    assert pipeline.card_for(spec, "q")["verdicts"] == []


def test_base_demo_prompt_matches_v2_after_intro():
    demo = (PROMPT_DIR / "base_demo_v1.txt").read_text(encoding="utf-8")
    v2 = (P2_PROMPT_DIR / "base_v2.txt").read_text(encoding="utf-8")
    assert demo.split("\n\n", 1)[1] == v2.split("\n\n", 1)[1]
    assert demo.startswith("You are part of a data engineering team")


def test_demo_prompts_fill_placeholders_and_sample_uses_v2(setup):
    prompts = pipeline.demo_prompts("a toy file", ["bronze"])
    text = " ".join(prompts["base"]["text"].split())
    assert "is a toy file, loaded" in text and "(schemas bronze)" in text
    assert "{schemas}" not in text
    assert set(prompts["base"]) == {"file", "text", "sha256"}
    frozen = load_prompt("base_v2", P2_PROMPT_DIR)
    assert pipeline.demo_prompts("x", ["s"], is_sample=True)["base"] == frozen
