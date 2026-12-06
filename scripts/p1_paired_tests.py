#!/usr/bin/env python
"""Paired comparison of the P1 conditions on the answerable test questions.

    python scripts/p1_paired_tests.py
    python scripts/p1_paired_tests.py --results-dir results --out results/my_tests

The three repeats re-ask the same 47 questions, so they measure run-to-run noise only. This asks
the other question: how far could the gap between two conditions move with a different sample of
questions? Each answerable question gets one score per condition, the share of its repeats
judged `correct`. For each pair of conditions the script reports the mean difference, a 95%
paired bootstrap interval (questions resampled with replacement, fixed seed), and a two-sided
exact sign test on the questions where the two scores differ (ties are dropped). It also reports
a Bonferroni-adjusted interval for the number of pairs m (level 1 - 0.05/m, from the same
bootstrap draws), so that all m intervals hold together at 95%.

Reads the same run folders as scripts/p1_results_table.py, with the same refusals. Writes
results/<YYYY-MM-DD>_p1_paired_tests/summary.json and table.md. With 47 questions and six
comparisons, treat the p-values as a guide, not as proof.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date, datetime, timezone
from itertools import combinations
from pathlib import Path

import numpy as np

from medrag.config import PROJECT_ROOT, load_config
from medrag.evaluation.runner import CONDITIONS, load_eval_rows, read_jsonl, write_json
from p1_results_table import (RUN_GLOB, RunSetError, load_run, parse_repeat, validate_runs)

SEED = 0
RESAMPLES = 10_000
ALPHA = 0.05


def question_scores(run_dirs: list[Path], answerable: list[str]) -> dict[str, float]:
    """qid -> share of the given runs (repeats of one condition) judged `correct`."""
    hits = {qid: 0 for qid in answerable}
    for run_dir in run_dirs:
        verdicts = {j["qid"]: j["verdict"] for j in read_jsonl(run_dir / "judgments.jsonl")}
        for qid in answerable:
            if qid not in verdicts:
                raise RunSetError(f"{run_dir.name}: no judgment for {qid}")
            hits[qid] += verdicts[qid] == "correct"
    return {qid: n / len(run_dirs) for qid, n in hits.items()}


def sign_test(wins: int, losses: int) -> float:
    """Two-sided exact binomial p-value (p = 0.5) for `wins` against `losses`; 1.0 if none."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(wins, losses) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def bonferroni_level(n_comparisons: int) -> float:
    """Per-interval confidence level that keeps all `n_comparisons` intervals at 1 - ALPHA."""
    return 1 - ALPHA / n_comparisons


def paired_stats(a: list[float], b: list[float], resamples: int = RESAMPLES,
                 seed: int = SEED, n_comparisons: int = 1) -> dict:
    """Mean of a - b over the questions, its 95% paired bootstrap interval, and the sign test.

    `ci_bonferroni_low/high` is the interval at `bonferroni_level(n_comparisons)`, taken from
    the same bootstrap means as the 95% interval (equal to it when n_comparisons is 1).
    """
    diff = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    rng = np.random.default_rng(seed)
    means = rng.choice(diff, size=(resamples, len(diff)), replace=True).mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    tail = 100 * ALPHA / (2 * n_comparisons)
    adj_low, adj_high = np.percentile(means, [tail, 100 - tail])
    wins, losses = int((diff > 0).sum()), int((diff < 0).sum())
    return {"n_questions": len(diff), "mean_diff": float(diff.mean()),
            "ci95_low": float(low), "ci95_high": float(high),
            "n_comparisons": n_comparisons,
            "bonferroni_level": bonferroni_level(n_comparisons),
            "ci_bonferroni_low": float(adj_low), "ci_bonferroni_high": float(adj_high),
            "a_better": wins, "b_better": losses, "tied": len(diff) - wins - losses,
            "sign_test_p": sign_test(wins, losses)}


def render_table(summary: dict) -> str:
    m = summary["n_comparisons"]
    level = f"{100 * bonferroni_level(m):.2f}%"
    lines = [f"# P1 paired comparisons (answerable test questions, n = {summary['n_questions']})",
             "",
             f"Generated {summary['generated_at']} by `scripts/p1_paired_tests.py` from "
             f"{summary['n_runs']} run folders. Question score = share of the condition's "
             "repeats judged correct; difference = A minus B in accuracy points; interval = "
             f"95% paired bootstrap over questions ({summary['resamples']:,} resamples, seed "
             f"{summary['seed']}); better/worse count questions whose scores differ. "
             f"Bonferroni interval = the same bootstrap at {level} (95% over {m} comparisons).",
             "",
             f"| A vs B | Difference | 95% interval | Bonferroni interval ({level}) | A better | "
             "B better | Tied | Sign test p |",
             "|---|---|---|---|---|---|---|---|"]
    for pair in summary["pairs"]:
        s = pair["stats"]
        lines.append(f"| {pair['a']} vs {pair['b']} | {s['mean_diff']:+.3f} | "
                     f"{s['ci95_low']:+.3f} to {s['ci95_high']:+.3f} | "
                     f"{s['ci_bonferroni_low']:+.3f} to {s['ci_bonferroni_high']:+.3f} | "
                     f"{s['a_better']} | {s['b_better']} | {s['tied']} | "
                     f"{s['sign_test_p']:.3f} |")
    lines += ["", "The repeats measure run-to-run noise on the same questions. These intervals "
              "measure how far the gap could move with different questions. An interval that "
              "includes 0 means this test set cannot separate the two conditions.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--results-dir", type=Path,
                        default=PROJECT_ROOT / load_config()["paths"]["results_dir"])
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: <results-dir>/<today>_p1_paired_tests)")
    parser.add_argument("--resamples", type=int, default=RESAMPLES)
    args = parser.parse_args(argv)
    run_dirs = sorted(d for d in args.results_dir.glob(RUN_GLOB) if d.is_dir())
    try:
        runs = [{**load_run(d), "repeat": parse_repeat(d.name)} for d in run_dirs]
        validate_runs(runs)
        config = runs[0]["config"]
        answerable = sorted(row["qid"] for row in load_eval_rows(config, "test")
                            if row["qtype"] != "unanswerable")
        by_condition = {}
        for condition in CONDITIONS:
            folders = [d for d, r in zip(run_dirs, runs)
                       if r["config"]["condition"]["name"] == condition]
            if folders:
                by_condition[condition] = question_scores(folders, answerable)
    except (RunSetError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    pair_names = [(a, b) for b, a in combinations(by_condition, 2)]
    pairs = [{"a": a, "b": b, "stats": paired_stats([by_condition[a][q] for q in answerable],
                                                    [by_condition[b][q] for q in answerable],
                                                    args.resamples,
                                                    n_comparisons=len(pair_names))}
             for a, b in pair_names]
    summary = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "n_runs": len(runs), "n_questions": len(answerable), "seed": SEED,
               "resamples": args.resamples, "n_comparisons": len(pair_names), "pairs": pairs,
               "accuracy": {c: sum(s.values()) / len(s) for c, s in by_condition.items()},
               "question_scores": by_condition,
               "source_runs": [{"folder": r["folder"], "metrics_sha256": r["metrics_sha256"]}
                               for r in runs]}
    out = args.out or args.results_dir / f"{date.today():%Y-%m-%d}_p1_paired_tests"
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "summary.json", summary)
    (out / "table.md").write_text(render_table(summary), encoding="utf-8", newline="\n")
    print(f"{len(runs)} runs -> {out}")
    for pair in pairs:
        s = pair["stats"]
        print(f"  {pair['a']} - {pair['b']}: {s['mean_diff']:+.3f} "
              f"[{s['ci95_low']:+.3f}, {s['ci95_high']:+.3f}] "
              f"Bonferroni [{s['ci_bonferroni_low']:+.3f}, {s['ci_bonferroni_high']:+.3f}] "
              f"better {s['a_better']} / worse {s['b_better']} / tied {s['tied']}, "
              f"sign p = {s['sign_test_p']:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
