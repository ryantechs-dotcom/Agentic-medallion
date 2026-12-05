#!/usr/bin/env python
"""Failure table of the final P2 test runs (tracker task 22): what kind of wrong mappings each
architecture makes, by table, and which ones recur in every repeat.

    python scripts/p2_failure_table.py
    python scripts/p2_failure_table.py --results-dir results --date 2026-12-05

Reads the same run folders as scripts/p2_results_table.py, with the same refusals (one commit,
one ground truth, clean trees, no failed tables), plus each run's outputs.jsonl and the frozen
ground truth it names (sha256 checked). Scoring follows medrag_p2.scoring: every final spec of
a column that has gold rows is scored, whatever its status. Each scored spec gets one kind:
    hit                  the target is a gold pair of the column (strict hit)
    alternative          the target is one of the column's acceptable alternatives
    wrong_field          a gold or alternative OMOP table of the column, another field
    wrong_table          another OMOP table
    said_not_mapped      the spec maps the column to nothing; the gold has a target
    gold_not_mapped      the spec maps the column; the gold says it is not mapped
Each gold pair is `recalled` or `missed`. Shares of spec kinds are over the scored specs of
a run; missed pairs over the gold pairs. For the multi-agent pipeline, the share of wrong and
of right specs it left `needs_human` shows what the decision cards would get. Refuses (exit 1)
unless every run's recomputed strict precision and recall equal its metrics.json overall values.
Writes <results-dir>/<date>_p2_failure_table/:
    config.json     git state of this script, input folders, sha256 of the ground truth and
                    of each run's outputs.jsonl and metrics.json
    failures.csv    one row per architecture x repeat x wrong spec or missed gold pair
    summary.json    the numbers behind table.md (per-repeat values) and the stable failures
    table.md        (a) spec kinds and missed pairs per architecture, mean (min-max) over
                    repeats; (b) wrong specs and missed pairs per table; (c) stable failures:
                    the same wrong spec or missed pair in every repeat of an architecture
Nothing calls a model.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from p2_results_table import (ARCH_ORDER, RunSetError, cell, find_run_dirs, load_run, stats,
                              validate_runs)

from medrag.config import PROJECT_ROOT, load_config
from medrag.evaluation.runner import git_state, write_json
from medrag_p2.scoring import gold_index, ratio, target_of

SPEC_KINDS = ("hit", "alternative", "wrong_field", "wrong_table", "said_not_mapped",
              "gold_not_mapped")
WRONG_KINDS = SPEC_KINDS[2:]
KIND_LABELS = {"hit": "strict hit", "alternative": "acceptable alternative",
               "wrong_field": "right OMOP table, wrong field", "wrong_table": "wrong OMOP table",
               "said_not_mapped": "said not mapped (gold has a target)",
               "gold_not_mapped": "mapped a column the gold leaves unmapped"}
CSV_COLUMNS = ("architecture", "repeat", "folder", "table", "column", "kind", "target",
               "gold_targets", "status", "confidence", "mapping_type")


def fmt_target(target: tuple[str | None, str | None]) -> str:
    return "not_mapped" if target == (None, None) else f"{target[0]}.{target[1]}"


def spec_kind(spec: dict, gold: dict) -> str:
    """One of SPEC_KINDS for a spec of a column with gold rows."""
    target = target_of(spec)
    if target in gold["pairs"]:
        return "hit"
    if target in gold["alternatives"]:
        return "alternative"
    if target == (None, None):
        return "said_not_mapped"
    if gold["pairs"] == {(None, None)}:
        return "gold_not_mapped"
    tables = {t for t, _ in gold["pairs"] | gold["alternatives"] if t is not None}
    return "wrong_field" if target[0] in tables else "wrong_table"


def classify_run(outputs: list[dict], index: dict) -> dict:
    """Scored specs with their kind, missed gold pairs, and the run's counts."""
    tables = {o["table"] for o in outputs}
    columns = {k for k in index if k[0] in tables}
    specs, predicted = [], {}
    for out in outputs:
        for spec in out.get("specs", []):
            key = (spec["source_table"], spec["source_column"])
            if key in columns:
                specs.append({**spec, "kind": spec_kind(spec, index[key])})
                predicted.setdefault(key, set()).add(target_of(spec))
    missed = [(key, pair) for key in sorted(columns, key=str)
              for pair in sorted(index[key]["pairs"], key=str)
              if pair not in predicted.get(key, set())]
    n_gold = sum(len(index[k]["pairs"]) for k in columns)
    counts = {k: sum(s["kind"] == k for s in specs) for k in SPEC_KINDS}
    return {"specs": specs, "missed": missed, "n_specs": len(specs), "n_gold_pairs": n_gold,
            "counts": counts, "n_missed": len(missed),
            "columns_without_spec": sorted(f"{t}.{c}" for t, c in columns
                                           if (t, c) not in predicted),
            "by_table": {t: {"wrong_specs": sum(s["kind"] in WRONG_KINDS for s in specs
                                                if s["source_table"] == t),
                             "missed_pairs": sum(k[0] == t for k, _ in missed),
                             "gold_pairs": sum(len(index[k]["pairs"]) for k in columns
                                               if k[0] == t)}
                         for t in sorted(tables)}}


def run_measures(c: dict) -> dict:
    measures = {f"share_{k}": ratio(c["counts"][k], c["n_specs"]) for k in SPEC_KINDS}
    measures["share_wrong"] = ratio(sum(c["counts"][k] for k in WRONG_KINDS), c["n_specs"])
    measures["share_missed_pairs"] = ratio(c["n_missed"], c["n_gold_pairs"])
    measures["n_specs"] = c["n_specs"]
    measures["n_wrong_specs"] = sum(c["counts"][k] for k in WRONG_KINDS)
    measures["n_missed_pairs"] = c["n_missed"]
    measures["n_columns_without_spec"] = len(c["columns_without_spec"])
    wrong = [s for s in c["specs"] if s["kind"] in WRONG_KINDS]
    right = [s for s in c["specs"] if s["kind"] not in WRONG_KINDS]
    measures["share_wrong_needs_human"] = ratio(
        sum(s.get("status") == "needs_human" for s in wrong), len(wrong))
    measures["share_right_needs_human"] = ratio(
        sum(s.get("status") == "needs_human" for s in right), len(right))
    measures["precision"] = ratio(c["counts"]["hit"], c["n_specs"])
    measures["recall"] = ratio(c["n_gold_pairs"] - c["n_missed"], c["n_gold_pairs"])
    return measures


def metrics_problems(run: dict) -> list[str]:
    """Recomputed strict precision and recall must equal the run's metrics.json."""
    overall = run["metrics"]["overall"]
    return [f"{run['folder']}: {key} {run['measures'][key]} != metrics.json {overall[key]}"
            for key in ("precision", "recall") if run["measures"][key] != overall[key]]


def failure_rows(runs: list[dict], index: dict) -> list[dict]:
    rows = []
    for run in runs:
        base = {"architecture": run["arch"], "repeat": run["repeat"], "folder": run["folder"]}
        for spec in run["classified"]["specs"]:
            if spec["kind"] not in WRONG_KINDS:
                continue
            key = (spec["source_table"], spec["source_column"])
            rows.append({**base, "table": key[0], "column": key[1], "kind": spec["kind"],
                         "target": fmt_target(target_of(spec)),
                         "gold_targets": "; ".join(sorted(fmt_target(p)
                                                          for p in index[key]["pairs"])),
                         "status": spec.get("status"), "confidence": spec.get("confidence"),
                         "mapping_type": spec.get("mapping_type")})
        for key, pair in run["classified"]["missed"]:
            rows.append({**base, "table": key[0], "column": key[1], "kind": "missed_pair",
                         "target": fmt_target(pair),
                         "gold_targets": "; ".join(sorted(fmt_target(p)
                                                          for p in index[key]["pairs"])),
                         "status": "", "confidence": "", "mapping_type": ""})
    return rows


def stable_failures(rows: list[dict], repeats: dict[str, list[int]]) -> list[dict]:
    """Failures (kind, column, target) that occur in every repeat of an architecture."""
    seen: dict[tuple, set[int]] = {}
    for row in rows:
        key = (row["architecture"], row["kind"], row["table"], row["column"], row["target"],
               row["gold_targets"])
        seen.setdefault(key, set()).add(row["repeat"])
    out = [{"architecture": a, "kind": k, "table": t, "column": c, "target": tg,
            "gold_targets": g}
           for (a, k, t, c, tg, g), reps in seen.items() if reps >= set(repeats[a])]
    return sorted(out, key=lambda r: (ARCH_ORDER.index(r["architecture"]), r["kind"],
                                      r["table"], r["column"], r["target"]))


def aggregate(runs: list[dict]) -> dict:
    out = {}
    for arch in ARCH_ORDER:
        mine = sorted((r for r in runs if r["arch"] == arch), key=lambda r: r["repeat"])
        if not mine:
            continue
        keys = mine[0]["measures"]
        tables = sorted(mine[0]["classified"]["by_table"])
        out[arch] = {
            "repeats": [r["repeat"] for r in mine],
            "measures": {k: stats([r["measures"][k] for r in mine]) for k in keys},
            "by_table": {t: {k: stats([r["classified"]["by_table"][t][k] for r in mine])
                             for k in ("wrong_specs", "missed_pairs", "gold_pairs")}
                         for t in tables}}
    return out


def render_table(summary: dict, stable: list[dict]) -> str:
    archs = list(summary["architectures"])
    n_rep = {a: len(summary["architectures"][a]["repeats"]) for a in archs}

    def row(label: str, get) -> str:
        return f"| {label} | " + " | ".join(cell(get(a), n_rep[a]) for a in archs) + " |"

    def m(key: str):
        return lambda a: summary["architectures"][a]["measures"][key]

    head = "| | " + " | ".join(archs) + " |\n|---|" + "---|" * len(archs)
    lines = [
        "# P2 failure table (test split)", "",
        f"{len(summary['runs'])} run folders at git commit `{summary['runs_git_commit']}`; "
        "cells are mean (min–max) over the repeats. Recomputed strict precision and recall "
        "equal every run's metrics.json.", "",
        "## (a) Spec outcomes and missed gold pairs", "",
        "Shares of the scored final specs (all statuses), and of the gold pairs.", "",
        head, row("Scored specs", m("n_specs"))]
    lines += [row(KIND_LABELS[k], m(f"share_{k}")) for k in SPEC_KINDS]
    lines += [row("Wrong specs (all wrong kinds)", m("share_wrong")),
              row("Gold pairs missed", m("share_missed_pairs")),
              row("Columns with no spec", m("n_columns_without_spec")),
              row("Wrong specs left `needs_human`", m("share_wrong_needs_human")),
              row("Right specs left `needs_human`", m("share_right_needs_human")), "",
              "`needs_human` is a multi-agent status (the verifier rejected the spec twice); "
              "single-agent specs are all `proposed`.", "",
              "## (b) Per table: wrong specs and missed gold pairs (counts per run)", ""]
    tables = sorted(summary["architectures"][archs[0]]["by_table"])
    pair_heads = " | ".join(f"{a} wrong specs | {a} missed pairs" for a in archs)
    lines += [f"| Table | gold pairs | {pair_heads} |",
              "|---|---|" + "---|---|" * len(archs)]
    for t in tables:
        by = {a: summary["architectures"][a]["by_table"][t] for a in archs}
        gold = by[archs[0]]["gold_pairs"]["values"][0]
        lines.append(f"| `{t}` | {gold} | " + " | ".join(
            f"{cell(by[a]['wrong_specs'], n_rep[a])} | {cell(by[a]['missed_pairs'], n_rep[a])}"
            for a in archs) + " |")
    lines += ["", "## (c) Stable failures (in every repeat of the architecture)", "",
              "| Architecture | Kind | Column | Proposed / missed target | Gold target(s) |",
              "|---|---|---|---|---|"]
    lines += [f"| {s['architecture']} | {s['kind']} | `{s['table']}.{s['column']}` | "
              f"`{s['target']}` | {s['gold_targets']} |" for s in stable]
    lines += ["", "## Source runs", ""]
    lines += [f"- `{r['folder']}` `{r['git_commit']}`" for r in summary["runs"]]
    return "\n".join(lines) + "\n"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_gold(shared: dict, split: str) -> tuple[dict, Path]:
    path = PROJECT_ROOT / shared["ground_truth"]["file"]
    if sha256_file(path) != shared["ground_truth"]["sha256"]:
        raise RunSetError(f"{path.name} sha256 differs from the runs' config.json")
    with path.open(encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == split]
    return gold_index(rows), path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--results-dir", type=Path,
                        default=PROJECT_ROOT / load_config("p2")["paths"]["results_dir"])
    parser.add_argument("--split", default="test", choices=["dev", "test"])
    parser.add_argument("--date", default=f"{date.today():%Y-%m-%d}",
                        help="date prefix of the output folder (default: today)")
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: <results-dir>/<date>_p2_failure_table)")
    args = parser.parse_args(argv)
    try:
        dirs = find_run_dirs(args.results_dir, args.split, include_fake=False)
        runs = [{**load_run(d), "dir": d} for d in dirs]
        shared = validate_runs(runs, args.split)
        index, gt_path = load_gold(shared, args.split)
        for run in runs:
            run["arch"], run["repeat"] = run["config"]["architecture"], run["config"]["repeat"]
            run["classified"] = classify_run(read_jsonl(run["dir"] / "outputs.jsonl"), index)
            run["measures"] = run_measures(run["classified"])
        problems = [p for run in runs for p in metrics_problems(run)]
        if problems:
            raise RunSetError("recomputed metrics disagree with metrics.json:\n  "
                              + "\n  ".join(problems))
    except (RunSetError, FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    runs.sort(key=lambda r: (ARCH_ORDER.index(r["arch"]), r["repeat"]))
    rows = failure_rows(runs, index)
    repeats = {a: [r["repeat"] for r in runs if r["arch"] == a] for a in ARCH_ORDER}
    stable = stable_failures(rows, repeats)
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "split": args.split, "runs_git_commit": shared["git_commit"],
        "runs": [{"folder": r["folder"], "architecture": r["arch"], "repeat": r["repeat"],
                  "git_commit": r["config"]["git_commit"]} for r in runs],
        "metrics_check": "pass", "architectures": aggregate(runs), "stable_failures": stable,
    }
    out = args.out or args.results_dir / f"{args.date}_p2_failure_table"
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "config.json", {
        "generated_at": summary["generated_at"], "script": "scripts/p2_failure_table.py",
        **git_state(), "parameters": {"split": args.split},
        "ground_truth": {**shared["ground_truth"], "path_checked": gt_path.name},
        "inputs": [{**info, "outputs_sha256": sha256_file(r["dir"] / "outputs.jsonl"),
                    "metrics_sha256": r["metrics_sha256"]}
                   for info, r in zip(summary["runs"], runs)],
        "metrics_check": "pass", "n_failure_rows": len(rows), "n_stable_failures": len(stable)})
    with (out / "failures.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(CSV_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    write_json(out / "summary.json", summary)
    (out / "table.md").write_text(render_table(summary, stable), encoding="utf-8")
    print(out)
    for arch, agg in summary["architectures"].items():
        print(f"{arch}: wrong-spec share {agg['measures']['share_wrong']['mean']}, "
              f"missed-pair share {agg['measures']['share_missed_pairs']['mean']}")
    print(f"stable failures: {len(stable)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
