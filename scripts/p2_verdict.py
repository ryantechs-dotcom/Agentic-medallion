#!/usr/bin/env python
"""Apply the P2 win rule (D29) to a summary folder from scripts/p2_results_table.py.

    python scripts/p2_verdict.py results/2026-12-05_p2_test_summary

Reads `summary.json` and writes `verdict.json` next to it:
- the headline metric is overall strict `f1`, per repeat, from `overall.f1.values`;
- a repeat with no F1 (None: it made no specs) counts as 0 for the rule, although the table's
  mean leaves it out (D29);
- the architecture with the higher mean wins if the two min-max ranges don't overlap; ranges
  that touch count as overlapping, and so does a tie. Otherwise: "no clear difference".
- unequal repeat counts are applied as is and both counts are reported.
The output records the sha256 of the summary.json it read, so the verdict traces to it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ARCHS = ("single", "multi")
NO_CLEAR = "no clear difference"


def arch_stats(values: list[float | None]) -> dict:
    """Mean, min and max of the per-repeat values, None counted as 0."""
    if not values:
        raise ValueError("no repeats")
    scored = [0.0 if v is None else float(v) for v in values]
    return {"values_none_as_0": scored, "n": len(scored),
            "n_none": sum(v is None for v in values),
            "mean": round(sum(scored) / len(scored), 4),
            "min": min(scored), "max": max(scored)}


def verdict(summary: dict) -> dict:
    """D29 verdict for the single and multi architectures of one summary."""
    archs = summary.get("architectures", {})
    missing = [a for a in ARCHS if a not in archs]
    if missing:
        raise ValueError(f"summary has no runs for: {', '.join(missing)}")
    stats = {a: arch_stats(archs[a]["metrics"]["overall"]["f1"]["values"]) for a in ARCHS}
    single, multi = stats["single"], stats["multi"]
    overlap = not (single["max"] < multi["min"] or multi["max"] < single["min"])
    if overlap or single["mean"] == multi["mean"]:
        winner = NO_CLEAR
    else:
        winner = "multi" if multi["mean"] > single["mean"] else "single"
    return {"rule": "D29", "metric": "overall strict f1 per repeat, None as 0",
            "split": summary.get("split"), "git_commit": summary.get("git_commit"),
            "stats": stats, "ranges_overlap_or_touch": overlap, "verdict": winner}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("summary_dir", type=Path, help="folder holding summary.json")
    args = parser.parse_args(argv)
    path = args.summary_dir / "summary.json"
    try:
        raw = path.read_bytes()
        out = verdict(json.loads(raw))
    except (OSError, ValueError, KeyError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    out["summary_sha256"] = hashlib.sha256(raw).hexdigest()
    (args.summary_dir / "verdict.json").write_text(json.dumps(out, indent=1) + "\n",
                                                   encoding="utf-8")
    print(f"{out['verdict']} (single {out['stats']['single']['mean']}, "
          f"multi {out['stats']['multi']['mean']}; overlap {out['ranges_overlap_or_touch']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
