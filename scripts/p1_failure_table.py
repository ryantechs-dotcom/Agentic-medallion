#!/usr/bin/env python
"""Failure table of the final P1 test runs (tracker task 22): what kind of wrong answers each
condition gives, by question type, and which questions fail in every repeat.

    python scripts/p1_failure_table.py
    python scripts/p1_failure_table.py --results-dir results --date 2026-12-02

Reads the same run folders as scripts/p1_results_table.py, with the same refusals, plus each
run's outputs.jsonl, judgments.jsonl and the test-split rows of the eval file in its config.
Failure kinds use the definitions of `medrag.evaluation.metrics.answer_metrics`:
    incorrect / partially_correct    answerable question, judge verdict of that name
    wrong_abstention                 answerable question, verdict `abstained`
                                     (= metrics.json wrong_abstain_rate)
    hallucination                    unanswerable question, verdict not `correct`
                                     (= metrics.json hallucination_rate)
Shares of answerable kinds are over the judged answerable questions, hallucination over the
judged unanswerable ones (c2_long_context skips those, so n/a). Refuses (exit 1) unless every
run's wrong_abstention and hallucination shares equal its metrics.json values and its
answerable shares plus answerable accuracy sum to 1.
Writes <results-dir>/<date>_p1_failure_table/:
    config.json     git state of this script, input run folders, sha256 of the eval files and
                    of each run's judgments.jsonl and outputs.jsonl, parameters
    failures.csv    one row per condition x repeat x failing question
    summary.json    the numbers behind table.md (per-repeat values) and the stable failures
    table.md        (a) failure shares per condition, (b) by question type, mean (min-max)
                    over repeats; (c) stable failures: questions that fail in every repeat of
                    a condition, with the first repeat's judge rationale (or answer, for a
                    rule-judged abstention) cut to --rationale-words
Nothing calls a model; question text is not copied (qid and type identify the item).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from p1_faithfulness import load_items, share, verdict
from p1_results_table import (RUN_GLOB, RunSetError, describe, load_run, parse_repeat,
                              row_cells, validate_runs)

from medrag.config import PROJECT_ROOT, load_config
from medrag.evaluation.runner import CONDITIONS, git_state, write_json

ANSWERABLE_KINDS = ("incorrect", "partially_correct", "wrong_abstention")
FAILURE_KINDS = ANSWERABLE_KINDS + ("hallucination",)
KIND_LABELS = {"incorrect": "incorrect", "partially_correct": "partially correct",
               "wrong_abstention": "wrong abstention",
               "hallucination": "hallucination (answered an unanswerable question)"}
EVAL_FILES = ("eval/questions.csv", "eval/qa_eval.jsonl")
CSV_COLUMNS = ("condition", "repeat", "folder", "qid", "qtype", "subtype", "answerable",
               "needs_data", "guessable", "failure_kind", "verdict", "abstained", "judged_by",
               "rationale", "answer")


def is_answerable(row: dict) -> bool:
    return row["qtype"] != "unanswerable"


def failure_kind(item: dict) -> str | None:
    """The item's failure kind (FAILURE_KINDS), or None if it is correct or not judged."""
    v = verdict(item)
    if v is None:
        return None
    if not is_answerable(item["row"]):
        return "hallucination" if v != "correct" else None
    if v == "abstained":
        return "wrong_abstention"
    return v if v in ANSWERABLE_KINDS else None


def failure_shares(items: list[dict]) -> dict:
    """`{kind: {value, n}}` for one group of items: answerable kinds over the judged
    answerable items, hallucination over the judged unanswerable ones."""
    judged = [i for i in items if verdict(i) is not None]
    answerable = [i for i in judged if is_answerable(i["row"])]
    unanswerable = [i for i in judged if not is_answerable(i["row"])]
    out = {kind: share(answerable, lambda i, k=kind: failure_kind(i) == k)
           for kind in ANSWERABLE_KINDS}
    out["hallucination"] = share(unanswerable, lambda i: failure_kind(i) == "hallucination")
    return out


def run_measures(items: list[dict]) -> dict:
    """Flat `{key: {value, n}}`: `<kind>` overall and `<qtype>:<kind>` per question type."""
    out = dict(failure_shares(items))
    for qtype in sorted({i["row"]["qtype"] for i in items}):
        group = failure_shares([i for i in items if i["row"]["qtype"] == qtype])
        out.update({f"{qtype}:{kind}": stats for kind, stats in group.items()
                    if stats["n"]})
    return out


def metrics_problems(run: dict) -> list[str]:
    """Reasons the run's failure shares disagree with its metrics.json (empty = agree)."""
    m, metrics, name = run["measures"], run["metrics"], run["folder"]
    checks = [("wrong_abstention", m["wrong_abstention"]["value"],
               metrics["answerable"]["wrong_abstain_rate"]),
              ("hallucination", m["hallucination"]["value"],
               metrics["overall"]["hallucination_rate"])]
    accuracy = metrics["answerable"]["accuracy"]
    checks.append(("answerable shares + accuracy",
                   sum(m[k]["value"] for k in ANSWERABLE_KINDS) + accuracy, 1.0))
    problems = []
    for what, mine, theirs in checks:
        if (mine is None) != (theirs is None) or (
                mine is not None and not math.isclose(mine, theirs, abs_tol=1e-12)):
            problems.append(f"{name}: {what} is {mine!r} here, {theirs!r} in metrics.json")
    return problems


def condition_runs(runs: list[dict]) -> dict[str, list[dict]]:
    """Runs grouped by condition, in CONDITIONS order, each list sorted by repeat."""
    grouped = {}
    for condition in CONDITIONS:
        mine = sorted((r for r in runs if r["config"]["condition"]["name"] == condition),
                      key=lambda r: r["repeat"])
        if mine:
            grouped[condition] = mine
    return grouped


def aggregate(runs: list[dict]) -> dict:
    """Per-condition mean/min/max over repeats of every measure (missing ones are None)."""
    keys = sorted({key for r in runs for key in r["measures"]})
    out = {}
    for condition, mine in condition_runs(runs).items():
        out[condition] = {"repeats": [r["repeat"] for r in mine], "metrics": {
            key: describe([r["measures"].get(key, {}).get("value") for r in mine],
                          [r["measures"].get(key, {}).get("n") for r in mine])
            for key in keys}}
    return out


def failure_rows(runs: list[dict]) -> list[dict]:
    """failures.csv rows: one per condition x repeat x failing item."""
    rows = []
    for condition, mine in condition_runs(runs).items():
        for run in mine:
            for item in sorted(run["items"], key=lambda i: i["row"]["qid"]):
                kind = failure_kind(item)
                if kind is None:
                    continue
                row = item["row"]
                rows.append({
                    "condition": condition, "repeat": run["repeat"], "folder": run["folder"],
                    "qid": row["qid"], "qtype": row["qtype"], "subtype": row["subtype"],
                    "answerable": is_answerable(row), "needs_data": row["needs_data"],
                    "guessable": row["guessable"], "failure_kind": kind,
                    "verdict": verdict(item), "abstained": item["output"]["abstained"],
                    "judged_by": item["judgment"].get("judged_by"),
                    "rationale": item["judgment"]["rationale"],
                    "answer": item["output"]["answer"]})
    return rows


def stable_failures(rows: list[dict], repeats: dict[str, list[int]]) -> list[dict]:
    """Items that fail in every repeat of their condition, from failure_rows output.

    `kind` lists the distinct kinds over the repeats (e.g. `incorrect / partially_correct`);
    `evidence` is the first repeat's judge rationale, or its answer when the verdict was set
    by rule (an abstention, whose rationale is just "abstained").
    """
    by_item: dict[tuple, list[dict]] = {}
    for row in rows:
        by_item.setdefault((row["condition"], row["qid"]), []).append(row)
    out = []
    for (condition, qid), mine in by_item.items():
        if sorted(r["repeat"] for r in mine) != sorted(repeats[condition]):
            continue
        mine.sort(key=lambda r: r["repeat"])
        kinds = sorted({r["failure_kind"] for r in mine}, key=FAILURE_KINDS.index)
        out.append({"condition": condition, "qid": qid, "qtype": mine[0]["qtype"],
                    "subtype": mine[0]["subtype"], "kind": " / ".join(kinds),
                    "kinds_by_repeat": [r["failure_kind"] for r in mine],
                    "evidence_from": "answer" if mine[0]["judged_by"] == "rule" else "judge",
                    "evidence": (mine[0]["answer"] if mine[0]["judged_by"] == "rule"
                                 else mine[0]["rationale"])})
    order = {name: i for i, name in enumerate(CONDITIONS)}
    return sorted(out, key=lambda s: (order[s["condition"]], s["qid"]))


def truncate_words(text: str, n_words: int) -> str:
    """The first `n_words` words of `text`, with "..." if anything was cut."""
    words = text.split()
    return " ".join(words[:n_words]) + (" ..." if len(words) > n_words else "")


def md_cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ")


def render_table(summary: dict, stable: list[dict], rationale_words: int) -> str:
    """table.md: (a) shares per condition, (b) by question type, (c) stable failures."""
    conditions = summary["conditions"]
    names = list(conditions)
    head = ["| Failure | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]

    def row(key: str, label: str) -> str:
        spec = {"key": key, "digits": 3, "collapse": False, "show_n": True}
        return f"| {label} | " + " | ".join(row_cells(conditions, spec)) + " |"

    keys = summary["measure_keys"]
    lines = ["# P1 test-split failure table", "",
             f"Generated {summary['generated_at']} by `scripts/p1_failure_table.py` from "
             f"{len(summary['runs'])} run folders at git commit `{summary['runs_git_commit']}`. "
             "Cells are mean (min–max) over repeats, as shares of the n shown.", "",
             "## (a) Failure shares per condition", "", *head]
    lines += [row(kind, KIND_LABELS[kind]) for kind in FAILURE_KINDS]
    lines += ["", "## (b) Failure shares by question type", "", *head]
    for qtype in summary["qtypes"]:
        lines += [row(f"{qtype}:{kind}", f"{qtype}: {KIND_LABELS[kind]}")
                  for kind in FAILURE_KINDS if f"{qtype}:{kind}" in keys]
    lines += ["", "## (c) Stable failures (fail in every repeat of the condition)", "",
              "| Condition | " + " | ".join(KIND_LABELS[k].split(" (")[0] for k in FAILURE_KINDS)
              + " | total | failed in any repeat |",
              "|---|" + "---|" * (len(FAILURE_KINDS) + 2)]
    for condition in names:
        mine = [s for s in stable if s["condition"] == condition]
        counts = [sum(1 for s in mine if s["kind"] == k) for k in FAILURE_KINDS]
        mixed = len(mine) - sum(counts)
        lines.append(f"| {condition} | " + " | ".join(str(c) for c in counts)
                     + f" | {len(mine)}" + (f" ({mixed} mixed)" if mixed else "")
                     + f" | {summary['n_failed_any_repeat'][condition]} |")
    lines += ["", f"Evidence: the first repeat's judge rationale, cut to {rationale_words} "
              "words. Abstentions are judged by rule (rationale \"abstained\"), so for those "
              "the model's own answer is shown instead, marked *answer:*.", "",
              "| qid | condition | failure kind | type | evidence |", "|---|---|---|---|---|"]
    for s in stable:
        qtype = s["qtype"] + (f" ({s['subtype']})" if s["subtype"] else "")
        text = md_cell(truncate_words(s["evidence"], rationale_words))
        if s["evidence_from"] == "answer":
            text = f"*answer:* {text}"
        lines.append(f"| {s['qid']} | {s['condition']} | {s['kind']} | {qtype} | {text} |")
    lines += ["", "Definitions (same as `medrag.evaluation.metrics.answer_metrics`):",
              "- Answerable rows are shares of the judged answerable questions; with the "
              "share judged correct they sum to 1.",
              "- Wrong abstention: verdict `abstained` on an answerable question "
              "(metrics.json `wrong_abstain_rate`).",
              "- Hallucination: an unanswerable question not judged correct (metrics.json "
              "`hallucination_rate`); c2_long_context skips these questions, so n/a.",
              "- Mixed: a stable failure whose kind differs between repeats; its kind lists "
              "every kind seen.", "",
              f"Checked: every run's wrong abstention and hallucination shares equal its "
              f"metrics.json values ({summary['metrics_check']}).", "", "Source runs:", ""]
    lines += [f"- `{r['folder']}` `{r['git_commit']}`" for r in summary["runs"]]
    return "\n".join(lines) + "\n"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, rows: list[dict], columns: tuple[str, ...]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--results-dir", type=Path,
                        default=PROJECT_ROOT / load_config()["paths"]["results_dir"])
    parser.add_argument("--date", default=f"{date.today():%Y-%m-%d}",
                        help="date prefix of the output folder (default: today)")
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: <results-dir>/<date>_p1_failure_table)")
    parser.add_argument("--rationale-words", type=int, default=25,
                        help="words of the judge rationale shown per stable failure")
    args = parser.parse_args(argv)
    run_dirs = sorted(d for d in args.results_dir.glob(RUN_GLOB) if d.is_dir())
    try:
        runs = [{**load_run(d), "repeat": parse_repeat(d.name), "dir": d} for d in run_dirs]
        validate_runs(runs)
        for run in runs:
            run["items"] = load_items(run["dir"], run["config"])
            run["measures"] = run_measures(run["items"])
        problems = [p for run in runs for p in metrics_problems(run)]
        if problems:
            raise RunSetError("failure shares disagree with metrics.json:\n  "
                              + "\n  ".join(problems))
    except (RunSetError, FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    grouped = condition_runs(runs)
    ordered = [r for mine in grouped.values() for r in mine]
    rows = failure_rows(runs)
    stable = stable_failures(rows, {c: [r["repeat"] for r in mine]
                                    for c, mine in grouped.items()})
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runs_git_commit": runs[0]["config"]["git_commit"],
        "runs": [{"folder": r["folder"], "condition": r["config"]["condition"]["name"],
                  "repeat": r["repeat"], "git_commit": r["config"]["git_commit"]}
                 for r in ordered],
        "measure_keys": sorted({k for r in runs for k in r["measures"]}),
        "qtypes": sorted({i["row"]["qtype"] for r in runs for i in r["items"]}),
        "metrics_check": "pass",
        "n_failed_any_repeat": {c: len({r["qid"] for r in rows if r["condition"] == c})
                                for c in grouped},
        "conditions": aggregate(runs),
    }
    out = args.out or args.results_dir / f"{args.date}_p1_failure_table"
    out.mkdir(parents=True, exist_ok=True)
    eval_file = runs[0]["config"]["paths"]["eval_file"]
    config = {
        "generated_at": summary["generated_at"],
        "script": "scripts/p1_failure_table.py",
        **git_state(),
        "parameters": {"rationale_words": args.rationale_words, "split": "test",
                       "eval_file_used": eval_file},
        "eval_sha256": {name: sha256_file(PROJECT_ROOT / name)
                        for name in dict.fromkeys(EVAL_FILES + (eval_file,))},
        "inputs": [{**info, "judgments_sha256": sha256_file(r["dir"] / "judgments.jsonl"),
                    "outputs_sha256": sha256_file(r["dir"] / "outputs.jsonl"),
                    "metrics_sha256": r["metrics_sha256"]}
                   for info, r in zip(summary["runs"], ordered)],
        "metrics_check": summary["metrics_check"],
        "n_failure_rows": len(rows),
        "n_failed_any_repeat": summary["n_failed_any_repeat"],
        "n_stable_failures": {c: sum(1 for s in stable if s["condition"] == c)
                              for c in grouped},
    }
    write_json(out / "config.json", config)
    write_json(out / "summary.json", {**summary, "stable_failures": stable})
    write_csv(out / "failures.csv", rows, CSV_COLUMNS)
    (out / "table.md").write_text(render_table(summary, stable, args.rationale_words),
                                  encoding="utf-8", newline="\n")
    print(f"{len(runs)} runs, {len(rows)} failure rows, {len(stable)} stable failures -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
