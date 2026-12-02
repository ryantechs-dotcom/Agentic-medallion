"""Human-in-the-loop decision cards for P2 specs that need a person (task 19).

A multi-agent run ends with some specs `needs_human`: the verifier rejected the proposer's spec,
the proposer revised it, and the verifier rejected it again (agents.py). A card puts one such
spec in front of a reviewer with what the proposer first wrote, what the verifier found, and
the evidence. The reviewer approves (optionally with an edited rule) or rejects it. An approved
cleaning rule of the form `A -> x, B -> y, else z` is then applied to the Bronze column, so the
reviewer sees its effect on the data before anything is built on it.

    python -m medrag_p2.decision_card --mock                  # MOCK spec, asks in the terminal
    python -m medrag_p2.decision_card --mock --decide approve --reviewer jack \
        --rule "F -> 8532, M -> 8507, else 0"
    python -m medrag_p2.decision_card --run results/<p2 run> --spec-id patients.dod

The mock is an illustration of the flow, not a result of any run. It writes to a folder whose
name ends in `_mock`. Real cards read the `needs_human` specs in a multi-agent run's
outputs.jsonl. Decisions go to decisions.jsonl and the applied rule to silver_preview_*.csv in
`results/<date>_p2_decision_card[_mock]/`. Only reads the database (read-only connection).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from medrag import contracts, db
from medrag.config import PROJECT_ROOT
from medrag.evaluation.runner import read_jsonl

IDENT = re.compile(r"^[A-Za-z0-9_]+$")
ACTIONS = ("approve", "reject")


def needs_human_specs(row: dict) -> list[dict]:
    """The specs in one run_output row that wait for a person."""
    return [s for s in row.get("specs", []) if s.get("status") == "needs_human"]


def build_card(row: dict, spec_id: str) -> dict:
    """Collect what a reviewer needs for one needs_human spec of a multi-agent run_output row:
    the final spec, the proposer's first spec for the same column, and every verdict on it."""
    spec = next((s for s in needs_human_specs(row) if s["spec_id"] == spec_id), None)
    if spec is None:
        raise ValueError(f"no needs_human spec {spec_id!r} in this row")
    column = spec["source_column"]
    first = next((s for s in row.get("initial_specs", []) if s["source_column"] == column), None)
    history = [v for v in row.get("verdicts", []) if v["spec"]["source_column"] == column]
    return {"spec_id": spec_id, "spec": spec, "first_proposal": first, "verdicts": history}


def describe(spec: dict | None) -> str:
    if spec is None:
        return "(none)"
    target = ("not_mapped" if not spec["target_table"]
              else f"{spec['target_table']}.{spec['target_field']}")
    return f"{target}  [{spec['mapping_type']}]  rule: {spec['transform_rule'] or '-'}"


def render_card(card: dict, impact: dict | None = None) -> str:
    """The card as plain text (src/medrag_p2/CLAUDE.md, HITL): the question, doc and data
    evidence, impact of the proposed default, and the options. `impact` is `apply_rule`'s
    result for the proposed rule, if the database is available."""
    spec = card["spec"]
    docs = [e for e in spec["evidence"] if e.get("doc")]
    data = [e for e in spec["evidence"] if e.get("sql")]
    lines = [f"DECISION CARD  {card['spec_id']}",
             f"Question: how should {spec['source_schema']}.{spec['source_table']}."
             f"{spec['source_column']} be mapped, and with what rule?",
             f"Agent {spec['agent']}, confidence {spec['confidence']}", "",
             f"First proposal: {describe(card['first_proposal'])}",
             f"Final proposal (the default): {describe(spec)}", "", "Verifier:"]
    lines += [f"  round {v['round']}: {v['status']}. {v['reason']}" for v in card["verdicts"]]
    lines.append("Doc evidence:")
    lines += [f"  {e['doc']}#{e['section']}" for e in docs] or ["  (none cited)"]
    lines.append("Data evidence:")
    lines += [f"  {e['sql']} -> {e.get('result', '')}" for e in data] or ["  (none cited)"]
    if impact and impact.get("executable"):
        lines += ["", "Impact if the default is approved: "
                  + summarize(impact).replace("\n", "\n  ")]
    lines += ["", "Options:", "  approve  use the default rule as proposed",
              "  approve with --rule  use an edited rule",
              "  reject   leave the column unmapped for now"]
    return "\n".join(lines)


def parse_rule(rule: str) -> tuple[dict, str | None] | None:
    """Parse `A -> x, B -> y, else z` (also `else -> z`) into ({A: x, B: y}, z). None if the
    rule has another shape (free text or SQL): those need a person to implement them."""
    mapping, default = {}, None
    for part in (p.strip() for p in rule.split(",")):
        if part.lower().startswith("else") and "->" not in part:
            default = part[4:].strip().strip("'\"") or None
            if default is None:
                return None
        elif "->" in part:
            key, value = (x.strip().strip("'\"") for x in part.split("->", 1))
            if not key:
                return None
            if key.lower() == "else":
                default = value
            else:
                mapping[key] = value
        else:
            return None
    return (mapping, default) if mapping else None


def apply_rule(con, spec: dict, rule: str) -> dict:
    """Apply `rule` to the spec's Bronze column and report the effect: one row per distinct
    source value with its count and the Silver value. Read-only. Returns
    {"executable": False, "reason": ...} for a rule that is not a plain mapping."""
    parsed = parse_rule(rule)
    if parsed is None:
        return {"executable": False,
                "reason": "rule is not 'A -> x, ..., else z'; implement by hand"}
    parts = [spec["source_schema"], spec["source_table"], spec["source_column"]]
    if not all(IDENT.match(p) for p in parts):
        raise ValueError(f"unsafe identifier in {parts}")
    schema, table, column = parts
    values = con.execute(f'SELECT "{column}", COUNT(*) FROM "{schema}"."{table}" '
                         f'GROUP BY 1 ORDER BY 2 DESC').fetchall()
    mapping, default = parsed
    rows = [{"source_value": v, "n": n,
             "silver_value": mapping.get(str(v), default) if v is not None else None}
            for v, n in values]
    total = sum(r["n"] for r in rows)
    unmapped = sum(r["n"] for r in rows
                   if r["silver_value"] is None and r["source_value"] is not None)
    return {"executable": True, "rows": rows, "n_rows": total, "n_unmapped": unmapped,
            "n_null_source": sum(r["n"] for r in rows if r["source_value"] is None)}


def decide(card: dict, action: str, reviewer: str, rule: str | None = None, note: str = "",
           now: datetime | None = None) -> dict:
    """The reviewer's decision as one log record. `rule` replaces the spec's rule on approval."""
    if action not in ACTIONS:
        raise ValueError(f"action must be one of {ACTIONS}")
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    spec = card["spec"]
    final_rule = (rule or spec["transform_rule"]) if action == "approve" else None
    return {"spec_id": card["spec_id"], "action": action, "reviewer": reviewer.strip(),
            "status": "verified" if action == "approve" else "rejected",
            "rule": final_rule, "edited": bool(rule and rule != spec["transform_rule"]),
            "note": note, "decided_at": (now or datetime.now(timezone.utc)).isoformat(
                timespec="seconds")}


def mock_row() -> dict:
    """A MOCK multi-agent run_output row with one needs_human spec (patients.gender, whose
    values are in the real snapshot). The proposer swaps the two OMOP gender concept ids,
    the verifier rejects it twice, and a person has to settle it. Illustration only."""
    def spec(rule: str, evidence: list) -> dict:
        return {"spec_id": "patients.gender", "source_schema": "mimic_demo_v1_0_core",
                "source_table": "patients", "source_column": "gender",
                "target_table": "person", "target_field": "gender_concept_id",
                "mapping_type": "concept_lookup", "target_type": "integer",
                "transform_rule": rule, "evidence": evidence, "confidence": 0.7,
                "status": "needs_human", "agent": "multi:proposer"}
    values = {"sql": "SELECT gender, COUNT(*) FROM mimic_demo_v1_0_core.patients GROUP BY 1",
              "result": "F 43, M 57"}
    swapped = "F -> 8507, M -> 8532, else 0"
    reason = ("The rule sends F to 8507 and M to 8532, the reverse of the concept ids for "
              "female (8532) and male (8507).")
    final = contracts.validate(spec(swapped, [values]), "p2_spec")
    first = dict(final, status="proposed", evidence=[])
    return {"qid": "patients", "specs": [final], "initial_specs": [first], "verdicts": [
        {"round": 1, "spec_id": "patients.gender", "status": "rejected", "reason": reason,
         "spec": {k: final[k] for k in ("source_column", "target_table", "target_field",
                                        "mapping_type")}},
        {"round": 2, "spec_id": "patients.gender", "status": "rejected",
         "reason": "Revised rule still maps F to 8507.",
         "spec": {k: final[k] for k in ("source_column", "target_table", "target_field",
                                        "mapping_type")}}]}


def write_outputs(out: Path, decision: dict, applied: dict | None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "decisions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(decision, sort_keys=True) + "\n")
    if applied and applied.get("executable"):
        path = out / f"silver_preview_{decision['spec_id'].replace('.', '_')}.csv"
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["source_value", "n", "silver_value"])
            w.writeheader()
            w.writerows(applied["rows"])


def summarize(applied: dict) -> str:
    if not applied["executable"]:
        return f"Rule not applied: {applied['reason']}"
    lines = [f"Rule applied to {applied['n_rows']} rows "
             f"({applied['n_unmapped']} unmapped, {applied['n_null_source']} null source):"]
    lines += [f"  {r['source_value']!s:>6} x {r['n']:<4} -> {r['silver_value']}"
              for r in applied["rows"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--mock", action="store_true", help="use the built-in MOCK spec")
    src.add_argument("--run", type=Path, help="a multi-agent P2 run folder")
    ap.add_argument("--spec-id", help="needs_human spec to show (default: the first one)")
    ap.add_argument("--decide", choices=ACTIONS, help="skip the prompt")
    ap.add_argument("--rule", help="edited rule to approve instead of the proposed one")
    ap.add_argument("--reviewer", help="who decides (asked if missing)")
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)

    rows = [mock_row()] if args.mock else read_jsonl(args.run / "outputs.jsonl")
    cards = [(r, s["spec_id"]) for r in rows for s in needs_human_specs(r)
             if args.spec_id in (None, s["spec_id"])]
    if not cards:
        print("no needs_human spec found", file=sys.stderr)
        return 1
    card = build_card(*cards[0])
    con = db.connect()
    try:
        print(render_card(card, apply_rule(con, card["spec"], card["spec"]["transform_rule"])))
    finally:
        con.close()
    action = args.decide or input("[approve/reject] > ").strip().lower()
    rule = args.rule
    if action == "approve" and rule is None and not args.decide:
        rule = input(f"rule (Enter keeps: {card['spec']['transform_rule']}) > ").strip() or None
    reviewer = args.reviewer or input("reviewer > ")
    decision = decide(card, action, reviewer, rule, args.note)
    applied = None
    if decision["status"] == "verified":
        con = db.connect()
        try:
            applied = apply_rule(con, card["spec"], decision["rule"])
        finally:
            con.close()
        print("\n" + summarize(applied))
    suffix = "_mock" if args.mock else ""
    out = PROJECT_ROOT / "results" / f"{date.today().isoformat()}_p2_decision_card{suffix}"
    write_outputs(out, decision, applied)
    print(f"\n{decision['action']} by {decision['reviewer']} -> status {decision['status']}; "
          f"logged in {out.relative_to(PROJECT_ROOT)}/decisions.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
