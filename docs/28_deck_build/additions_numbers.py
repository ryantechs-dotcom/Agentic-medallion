"""Collect the numbers for the deck additions (other models, scale, tokenomics).

Reads only run folders, configs, the read-only snapshot and the P2 decision log (Drive
04_results/p2/2026-12-05_p2_decision_card/decisions.jsonl), writes additions_numbers.json next
to this file and prints every value, so each number on the slides traces to a file.

    MEDRAG_DATA_DIR=<snapshot dir> python docs/28_deck_build/additions_numbers.py <decisions.jsonl>
"""
import json
import sys
from pathlib import Path
from statistics import mean

from medrag.db import connect

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "results"
P1_SUMMARY = "2026-12-01_p1_test_summary"
P2_SUMMARY = "2026-12-05_p2_test_summary"
MIMIC_SCHEMAS = ("mimic_demo_v1_0_core", "mimic_demo_v1_0_hosp", "mimic_demo_v1_0_icu")
OUT = Path(__file__).with_name("additions_numbers.json")
CARD_SPEC = "prescriptions.stoptime#2"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def p1_costs() -> dict:
    """Per-question answer and judge cost (CLI list-price estimate), mean over repeats."""
    summary = read_json(RESULTS / P1_SUMMARY / "summary.json")
    out = {"summary": P1_SUMMARY, "git_commit": summary["git_commit"], "conditions": {}}
    for cond, info in summary["conditions"].items():
        answer, judge, cache_share, out_tokens = [], [], [], []
        for folder in info["folders"]:
            metrics = read_json(RESULTS / folder / "metrics.json")
            n = metrics["overall"]["n"]
            answer.append(metrics["answer_cost_usd_estimate"] / n)
            judge.append(metrics["judge_cost_usd_estimate"] / n)
            out_tokens.append(metrics["overall"]["mean_output_tokens"])
            cached = total = 0
            with open(RESULTS / folder / "outputs.jsonl", encoding="utf-8") as fh:
                for line in fh:
                    usage = json.loads(line).get("usage") or {}
                    cached += usage.get("cache_read_input_tokens", 0)
                    total += usage.get("input_tokens", 0)
            cache_share.append(cached / total if total else 0.0)
        m = info["metrics"]
        out["conditions"][cond] = {
            "folders": info["folders"],
            "answerable_accuracy": m["answerable_accuracy"]["mean"],
            "mean_input_tokens": m["mean_input_tokens"]["mean"],
            "mean_output_tokens": mean(out_tokens),
            "mean_latency_s": m["mean_latency_s"]["mean"],
            "answer_usd_per_question": mean(answer),
            "judge_usd_per_question": mean(judge),
            "cache_read_share_of_input": mean(cache_share),
        }
    return out


def p2_costs() -> dict:
    """Cost block of the P2 test runs, mean over repeats (from the P2 test summary)."""
    summary = read_json(RESULTS / P2_SUMMARY / "summary.json")
    out = {"summary": P2_SUMMARY, "git_commit": summary["git_commit"]}
    for arch, info in summary["architectures"].items():
        cost = info["metrics"]["cost"]
        n_cols = info["metrics"]["overall"]["n_columns"]["mean"]
        means = {key: cost[key]["mean"] for key in (
            "model_calls", "tool_calls", "input_tokens", "output_tokens", "latency_s",
            "cost_usd_estimate", "needs_human_specs")}
        out[arch] = {
            "folders": info["folders"],
            "n_repeats": info["n_repeats"],
            **means,
            "n_columns": n_cols,
            "usd_per_column": means["cost_usd_estimate"] / n_cols,
            "input_tokens_per_column": means["input_tokens"] / n_cols,
        }
    return out


def mimic_schema_size() -> dict:
    """Tables and columns in the MIMIC-IV v1.0 demo (same schema as the full release)."""
    placeholders = ", ".join("?" for _ in MIMIC_SCHEMAS)
    with connect() as con:
        tables, columns = con.execute(
            "SELECT COUNT(DISTINCT table_schema || '.' || table_name), COUNT(*) "
            f"FROM information_schema.columns WHERE table_schema IN ({placeholders})",
            list(MIMIC_SCHEMAS)).fetchone()
        patients = con.execute(
            "SELECT COUNT(*) FROM mimic_demo_v1_0_core.patients").fetchone()[0]
        chartevents = con.execute(
            "SELECT COUNT(*) FROM mimic_demo_v1_0_icu.chartevents").fetchone()[0]
    return {"schemas": list(MIMIC_SCHEMAS), "tables": tables, "columns": columns,
            "patients": patients, "chartevents_rows": chartevents}


def stoptime_trace(decisions: Path) -> dict:
    """The prescriptions.stoptime example: snapshot counts plus the logged human decision."""
    with connect() as con:
        total, null, inverted = con.execute(
            "SELECT COUNT(*), COUNT(*) FILTER (WHERE stoptime IS NULL), "
            "COUNT(*) FILTER (WHERE stoptime < starttime) "
            "FROM mimic_demo_v1_0_hosp.prescriptions").fetchone()
        # Same gap measure and bins as make_figures.fig_stoptime, so text matches the chart.
        hours = sorted(r[0] for r in con.execute(
            "SELECT date_diff('minute', stoptime, starttime) / 60.0 "
            "FROM mimic_demo_v1_0_hosp.prescriptions WHERE stoptime < starttime").fetchall())
    log = next(json.loads(line) for line in decisions.read_text(encoding="utf-8").splitlines()
               if line and json.loads(line)["spec_id"] == CARD_SPEC)
    spec = log["spec"]
    over_1d = sum(h > 24 for h in hours)
    return {"spec_id": CARD_SPEC, "rows": total, "null": null, "inverted": inverted,
            "over_1d": over_1d, "share_le_24h": (len(hours) - over_1d) / len(hours),
            "median_h": hours[len(hours) // 2],
            "target": f"{spec['target_table']}.{spec['target_field']}",
            "doc": spec["evidence"][0]["doc"], "run": log["source"],
            "action": log["action"], "edited": log["edited"], "reviewer": log["reviewer"],
            "rule": log["rule"], "n_changed": log["applied"]["n_changed"],
            "n_rows": log["applied"]["n_rows"], "note": log["note"]}


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    numbers = {"p1": p1_costs(), "p2_test": p2_costs(), "mimic_v1_0": mimic_schema_size(),
               "stoptime": stoptime_trace(Path(sys.argv[1]))}
    OUT.write_text(json.dumps(numbers, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(numbers, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
