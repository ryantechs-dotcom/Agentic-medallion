"""Replay of the saved P1 and P2 runs behind the report, graded with no model calls.

Nothing is re-run: answers, SQL, specs and judge verdicts are read from the run folders. The
P2 grades are recomputed deterministically from the frozen ground truth: `gold` (a gold pair,
what strict precision counts), `alternative` (only an acceptable alternative, which lenient
precision also counts) or `wrong`.
"""

from __future__ import annotations

import copy
from pathlib import Path

from medrag.evaluation.runner import load_eval_rows, read_jsonl
from medrag_p2.scoring import gold_index, target_of

REPLAY_RUNS = {"ask": "2026-11-27_p1_c4_rag_verify_test_r1",
               "map": "2026-12-05_p2_single_test_r1"}
GRADES = ("gold", "alternative", "wrong")


def available(results_dir: Path) -> dict[str, bool]:
    """Which replays have their saved outputs on disk."""
    return {key: (Path(results_dir) / folder / "outputs.jsonl").is_file()
            for key, folder in REPLAY_RUNS.items()}


def replay_questions(results_dir: Path, config: dict) -> list[dict]:
    """Test-split questions with the saved output and judge verdict, joined on qid."""
    run = Path(results_dir) / REPLAY_RUNS["ask"]
    outputs = {row["qid"]: row for row in read_jsonl(run / "outputs.jsonl")}
    judgments = {row["qid"]: row for row in read_jsonl(run / "judgments.jsonl")}
    questions = []
    for row in load_eval_rows(config, "test"):
        qid = row["qid"]
        if qid not in outputs:
            continue
        judgment = judgments.get(qid, {})
        questions.append({"qid": qid, "question": row["question"], "qtype": row["qtype"],
                          "needs_data": row["needs_data"], "gold_answer": row["gold_answer"],
                          "verdict": judgment.get("verdict"),
                          "rationale": judgment.get("rationale"), "output": outputs[qid]})
    return questions


def replay_ask(row: dict) -> dict:
    """A saved answer in the shape of `pipeline.ask`, plus gold answer, verdict, rationale.

    `row` is an item of `replay_questions` or a bare saved output row. The saved run kept only
    a text summary of each SQL result, so `sql` items carry `result: None` and a `summary`.
    """
    output = row.get("output", row)
    sql = [{"query": call["input"]["sql"], "result": None,
            "summary": call.get("output_summary") or ""}
           for call in output.get("tool_calls", [])
           if call.get("tool") == "run_sql" and (call.get("input") or {}).get("sql")]
    passages = [{"id": chunk["chunk_id"], "doc": chunk["doc"], "section": chunk["section"],
                 "text": chunk.get("text", "")} for chunk in output.get("retrieved", [])]
    return {"passages": passages, "sql": sql, "answer": output.get("answer"),
            "citations": output.get("citations", []), "abstained": output.get("abstained"),
            "usage": output.get("usage", {}), "latency_s": output.get("latency_s"),
            "error": output.get("error"), "gold_answer": row.get("gold_answer"),
            "verdict": row.get("verdict"), "rationale": row.get("rationale")}


def grade(spec: dict, index: dict) -> str:
    """`gold`, `alternative` or `wrong`, as `medrag_p2.scoring.pair_metrics` counts a spec."""
    gold = index.get((spec["source_table"], spec["source_column"]))
    target = target_of(spec)
    if gold and target in gold["pairs"]:
        return "gold"
    if gold and target in gold["alternatives"]:
        return "alternative"
    return "wrong"


def replay_tables(results_dir: Path, gt_rows: list[dict]) -> dict[str, dict]:
    """Table -> saved mapping output, each spec given a `grade` against the ground truth."""
    index = gold_index(gt_rows)
    tables = {}
    for output in read_jsonl(Path(results_dir) / REPLAY_RUNS["map"] / "outputs.jsonl"):
        output = copy.deepcopy(output)
        for spec in output.get("specs", []):
            spec["grade"] = grade(spec, index)
        tables[output["table"]] = output
    return tables


def replay_accuracy(questions: list[dict]) -> float | None:
    """Share of judged answerable questions with verdict `correct`; None if none is judged.

    Same denominator as `medrag.evaluation.metrics.answer_metrics`: questions whose output has
    an error, or that have no verdict, are left out.
    """
    judged = [q for q in questions if q["qtype"] != "unanswerable"
              and q["output"].get("error") is None and q["verdict"] is not None]
    if not judged:
        return None
    return sum(q["verdict"] == "correct" for q in judged) / len(judged)
