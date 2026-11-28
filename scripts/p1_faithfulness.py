#!/usr/bin/env python
"""Faithfulness and hallucination breakdown of the final P1 test runs, plus a blind
citation-support sample for a second checker.

    python scripts/p1_faithfulness.py
    python scripts/p1_faithfulness.py --hand-check
    python scripts/p1_faithfulness.py --score-hand-check results/<date>_p1_test_faithfulness

Reads the same run folders as scripts/p1_results_table.py, with the same refusals, plus each
run's outputs.jsonl, judgments.jsonl and the test-split rows of the eval file in its config.
Writes results/<YYYY-MM-DD>_p1_test_faithfulness/:
    summary.json    per-condition mean/min/max over repeats of every row, per-repeat values
                    and the n behind each value
    table.md        rows = measures, columns = conditions
With --hand-check, also, for repeat 1 of c3_rag and c4_rag_verify: every answerable question
the model answered (judge verdict not `abstained`) with at least one valid citation:
    hand_check_items.csv    blind to condition, gold answer, judge verdict and citation hit:
                            question, answer, the cited passages' text, and empty `supports`
                            and `note` columns for the checker; rows shuffled with a fixed seed
    hand_check_key.csv      item_id -> condition, qid, gold answer, judge verdict,
                            citation_hit
Cited passages are rebuilt as the model saw them: retrieval chunks by chunk_id from the run's
own corpus and chunking settings, and `sql:N` by re-running the run's N-th query read-only on
the frozen snapshot with the run's row cap and timeout. Nothing calls a model.

--score-hand-check DIR reads the checker's DIR/hand_check_ratings.csv (the items file with
`supports` = yes / partly / no filled in), refuses it unless it has exactly the items' ids and
their question, answer and cited_passages unchanged, joins it to hand_check_key.csv and writes
DIR/hand_check_scores.json and DIR/hand_check_scores.md: support shares per condition, support
by gold-section citation hit and by judge verdict, and the checker's notes. It reads no runs.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from p1_results_table import (RUN_GLOB, RunSetError, describe, load_run, parse_repeat,
                              row_cells, validate_runs)

from medrag.config import PROJECT_ROOT, load_config
from medrag.evaluation.runner import CONDITIONS, load_eval_rows, read_jsonl, write_json

VERDICTS = ("correct", "partially_correct", "incorrect", "abstained")
CITE_STATUSES = ("gold", "other", "none")
UNANSWERABLE_SUBTYPES = ("false_premise", "out_of_scope")
HAND_CHECK_CONDITIONS = ("c3_rag", "c4_rag_verify")
HAND_CHECK_REPEAT = 1
SEED = 0
SUPPORT_LABELS = ("yes", "partly", "no")
ITEM_COLUMNS = ("question", "answer", "cited_passages")

ROWS = (
    [(f"answerable_{v}", f"Answerable, verdict = {v}") for v in VERDICTS]
    + [("cites_gold", "Answered with context: cites the gold section"),
       ("cites_other", "Answered with context: cites only other passages"),
       ("cites_none", "Answered with context: cites nothing"),
       ("cites_invalid", "Answered with context: any invalid citation id"),
       ("cites_sql", "Answered with context: cites a `sql:N` result"),
       ("cites_sql_only", "Answered with context: cites only `sql:N` results")]
    + [row for sub in UNANSWERABLE_SUBTYPES
       for row in ((f"{sub}_correct", f"Unanswerable ({sub}): judged correct"),
                   (f"{sub}_abstained", f"Unanswerable ({sub}): abstained"))]
)


def load_items(run_dir: Path, config: dict) -> list[dict]:
    """`{row, output, judgment}` for every attempted, error-free answer of one run."""
    rows = {row["qid"]: row for row in load_eval_rows(config, "test")}
    judgments = {j["qid"]: j for j in read_jsonl(run_dir / "judgments.jsonl")}
    return [{"row": rows[o["qid"]], "output": o, "judgment": judgments.get(o["qid"])}
            for o in read_jsonl(run_dir / "outputs.jsonl")
            if not o.get("skipped") and o["error"] is None]


def verdict(item: dict) -> str | None:
    return (item["judgment"] or {}).get("verdict")


def citation_status(output: dict) -> str | None:
    """gold / other / none for an answer that had passages; None without any (closed book) or
    without a gold reference to score against."""
    if not output.get("n_passages"):
        return None
    if not output["citations"]:
        return "none"
    if output["citation_hit"] is None:
        return None
    return "gold" if output["citation_hit"] else "other"


def share(items: list[dict], test) -> dict:
    """`{value, n}`: share of items passing `test` (value None if there are no items)."""
    return {"value": sum(1 for i in items if test(i)) / len(items) if items else None,
            "n": len(items)}


def run_measures(items: list[dict], sql_condition: bool) -> dict:
    """Every table row's `{value, n}` for one run."""
    judged = [i for i in items if verdict(i) is not None]
    answerable = [i for i in judged if i["row"]["qtype"] != "unanswerable"]
    answered = [i for i in answerable if verdict(i) != "abstained"]
    with_context = [i for i in answered if citation_status(i["output"]) is not None]
    out = {f"answerable_{v}": share(answerable, lambda i, v=v: verdict(i) == v)
           for v in VERDICTS}
    for status in CITE_STATUSES:
        out[f"cites_{status}"] = share(
            with_context, lambda i, s=status: citation_status(i["output"]) == s)
    out["cites_invalid"] = share(with_context, lambda i: bool(i["output"]["invalid_citations"]))
    out["cites_sql"] = (share(with_context, lambda i: any(c.startswith("sql:")
                                                          for c in i["output"]["citations"]))
                        if sql_condition else {"value": None, "n": 0})
    out["cites_sql_only"] = (share(with_context, lambda i: bool(i["output"]["citations"]) and all(
        c.startswith("sql:") for c in i["output"]["citations"]))
        if sql_condition else {"value": None, "n": 0})
    for sub in UNANSWERABLE_SUBTYPES:
        group = [i for i in judged if i["row"]["subtype"] == sub]
        out[f"{sub}_correct"] = share(group, lambda i: verdict(i) == "correct")
        out[f"{sub}_abstained"] = share(group, lambda i: i["output"]["abstained"] is True)
    return out


def aggregate(runs: list[dict]) -> dict:
    """Per-condition mean/min/max of every row, in CONDITIONS order."""
    conditions = {}
    for condition in CONDITIONS:
        mine = sorted((r for r in runs if r["config"]["condition"]["name"] == condition),
                      key=lambda r: r["repeat"])
        if mine:
            conditions[condition] = {
                "repeats": [r["repeat"] for r in mine],
                "folders": [r["folder"] for r in mine],
                "metrics": {key: describe([r["measures"][key]["value"] for r in mine],
                                          [r["measures"][key]["n"] for r in mine])
                            for key, _ in ROWS}}
    return conditions


def render_table(summary: dict) -> str:
    conditions = summary["conditions"]
    names = list(conditions)
    lines = ["# P1 test-split faithfulness and hallucination", "",
             f"Generated {summary['generated_at']} by `scripts/p1_faithfulness.py` from "
             f"{len(summary['runs'])} run folders at git commit `{summary['git_commit']}`. "
             "Cells are mean (min–max) over repeats, as shares of the n shown.", "",
             "| Measure | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for key, label in ROWS:
        spec = {"key": key, "digits": 3, "collapse": False, "show_n": True}
        lines.append(f"| {label} | " + " | ".join(row_cells(conditions, spec)) + " |")
    lines += ["", "Definitions:",
              "- Answerable verdicts: judge verdicts on the answerable questions (they sum to 1).",
              "- Answered with context: answerable questions not judged `abstained`, in "
              "conditions that gave the model passages; c1_closed_book has none, so n/a.",
              "- Cites the gold section: a cited passage matches the gold doc/section (the "
              "retrieval-recall rule). This is not a check that the passage supports the answer.",
              "- A `sql:N` citation never counts as a gold hit (D23), so in c4_rag_verify an "
              "answer that cites only SQL results counts as citing other passages.",
              "- Unanswerable rows: the 8 unanswerable questions by subtype; c2_long_context "
              "skips them.", "", "Source runs:", ""]
    lines += [f"- `{r['folder']}` `{r['git_commit']}`" for r in summary["runs"]]
    return "\n".join(lines) + "\n"


def sql_passage(query: str, verify: dict) -> str:
    """A `sql:N` passage text, rebuilt exactly as medrag.verify.checks.run_checks wrote it."""
    from medrag.verify.checks import format_result
    from medrag.verify.sql_tool import run_sql
    result = run_sql(query, verify["max_rows"], verify["timeout_s"])
    return ("Data check (read-only SQL on the dataset snapshot)\n"
            f"Query: {query}\nResult:\n{format_result(result)}")


def cited_text(output: dict, chunks: dict[str, dict], verify: dict | None) -> str:
    """The text of every valid citation of one answer, each headed by its id."""
    parts = []
    for cid in output["citations"]:
        if cid in output["invalid_citations"]:
            continue
        if cid.startswith("sql:"):
            query = output["tool_calls"][int(cid[4:]) - 1]["input"]["sql"]
            parts.append(f"[{cid}]\n{sql_passage(query, verify)}")
        else:
            parts.append(f"[{cid}]\n{chunks[cid]['text']}")
    return "\n\n".join(parts)


def hand_check_rows(runs: list[dict]) -> tuple[list[dict], list[dict]]:
    """(blind items, key) for the citation-support check; see the module docstring."""
    from medrag.retrieval import load_chunks
    pending = []
    for run in runs:
        if (run["config"]["condition"]["name"] not in HAND_CHECK_CONDITIONS
                or run["repeat"] != HAND_CHECK_REPEAT):
            continue
        chunks = {c["chunk_id"]: c for c in load_chunks(run["config"])}
        for item in run["items"]:
            output = item["output"]
            valid = [c for c in output["citations"] if c not in output["invalid_citations"]]
            if (item["row"]["qtype"] == "unanswerable" or verdict(item) in (None, "abstained")
                    or not valid):
                continue
            pending.append((run, item, cited_text(output, chunks, run["config"].get("verify"))))
    random.Random(SEED).shuffle(pending)
    items, key = [], []
    for n, (run, item, text) in enumerate(pending, 1):
        item_id = f"H{n:03d}"
        row = item["row"]
        items.append({"item_id": item_id, "question": row["question"],
                      "answer": item["output"]["answer"], "cited_passages": text,
                      "supports": "", "note": ""})
        key.append({"item_id": item_id, "condition": run["config"]["condition"]["name"],
                    "folder": run["folder"], "qid": row["qid"], "qtype": row["qtype"],
                    "gold_answer": row["gold_answer"], "judge_verdict": verdict(item),
                    "citation_hit": item["output"]["citation_hit"]})
    return items, key


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def check_ratings(items: list[dict], ratings: list[dict]) -> list[str]:
    """Reasons the ratings can't be scored against the items (empty list = fine)."""
    by_id = {r["item_id"]: r for r in ratings}
    problems = []
    if len(by_id) != len(ratings):
        problems.append("ratings repeat an item_id")
    if set(by_id) != {i["item_id"] for i in items}:
        problems.append("ratings and items have different item_ids")
    for item in items:
        rating = by_id.get(item["item_id"])
        if rating is None:
            continue
        changed = [c for c in ITEM_COLUMNS if (rating.get(c) or "").strip() != item[c].strip()]
        if changed:
            problems.append(f"{item['item_id']}: checker changed {changed}")
        if (rating.get("supports") or "").strip().lower() not in SUPPORT_LABELS:
            problems.append(f"{item['item_id']}: supports is {rating.get('supports')!r}")
    return problems


def support_counts(rows: list[dict]) -> dict:
    """`{n, yes, partly, no, share_yes, ...}` for one group of rated items."""
    out = {"n": len(rows)}
    for label in SUPPORT_LABELS:
        out[label] = sum(1 for r in rows if r["supports"] == label)
        out[f"share_{label}"] = out[label] / len(rows) if rows else None
    return out


def score_hand_check(folder: Path) -> dict:
    """Support shares from the checker's ratings, joined to the key (see the docstring)."""
    items = read_csv(folder / "hand_check_items.csv")
    ratings = read_csv(folder / "hand_check_ratings.csv")
    problems = check_ratings(items, ratings)
    if problems:
        raise ValueError("refusing to score the ratings:\n  " + "\n  ".join(problems))
    key = {k["item_id"]: k for k in read_csv(folder / "hand_check_key.csv")}
    rows = [{**key[r["item_id"]], "supports": r["supports"].strip().lower(),
             "note": (r.get("note") or "").strip()} for r in ratings]
    rows.sort(key=lambda r: r["item_id"])
    conditions = sorted({r["condition"] for r in rows}, key=CONDITIONS.index)
    per = {c: [r for r in rows if r["condition"] == c] for c in conditions}
    return {
        "n_items": len(rows),
        "overall": support_counts(rows),
        "by_condition": {c: support_counts(per[c]) for c in conditions},
        "by_condition_and_citation_hit": {
            c: {hit: support_counts([r for r in per[c] if r["citation_hit"] == hit])
                for hit in ("True", "False")} for c in conditions},
        "by_condition_and_verdict": {
            c: {v: support_counts([r for r in per[c] if r["judge_verdict"] == v])
                for v in VERDICTS if any(r["judge_verdict"] == v for r in per[c])}
            for c in conditions},
        "not_fully_supported": [{k: r[k] for k in ("item_id", "condition", "qid",
                                                   "judge_verdict", "citation_hit",
                                                   "supports", "note")}
                                for r in rows if r["supports"] != "yes"],
    }


def render_scores(scores: dict) -> str:
    """hand_check_scores.md: support tables, then the checker's notes on non-yes items."""
    def counts(stats: dict) -> str:
        if not stats["n"]:
            return " | ".join("-" for _ in SUPPORT_LABELS)
        return " | ".join(f"{stats[label]} ({stats[f'share_{label}']:.3f})"
                          for label in SUPPORT_LABELS)

    head = ["| Group | n | yes | partly | no |", "|---|---|---|---|---|"]
    lines = ["# P1 citation-support check", "",
             f"{scores['n_items']} items rated by the checker, scored by "
             "`scripts/p1_faithfulness.py --score-hand-check`. Cells are count (share of n).",
             "", "## By condition", "", *head]
    for condition, stats in scores["by_condition"].items():
        lines.append(f"| {condition} | {stats['n']} | {counts(stats)} |")
    lines.append(f"| all | {scores['overall']['n']} | {counts(scores['overall'])} |")
    lines += ["", "## By gold-section citation hit", "", *head]
    for condition, groups in scores["by_condition_and_citation_hit"].items():
        for hit, stats in groups.items():
            label = "cites gold section" if hit == "True" else "cites only other passages"
            lines.append(f"| {condition}, {label} | {stats['n']} | {counts(stats)} |")
    lines += ["", "## By judge verdict", "", *head]
    for condition, groups in scores["by_condition_and_verdict"].items():
        for name, stats in groups.items():
            lines.append(f"| {condition}, {name} | {stats['n']} | {counts(stats)} |")
    lines += ["", "## Items not rated yes (checker's notes)", "",
              "| item | condition | qid | verdict | gold hit | supports | note |",
              "|---|---|---|---|---|---|---|"]
    for r in scores["not_fully_supported"]:
        note = r["note"].replace("|", "/").replace("\n", " ")
        lines.append(f"| {r['item_id']} | {r['condition']} | {r['qid']} | "
                     f"{r['judge_verdict']} | {r['citation_hit']} | {r['supports']} | {note} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--results-dir", type=Path,
                        default=PROJECT_ROOT / load_config()["paths"]["results_dir"])
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: <results-dir>/<today>_p1_test_faithfulness)")
    parser.add_argument("--hand-check", action="store_true",
                        help="also write the blind citation-support sample (needs the data)")
    parser.add_argument("--score-hand-check", type=Path, metavar="DIR",
                        help="score DIR/hand_check_ratings.csv against the key, then stop")
    args = parser.parse_args(argv)
    if args.score_hand_check:
        try:
            scores = score_hand_check(args.score_hand_check)
        except (ValueError, FileNotFoundError, KeyError) as exc:
            print(exc, file=sys.stderr)
            return 1
        write_json(args.score_hand_check / "hand_check_scores.json", scores)
        (args.score_hand_check / "hand_check_scores.md").write_text(
            render_scores(scores), encoding="utf-8", newline="\n")
        print(f"scored {scores['n_items']} items -> {args.score_hand_check}")
        return 0
    run_dirs = sorted(d for d in args.results_dir.glob(RUN_GLOB) if d.is_dir())
    try:
        runs = [{**load_run(d), "repeat": parse_repeat(d.name)} for d in run_dirs]
        validate_runs(runs)
        for run_dir, run in zip(run_dirs, runs):
            run["items"] = load_items(run_dir, run["config"])
            run["measures"] = run_measures(run["items"],
                                           bool(run["config"]["condition"].get("verify")))
    except (RunSetError, FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    order = {name: i for i, name in enumerate(CONDITIONS)}
    runs.sort(key=lambda r: (order[r["config"]["condition"]["name"]], r["repeat"]))
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": runs[0]["config"]["git_commit"],
        "runs": [{"folder": r["folder"], "condition": r["config"]["condition"]["name"],
                  "repeat": r["repeat"], "git_commit": r["config"]["git_commit"],
                  "metrics_sha256": r["metrics_sha256"]} for r in runs],
        "conditions": aggregate(runs),
    }
    out = args.out or args.results_dir / f"{date.today():%Y-%m-%d}_p1_test_faithfulness"
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "summary.json", summary)
    (out / "table.md").write_text(render_table(summary), encoding="utf-8", newline="\n")
    print(f"{len(runs)} runs -> {out}")
    if args.hand_check:
        items, key = hand_check_rows(runs)
        write_csv(out / "hand_check_items.csv", items)
        write_csv(out / "hand_check_key.csv", key)
        print(f"hand check: {len(items)} items (seed {SEED})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
