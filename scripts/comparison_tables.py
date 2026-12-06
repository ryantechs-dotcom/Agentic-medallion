#!/usr/bin/env python
"""Comparison tables and chart across approaches for report section 3.4 (tracker task 23).

    python scripts/comparison_tables.py \
        --p1-summary results/2026-12-01_p1_test_summary/summary.json \
        --p2-summary results/2026-12-05_p2_test_summary/summary.json

Writes results/<date>_p1_p2_comparison/ with three files:
- table.md: one table per problem, mean (min-max) over the repeats. The cells are formatted by
  the same helpers as scripts/p1_results_table.py and scripts/p2_results_table.py.
- comparison.png: P1 answerable accuracy against mean input tokens, and P2 strict F1 against
  the estimated cost per run.
- summary.json: the cells, the plotted values and the sha256 of both inputs.
Only the two summary files are read; nothing is recomputed from the run folders. The chart
needs matplotlib (the `eda` extra); --no-figure skips it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from medrag.config import PROJECT_ROOT, load_config
from medrag.evaluation.runner import write_json
from p1_accuracy_figure import CONDITIONS as P1_STYLE
from p1_accuracy_figure import style_axis
from p1_results_table import cell as p1_cell
from p2_results_table import ARCH_ORDER
from p2_results_table import cell as p2_cell

P1_LABELS = {"c1_closed_book": "C1 closed book", "c2_long_context": "C2 long context",
             "c3_rag": "C3 RAG", "c4_rag_verify": "C4 RAG + SQL checks"}
# (metric key, column header, digits, show n)
P1_COLUMNS = [("answerable_accuracy", "Accuracy", 3, False),
              ("mean_input_tokens", "Mean input tokens", 0, True),
              ("mean_latency_s", "Mean latency (s)", 1, True)]
# Categorical slots 5 and 6 of the report palette; slots 1-4 are the P1 conditions.
P2_STYLE = {"single": ("Single agent", "#ee7fac"), "multi": ("Multi-agent", "#008a17")}
# (section, metric key, column header)
P2_COLUMNS = [("overall", "f1", "Strict F1"), ("overall", "f1_lenient", "Lenient F1"),
              ("cost", "model_calls", "Model calls"), ("cost", "latency_s", "Latency (s)"),
              ("cost", "cost_usd_estimate", "Cost estimate (USD)")]
TEXT = "#191919"


def p1_metric(summary: dict, condition: str, key: str) -> dict:
    try:
        return summary["conditions"][condition]["metrics"][key]
    except KeyError as exc:
        raise ValueError(f"P1 summary: {condition} has no metric {key}") from exc


def p2_metric(summary: dict, arch: str, section: str, key: str) -> dict:
    try:
        return summary["architectures"][arch]["metrics"][section][key]
    except KeyError as exc:
        raise ValueError(f"P2 summary: {arch} has no metric {section}.{key}") from exc


def p1_rows(summary: dict) -> list[dict]:
    """One row per P1 condition, in report order, with formatted cells and plotted values."""
    missing = [c for c in P1_LABELS if c not in summary.get("conditions", {})]
    if missing:
        raise ValueError(f"P1 summary lacks conditions: {missing}")
    rows = []
    for condition, label in P1_LABELS.items():
        stats = {key: p1_metric(summary, condition, key) for key, *_ in P1_COLUMNS}
        cells = [p1_cell(stats[key], digits, show_n=show_n)
                 for key, _, digits, show_n in P1_COLUMNS]
        rows.append({"key": condition, "label": label, "cells": cells,
                     "accuracy": stats["answerable_accuracy"],
                     "input_tokens": stats["mean_input_tokens"]})
    return rows


def p2_rows(summary: dict) -> list[dict]:
    """One row per P2 architecture (single, multi), with formatted cells and plotted values."""
    missing = [a for a in ARCH_ORDER if a not in summary.get("architectures", {})]
    if missing:
        raise ValueError(f"P2 summary lacks architectures: {missing}")
    rows = []
    for arch in ARCH_ORDER:
        n_repeats = summary["architectures"][arch]["n_repeats"]
        stats = {key: p2_metric(summary, arch, section, key) for section, key, _ in P2_COLUMNS}
        rows.append({"key": arch, "label": P2_STYLE[arch][0],
                     "cells": [p2_cell(stats[key], n_repeats) for _, key, _ in P2_COLUMNS],
                     "f1": stats["f1"], "cost_usd": stats["cost_usd_estimate"]})
    return rows


def md_table(header: list[str], rows: list[dict]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + [f"| {row['label']} | " + " | ".join(row["cells"]) + " |" for row in rows]


def render_table(p1: list[dict], p2: list[dict], sources: list[dict], generated_at: str) -> str:
    lines = ["# Comparison across approaches (test split)", "",
             f"Generated {generated_at} by `scripts/comparison_tables.py` from "
             + " and ".join(f"`{s['path']}`" for s in sources)
             + ". Cells are mean (min–max) over three repeats.", "",
             "**Problem 1: accuracy on the 47 answerable questions**", ""]
    lines += md_table(["Condition"] + [c[1] for c in P1_COLUMNS], p1)
    lines += ["", "**Problem 2: mapping the 35 test columns (cost per run)**", ""]
    lines += md_table(["Architecture"] + [c[2] for c in P2_COLUMNS], p2)
    return "\n".join(lines) + "\n"


def errors(stats: dict) -> list[list[float]]:
    """matplotlib asymmetric error bar (mean - min, max - mean) for one point."""
    return [[stats["mean"] - stats["min"]], [stats["max"] - stats["mean"]]]


def draw(p1: list[dict], p2: list[dict], out: Path) -> None:
    """Two panels, each its own axes: P1 accuracy against tokens, P2 strict F1 against cost."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker

    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.4))
    panels = [
        (left, p1, "accuracy", "input_tokens", lambda r: P1_STYLE[r["key"]][2],
         "Problem 1: accuracy against input tokens", "Mean input tokens per question (log scale)",
         "Answerable accuracy (n = 47)"),
        (right, p2, "f1", "cost_usd", lambda r: P2_STYLE[r["key"]][1],
         "Problem 2: strict F1 against cost", "Estimated cost per run (USD, 35 columns)",
         "Strict F1"),
    ]
    for ax, rows, y_key, x_key, colour, title, xlabel, ylabel in panels:
        for row in rows:
            x, y = row[x_key], row[y_key]
            ax.errorbar(x["mean"], y["mean"], xerr=errors(x), yerr=errors(y), fmt="o",
                        color=colour(row), markersize=9, markeredgecolor="white",
                        markeredgewidth=2, elinewidth=1.5, capsize=0, label=row["label"],
                        zorder=3)
            ax.annotate(f"{row['label']}  {y['mean']:.3f}", (x["max"], y["mean"]),
                        xytext=(10, 0), textcoords="offset points", va="center",
                        fontsize=9, color=TEXT)
        ax.set_ylim(0, 1)
        ax.set_title(title, loc="left", color=TEXT)
        ax.set_xlabel(xlabel, color=TEXT)
        ax.set_ylabel(ylabel, color=TEXT)
        ax.legend(loc="lower right", frameon=False, fontsize=9)
        style_axis(ax)
    left.set_xscale("log")
    left.set_xlim(1_500, 150_000)       # room for the direct labels right of each point
    ticks = [2_000, 5_000, 10_000, 20_000, 50_000, 100_000]
    left.xaxis.set_major_locator(matplotlib.ticker.FixedLocator(ticks))
    left.xaxis.set_major_formatter(matplotlib.ticker.FixedFormatter(
        [f"{t // 1000}k" for t in ticks]))
    left.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    right.set_xlim(0, max(r["cost_usd"]["max"] for r in p2) * 1.35)
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200)
    plt.close(fig)


def source(path: Path) -> tuple[dict, dict]:
    """({path, sha256}, parsed JSON) of one input summary."""
    data = path.read_bytes()
    try:
        shown = path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        shown = path.as_posix()
    return {"path": shown, "sha256": hashlib.sha256(data).hexdigest()}, json.loads(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--p1-summary", type=Path, required=True,
                        help="summary.json of a P1 test summary (scripts/p1_results_table.py)")
    parser.add_argument("--p2-summary", type=Path, required=True,
                        help="summary.json of a P2 test summary (scripts/p2_results_table.py)")
    parser.add_argument("--out", type=Path, default=None,
                        help="output folder (default: <results-dir>/<today>_p1_p2_comparison)")
    parser.add_argument("--no-figure", action="store_true", help="skip comparison.png")
    args = parser.parse_args(argv)
    try:
        (src1, s1), (src2, s2) = source(args.p1_summary), source(args.p2_summary)
        p1, p2 = p1_rows(s1), p2_rows(s2)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    out = args.out or (PROJECT_ROOT / load_config()["paths"]["results_dir"]
                       / f"{date.today():%Y-%m-%d}_p1_p2_comparison")
    out.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (out / "table.md").write_text(render_table(p1, p2, [src1, src2], generated_at),
                                  encoding="utf-8", newline="\n")
    if not args.no_figure:
        draw(p1, p2, out / "comparison.png")
    write_json(out / "summary.json", {"generated_at": generated_at, "sources": [src1, src2],
                                      "p1": p1, "p2": p2})
    print(f"wrote {out}")
    for row in p1 + p2:
        print(f"  {row['label']}: " + " | ".join(row["cells"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
