"""Tests for the replay of saved runs (no model calls)."""

from __future__ import annotations

import csv
import json

import pytest

from medrag.config import PROJECT_ROOT, load_config
from medrag_demo import replay

EVAL_COLUMNS = ["qid", "split", "qtype", "question", "gold_answer", "needs_data"]
GT_COLUMNS = ["source_schema", "source_table", "source_column", "target_table", "target_field",
              "is_primary", "acceptable_alternatives", "mapping_type", "split"]


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def gt_row(column, target_table, target_field):
    return {"source_schema": "s", "source_table": "t", "source_column": column,
            "target_table": target_table, "target_field": target_field, "is_primary": "Y",
            "acceptable_alternatives": "", "mapping_type": "direct", "split": "test"}


@pytest.fixture
def fake_results(tmp_path):
    results = tmp_path / "results"
    run = results / replay.REPLAY_RUNS["ask"]
    call = {"tool": "run_sql", "input": {"sql": "SELECT 1"}, "latency_s": 0.1,
            "output_summary": "1 row"}
    write_jsonl(run / "outputs.jsonl", [
        {"qid": "Q1", "answer": "A1", "citations": ["d#s"], "abstained": False,
         "tool_calls": [call, {"tool": "search_docs", "input": {}, "output_summary": "x"}],
         "retrieved": [{"chunk_id": "d#s", "doc": "d", "section": "s", "text": "body",
                        "score": 0.1}],
         "usage": {"input_tokens": 3, "output_tokens": 2}, "latency_s": 1.5, "error": None},
        {"qid": "Q2", "answer": None, "citations": [], "abstained": True, "tool_calls": [],
         "retrieved": [], "usage": {"input_tokens": 1, "output_tokens": 1}, "latency_s": 0.5,
         "error": None}])
    write_jsonl(run / "judgments.jsonl", [
        {"qid": "Q1", "verdict": "correct", "rationale": "ok", "judged_by": "j"},
        {"qid": "Q2", "verdict": "abstained", "rationale": "no", "judged_by": "j"}])
    eval_file = tmp_path / "eval.csv"
    with eval_file.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=EVAL_COLUMNS)
        writer.writeheader()
        writer.writerow({"qid": "Q1", "split": "test", "qtype": "single", "question": "q1?",
                         "gold_answer": "G1", "needs_data": "yes"})
        writer.writerow({"qid": "Q2", "split": "test", "qtype": "single", "question": "q2?",
                         "gold_answer": "G2", "needs_data": "no"})
        writer.writerow({"qid": "Q3", "split": "dev", "qtype": "single", "question": "q3?",
                         "gold_answer": "G3", "needs_data": "no"})
    config = {"paths": {"eval_file": str(eval_file)}}
    return results, config


def test_replay_ask_shape(fake_results):
    results, config = fake_results
    questions = replay.replay_questions(results, config)
    assert [q["qid"] for q in questions] == ["Q1", "Q2"]
    shown = replay.replay_ask(questions[0]["output"] | {"gold_answer": "G1"})
    assert {"passages", "sql", "answer", "citations", "abstained", "gold_answer", "verdict",
            "usage", "latency_s", "error"} <= set(shown)
    assert shown["sql"] == [{"query": "SELECT 1", "result": None, "summary": "1 row"}]
    assert shown["passages"] == [{"id": "d#s", "doc": "d", "section": "s", "text": "body"}]
    full = replay.replay_ask({**questions[0]["output"], "gold_answer": "G1",
                              "verdict": "correct", "rationale": "ok"})
    assert full["verdict"] == "correct" and full["gold_answer"] == "G1"


def test_replay_questions_join(fake_results):
    results, config = fake_results
    first = replay.replay_questions(results, config)[0]
    assert first["question"] == "q1?" and first["verdict"] == "correct"
    assert first["gold_answer"] == "G1" and first["output"]["answer"] == "A1"
    assert replay.replay_accuracy(replay.replay_questions(results, config)) == 0.5


def test_replay_ask_tolerates_malformed_tool_calls():
    calls = [{"tool": "run_sql", "input": {"sql": "SELECT 2"}},
             {"tool": "run_sql", "input": {}, "output_summary": "no sql"},
             {"tool": "run_sql"}]
    shown = replay.replay_ask({"tool_calls": calls})
    assert shown["sql"] == [{"query": "SELECT 2", "result": None, "summary": ""}]


def question(qtype, verdict, error=None):
    return {"qtype": qtype, "verdict": verdict, "output": {"error": error}}


def test_replay_accuracy_matches_answer_metrics_denominator():
    questions = [question("single", "correct"), question("single", "incorrect"),
                 question("single", None), question("single", "correct", error="timeout"),
                 question("unanswerable", "correct")]
    assert replay.replay_accuracy(questions) == 0.5
    assert replay.replay_accuracy([question("single", None)]) is None
    assert replay.replay_accuracy([]) is None


def test_available_false_when_missing(tmp_path):
    assert replay.available(tmp_path) == {"ask": False, "map": False}


def test_available_true(fake_results):
    results, _ = fake_results
    assert replay.available(results) == {"ask": True, "map": False}


def test_replay_tables_grades_gold_alternative_wrong(tmp_path):
    results = tmp_path / "results"
    specs = [{"source_table": "t", "source_column": "a", "target_table": "person",
              "target_field": "year"},
             {"source_table": "t", "source_column": "b", "target_table": "visit",
              "target_field": "other"},
             {"source_table": "t", "source_column": "c", "target_table": "visit",
              "target_field": "alt"},
             {"source_table": "t", "source_column": "zz", "target_table": None,
              "target_field": None}]
    write_jsonl(results / replay.REPLAY_RUNS["map"] / "outputs.jsonl",
                [{"qid": "s.t", "table": "t", "specs": specs}])
    gt_rows = [gt_row("a", "person", "year"), gt_row("b", "visit", "id"),
               {**gt_row("c", "visit", "id"), "acceptable_alternatives": "visit.alt"}]
    tables = replay.replay_tables(results, gt_rows)
    assert [s["grade"] for s in tables["t"]["specs"]] == [
        "gold", "wrong", "alternative", "wrong"]
    assert "grade" not in specs[0]


# Agreement with the saved metrics behind the report (skipped when the runs are absent)

def real_run(key):
    path = PROJECT_ROOT / "results" / replay.REPLAY_RUNS[key]
    if not (path / "outputs.jsonl").is_file():
        pytest.skip(f"saved run {path.name} not present")
    return path


def test_replay_p1_matches_saved_metrics():
    run = real_run("ask")
    config = load_config("c4_rag_verify")
    eval_file = PROJECT_ROOT / config["paths"]["eval_file"]
    if not eval_file.is_file():
        pytest.skip(f"frozen eval file {eval_file} not present")
    saved = json.loads((run / "metrics.json").read_text(encoding="utf-8"))
    questions = replay.replay_questions(PROJECT_ROOT / "results", config)
    answerable = [q for q in questions if q["qtype"] != "unanswerable"]
    assert len(answerable) == saved["answerable"]["n"]
    assert replay.replay_accuracy(questions) == pytest.approx(saved["answerable"]["accuracy"])


def test_replay_p2_matches_saved_metrics():
    from medrag.config import db_path
    from medrag.evaluation.runner import read_jsonl
    from medrag_p2.run import doc_sections, load_ground_truth, sql_checker
    from medrag_p2.scoring import score_run

    run = real_run("map")
    config = load_config("p2")
    try:
        gt_rows, _ = load_ground_truth(config["p2"], real=True)
    except (PermissionError, FileNotFoundError):
        pytest.skip(f"frozen P2 ground truth {config['p2']['ground_truth']} not readable")
    sections = doc_sections(config)
    if not sections:
        pytest.skip(f"corpus {config['paths']['corpus_file']} not present")
    if not db_path().exists():
        pytest.skip(f"data snapshot {db_path()} not present (the SQL check needs it)")
    saved = json.loads((run / "metrics.json").read_text(encoding="utf-8"))
    test_rows = [r for r in gt_rows if r["split"] == "test"]
    metrics = score_run(read_jsonl(run / "outputs.jsonl"), test_rows, sections,
                        sql_checker(config), config["p2"]["top_k"])
    assert metrics["overall"]["f1"] == saved["overall"]["f1"]
    assert metrics["overall"]["n_specs"] == saved["overall"]["n_specs"]
    assert metrics["overall"]["n_columns"] == saved["overall"]["n_columns"]
    tables = replay.replay_tables(PROJECT_ROOT / "results", test_rows)
    n_specs = saved["overall"]["n_specs"]
    assert sum(len(t["specs"]) for t in tables.values()) == n_specs
    grades = [s["grade"] for t in tables.values() for s in t["specs"]]
    # strict precision counts gold pairs only; lenient also acceptable alternatives
    assert grades.count("gold") == round(saved["overall"]["precision"] * n_specs)
    assert grades.count("gold") + grades.count("alternative") == round(
        saved["overall"]["precision_lenient"] * n_specs)
