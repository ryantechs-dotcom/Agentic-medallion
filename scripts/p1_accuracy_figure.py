#!/usr/bin/env python
"""Draw the P1 answerable-accuracy figure of the report from the test summary.

    python scripts/p1_accuracy_figure.py \
        --summary results/2026-11-27_p1_test_summary/summary.json \
        --out docs/report_drafts/figures/p1_answerable_accuracy.png

Left panel: answerable accuracy per condition (mean of the repeats), with the min-max range over
the repeats as a black line. Right panel: the same accuracy by question type (conflict,
multihop, lookup). Every plotted value is read from `summary.json` (written by
scripts/p1_results_table.py); nothing is recomputed from the run folders. Needs matplotlib
(the `eda` extra).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CONDITIONS = {
    "c1_closed_book": ("C1", "C1 closed book", "#257de0"),
    "c2_long_context": ("C2", "C2 long context", "#f47230"),
    "c3_rag": ("C3", "C3 RAG", "#00b894"),
    "c4_rag_verify": ("C4", "C4 RAG + SQL", "#f2a600"),
}
QTYPES = ["conflict", "multihop", "lookup"]
GRID_COLOUR = "#e6e6e6"


def plotted_values(summary: dict) -> dict:
    """Pull the plotted numbers out of a P1 test summary.

    Returns {"conditions": [...], "overall": {cond: (mean, min, max)}, "overall_n": n,
    "by_type": {qtype: {cond: mean}}, "type_n": {qtype: n}}. Raises ValueError if a condition
    or metric is missing, or if the number of questions differs between repeats or conditions.
    """
    conditions = [c for c in CONDITIONS if c in summary["conditions"]]
    if len(conditions) != len(CONDITIONS):
        missing = sorted(set(CONDITIONS) - set(conditions))
        raise ValueError(f"summary lacks conditions: {missing}")

    def metric(condition: str, key: str) -> dict:
        try:
            return summary["conditions"][condition]["metrics"][key]
        except KeyError as exc:
            raise ValueError(f"{condition}: no metric {key}") from exc

    def single_n(key: str) -> int:
        counts = {n for c in conditions for n in metric(c, key)["n_values"]}
        if len(counts) != 1:
            raise ValueError(f"{key}: question counts differ across runs: {sorted(counts)}")
        return counts.pop()

    overall = {}
    for condition in conditions:
        m = metric(condition, "answerable_accuracy")
        overall[condition] = (m["mean"], m["min"], m["max"])
    by_type = {q: {c: metric(c, f"accuracy_qtype_{q}")["mean"] for c in conditions}
               for q in QTYPES}
    return {"conditions": conditions, "overall": overall,
            "overall_n": single_n("answerable_accuracy"), "by_type": by_type,
            "type_n": {q: single_n(f"accuracy_qtype_{q}") for q in QTYPES}}


def style_axis(ax) -> None:
    """Light horizontal grid, no box, no tick marks."""
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID_COLOUR)
    ax.yaxis.grid(True, color=GRID_COLOUR, linewidth=1)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def draw(values: dict, out: Path) -> None:
    """Write the two-panel figure to `out` (PNG, 200 dpi)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    conditions = values["conditions"]
    colours = [CONDITIONS[c][2] for c in conditions]
    fig, (left, right) = plt.subplots(1, 2, figsize=(11, 4.4),
                                      gridspec_kw={"width_ratios": [1, 1.6]})

    means = [values["overall"][c][0] for c in conditions]
    lows = [values["overall"][c][1] for c in conditions]
    highs = [values["overall"][c][2] for c in conditions]
    xs = range(len(conditions))
    left.bar(xs, means, width=0.62, color=colours)
    left.vlines(xs, lows, highs, color="#191919", linewidth=1.5)
    for x, mean, high in zip(xs, means, highs):
        left.text(x, max(mean, high) + 0.015, f"{mean:.3f}", ha="center", va="bottom",
                  fontsize=11)
    left.set_xticks(list(xs), [CONDITIONS[c][0] for c in conditions])
    left.set_ylim(0, 1)
    left.set_title(f"Answerable accuracy (n = {values['overall_n']})", loc="left")
    style_axis(left)

    width = 0.2
    for i, condition in enumerate(conditions):
        offsets = [q + (i - (len(conditions) - 1) / 2) * width for q in range(len(QTYPES))]
        heights = [values["by_type"][q][condition] for q in QTYPES]
        right.bar(offsets, heights, width=width * 0.9, color=colours[i],
                  label=CONDITIONS[condition][1])
        for x, h in zip(offsets, heights):
            right.text(x, h + 0.01, f"{h:.2f}", ha="center", va="bottom", fontsize=9)
    right.set_xticks(range(len(QTYPES)),
                     [f"{q} (n = {values['type_n'][q]})" for q in QTYPES])
    right.set_ylim(0, 1.08)
    right.set_title("By question type (answerable)", loc="left")
    right.legend(ncol=2, loc="upper left", frameon=False)
    style_axis(right)

    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=200)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--summary", type=Path, required=True,
                        help="summary.json of a P1 test summary folder")
    parser.add_argument("--out", type=Path, required=True, help="PNG file to write")
    args = parser.parse_args(argv)
    try:
        values = plotted_values(json.loads(args.summary.read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    draw(values, args.out)
    print(f"wrote {args.out}")
    for condition in values["conditions"]:
        mean, low, high = values["overall"][condition]
        by_type = ", ".join(f"{q} {values['by_type'][q][condition]:.3f}" for q in QTYPES)
        print(f"  {condition}: {mean:.3f} ({low:.3f}-{high:.3f}); {by_type}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
