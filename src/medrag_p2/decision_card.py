"""Human-in-the-loop decision cards for P2 specs that need a person (task 19).

A multi-agent run ends with some specs `needs_human`: the verifier rejected the proposer's spec,
the proposer revised it, and the verifier rejected it again (agents.py). A card puts one such
spec in front of a reviewer with what the proposer first wrote, what the verifier found, and
the evidence. The reviewer approves (optionally with an edited rule) or rejects it. An approved
cleaning rule is then applied to the Bronze column, so the reviewer sees its effect on the data
before anything is built on it. Two rule shapes run: a value mapping `A -> x, B -> y, else z`,
and a single SQL expression over the source table's own columns, such as
`COALESCE(stoptime, starttime)` (checked against a strict allowlist: known functions and the
table's columns only, so no sub-queries, other tables or statements). A rule of any other shape
(free text, an expression that fails the allowlist or does not run) or a mapping whose values
match no source value can't be approved here: it is refused, and the reviewer edits it or
rejects the card. NHANES tables are refused (P2 excludes
NHANES, and its special codes 7/9, 77/99 must never be mapped as values).

    python -m medrag_p2.decision_card --mock                  # MOCK spec, asks in the terminal
    python -m medrag_p2.decision_card --mock --decide approve --reviewer jack \
        --rule "F -> 8532, M -> 8507, else 0"
    python -m medrag_p2.decision_card --run results/<p2 run> --spec-id patients.dod

The mock is an illustration of the flow, not a result of any run. It writes to a folder whose
name ends in `_mock`. Real cards read the `needs_human` specs in a multi-agent run's
outputs.jsonl. Decisions go to decisions.jsonl, and each applied rule to its own
silver_preview_<qid>_<spec>_<UTC time>.csv, in
`<results_dir>/<UTC date>_p2_decision_card[_mock]/` (docs/contracts.md section 9). Only reads
the database (read-only connection).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from medrag import contracts, db
from medrag.config import PROJECT_ROOT, load_config
from medrag.evaluation.runner import append_jsonl, git_state, read_jsonl

IDENT = re.compile(r"^[A-Za-z0-9_]+$")
LABEL = re.compile(r"\s*\([^()]*\)$")         # `8532 (FEMALE)`: the label is not the value
ACTIONS = ("approve", "reject")
REFUSED_SCHEMA_PREFIXES = ("nhanes_",)
# words a rule expression may use besides the source table's column names
SQL_WORDS = frozenset(
    "cast try_cast coalesce nullif upper lower trim ltrim rtrim substr substring abs round "
    "length case when then else end and or not is null in between like as true false "
    "date timestamp varchar text integer int bigint double float decimal boolean".split())
SQL_TOKEN = re.compile(r"\s+|'(?:[^']|'')*'|\d+(?:\.\d+)?|[A-Za-z_][A-Za-z0-9_]*"
                       r"|<=|>=|<>|!=|\|\||[(),=<>+\-*/]")
PREVIEW_ROWS = 50                    # changed rows kept in an expression rule's preview


def needs_human_specs(row: dict) -> list[dict]:
    """The specs in one run_output row that wait for a person."""
    return [s for s in row.get("specs", []) if s.get("status") == "needs_human"]


def build_card(row: dict, spec_id: str) -> dict:
    """Collect what a reviewer needs for one needs_human spec of a multi-agent run_output row:
    the final spec, the proposer's first spec for it, and every verdict on it. A column can
    have several specs (`stoptime`, `stoptime#2`), so the first spec and the verdicts are
    matched on source column and target field, not on the column alone; a spec revised to
    another target falls back to the first spec of its column."""
    spec = next((s for s in needs_human_specs(row) if s["spec_id"] == spec_id), None)
    if spec is None:
        raise ValueError(f"no needs_human spec {spec_id!r} in this row")
    column, target = spec["source_column"], spec["target_field"]
    same_column = [s for s in row.get("initial_specs", []) if s["source_column"] == column]
    first = (next((s for s in same_column if s["target_field"] == target), None)
             or (same_column[0] if same_column else None))
    targets = {target, first["target_field"] if first else target}
    history = [v for v in row.get("verdicts", [])
               if v["spec"]["source_column"] == column and v["spec"]["target_field"] in targets]
    return {"spec_id": spec_id, "qid": row.get("qid"), "mock": bool(row.get("mock")),
            "spec": spec, "first_proposal": first, "verdicts": history}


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
    lines = (["MOCK SPEC - an illustration of the flow, not the output of any run"]
             if card.get("mock") else [])
    lines += [f"DECISION CARD  {card['spec_id']}",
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
    if impact is not None:
        lines += ["", "Impact if the default is approved:"]
        lines += ["  " + line for line in summarize(impact).splitlines()]
        if impact["executable"]:
            lines.append("  (This is what the rule changes. It does not test the verifier's "
                         "concern above.)")
    lines += ["", "Options:", "  approve  use the default rule as proposed",
              "  approve with --rule  use an edited rule",
              "  reject   leave the column unmapped for now"]
    return "\n".join(lines)


def rule_token(text: str, is_value: bool) -> str | None:
    """One key or value of a rule, quotes stripped; a value's trailing `(LABEL)` is dropped
    (`8532 (FEMALE)` -> `8532`). None if it is not a single token, e.g. the free text in
    `map F -> 8532 via gcpt lookup`."""
    text = text.strip()
    if is_value:
        text = LABEL.sub("", text)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1] or None
    if not text or re.search(r"[\s()]", text):
        return None
    return text


def parse_rule(rule: str) -> tuple[dict, str | None] | None:
    """Parse `A -> x, B -> y, else z` (also `else -> z`) into ({A: x, B: y}, z). None if the
    rule has another shape (free text or SQL): those need a person to implement them."""
    mapping: dict[str, str] = {}
    default = None
    for part in (p.strip() for p in rule.split(",")):
        if "->" in part:
            key, value = part.split("->", 1)
            key, value = rule_token(key, False), rule_token(value, True)
            if key is None or value is None or mapping.get(key, value) != value:
                return None
            if key.lower() == "else":
                default = value
            else:
                mapping[key] = value
        else:
            match = re.fullmatch(r"else\s+(.+)", part, re.IGNORECASE)
            default = rule_token(match.group(1), True) if match else None
            if default is None:
                return None
    return (mapping, default) if mapping else None


def same_value(key: str, value: object) -> bool:
    """Does a rule key name this source value? Numbers compare as numbers, so key `1` matches a
    DOUBLE 1.0 (whose str is '1.0'); everything else compares as text."""
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        try:
            number = Decimal(key)
            return float(number) == value if isinstance(value, float) else number == value
        except (InvalidOperation, ValueError):
            return False
    return key == str(value)


def not_executable(rule: str, reason: str, unmatched: list[str] | None = None) -> dict:
    return {"executable": False, "rule": rule, "reason": reason,
            "unmatched_keys": unmatched or []}


def sql_expression(rule: str, column: str, columns: set[str]) -> str | None:
    """`rule` as a SQL expression if it passes the allowlist, else None: every token is a
    literal, an operator, a word in SQL_WORDS or a column of the source table, the rule
    mentions the spec's own column, and nothing else (no `;`, quotes around names, comments,
    dots or prose) is in it. `--` and `/*` are refused: the engine would read them as a comment
    while this check reads on, so a quote inside the comment could hide SQL in a 'string'.
    Parentheses must balance, so the rule can't close the CAST it is wrapped in. A word right
    before a quote must be DATE or TIMESTAMP (a column named `e` would make `e'...'` an escape
    string, which reads quotes differently)."""
    text, tokens, pos = rule.strip().rstrip("."), [], 0
    while pos < len(text):
        match = SQL_TOKEN.match(text, pos)
        if match is None:
            return None
        tokens.append(match.group())
        pos = match.end()
    for a, b in zip(tokens, tokens[1:]):
        if a + b in ("--", "/*"):
            return None
        if (b[0] == "'" and re.match(r"[A-Za-z_]", a)
                and a.lower() not in ("date", "timestamp")):
            return None
    depth = 0
    for token in tokens:
        depth += {"(": 1, ")": -1}.get(token, 0)
        if depth < 0:
            return None
    if depth:
        return None
    words = {t.lower() for t in tokens if re.match(r"[A-Za-z_]", t)}
    if column.lower() not in words or not words <= SQL_WORDS | {c.lower() for c in columns}:
        return None
    return text


def apply_expression(con, spec: dict, rule: str, expression: str) -> dict:
    """Run a SQL-expression rule over its Bronze table, read only. Compares the result with
    the source column as text and keeps the first PREVIEW_ROWS changed rows as the preview.
    A rule that fails to run is reported as not executable."""
    schema, table, column = spec["source_schema"], spec["source_table"], spec["source_column"]
    base = (f'WITH t AS (SELECT CAST("{column}" AS VARCHAR) AS src, '
            f'CAST(({expression}) AS VARCHAR) AS silver FROM "{schema}"."{table}") ')
    try:
        total, null_result, null_source, changed = con.execute(
            base + "SELECT COUNT(*), COUNT(*) FILTER (WHERE silver IS NULL), "
            "COUNT(*) FILTER (WHERE src IS NULL), "
            "COUNT(*) FILTER (WHERE silver IS DISTINCT FROM src) FROM t").fetchone()
        sample = con.execute(base + "SELECT src, silver FROM t WHERE silver IS DISTINCT FROM src "
                             f"LIMIT {PREVIEW_ROWS}").fetchall()
    except Exception as exc:     # the expression is a model's text: any engine error means no
        return not_executable(rule, f"the SQL expression does not run: {str(exc)[:120]}")
    return {"executable": True, "rule": rule, "kind": "expression", "expression": expression,
            "rows": [{"source_value": src, "n": 1, "silver_value": silver}
                     for src, silver in sample],
            "n_rows": total, "n_changed": changed, "n_null_result": null_result,
            "n_null_source": null_source, "unmatched_keys": []}


def apply_rule(con, spec: dict, rule: str) -> dict:
    """Apply `rule` to the spec's Bronze column and report the effect. A value mapping gives one
    row per distinct source value with its count and Silver value, plus the rule keys that match
    no source value; a SQL expression gives its counts and a preview of the changed rows (see
    `apply_expression`). Read-only. Returns {"executable": False, "reason": ...} for a rule of
    another shape, a mapping that matches no source value, or an NHANES table."""
    parts = [spec["source_schema"], spec["source_table"], spec["source_column"]]
    if not all(IDENT.match(p) for p in parts):
        raise ValueError(f"unsafe identifier in {parts}")
    schema, table, column = parts
    if schema.lower().startswith(REFUSED_SCHEMA_PREFIXES):
        return not_executable(rule, f"{schema} is NHANES: P2 excludes it, and its special "
                              "codes (7/9, 77/99, ...) must never be mapped as values")
    parsed = parse_rule(rule)
    if parsed is None:
        columns = {r[0] for r in con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = ? AND table_name = ?", [schema, table]).fetchall()}
        expression = sql_expression(rule, column, columns)
        if expression is None:
            return not_executable(rule, "rule is not 'A -> x, ..., else z' with one value per "
                                  "key, nor a single SQL expression over the source table's "
                                  "columns; implement it by hand or edit it")
        return apply_expression(con, spec, rule, expression)
    values = con.execute(f'SELECT "{column}", COUNT(*) FROM "{schema}"."{table}" '
                         f'GROUP BY 1 ORDER BY 2 DESC').fetchall()
    mapping, default = parsed
    rows, used = [], set()
    for value, n in values:
        key = (None if value is None
               else next((k for k in mapping if same_value(k, value)), None))
        if key is not None:
            used.add(key)
        silver = None if value is None else mapping[key] if key is not None else default
        rows.append({"source_value": value, "n": n, "silver_value": silver})
    unmatched = [k for k in mapping if k not in used]
    if not used:
        return not_executable(rule, "no key of the rule matches a source value", unmatched)
    unmapped = sum(r["n"] for r in rows
                   if r["silver_value"] is None and r["source_value"] is not None)
    return {"executable": True, "rule": rule, "rows": rows,
            "n_rows": sum(r["n"] for r in rows), "n_unmapped": unmapped,
            "n_null_source": sum(r["n"] for r in rows if r["source_value"] is None),
            "unmatched_keys": unmatched}


def applied_summary(applied: dict) -> dict:
    """The short form of `apply_rule`'s result that goes into the decision record."""
    if applied.get("kind") == "expression":
        return {"kind": "expression", "expression": applied["expression"],
                "n_rows": applied["n_rows"], "n_changed": applied["n_changed"],
                "n_null_result": applied["n_null_result"],
                "n_null_source": applied["n_null_source"],
                "sample": [[r["source_value"], r["silver_value"]] for r in applied["rows"][:5]]}
    counts: dict[str, int] = {}
    for row in applied["rows"]:
        if row["silver_value"] is not None:
            counts[row["silver_value"]] = counts.get(row["silver_value"], 0) + row["n"]
    return {"n_rows": applied["n_rows"], "n_unmapped": applied["n_unmapped"],
            "n_null_source": applied["n_null_source"], "counts": counts,
            "unmatched_keys": applied["unmatched_keys"]}


def decide(card: dict, action: str, reviewer: str, rule: str | None = None, note: str = "",
           *, applied: dict | None = None, source: str = "mock", git: dict | None = None,
           now: datetime | None = None) -> dict:
    """The reviewer's decision as one log record. `rule` replaces the spec's rule on approval,
    and `applied` must be `apply_rule`'s result for the approved rule: an approval whose rule
    did not run on the data is refused (ValueError). `source` is the run folder name or
    "mock"; `git` defaults to `git_state()`."""
    if action not in ACTIONS:
        raise ValueError(f"action must be one of {ACTIONS}")
    if not reviewer.strip():
        raise ValueError("a reviewer name is required")
    spec = card["spec"]
    final_rule = (rule or spec["transform_rule"]) if action == "approve" else None
    if action == "approve":
        if applied is None or applied.get("rule") != final_rule:
            raise ValueError("approval needs apply_rule's result for the approved rule")
        if not applied["executable"]:
            raise ValueError(f"rule not executable, can't approve: {applied['reason']}")
    status = "verified" if action == "approve" else "rejected"
    resolved = contracts.validate(
        dict(spec, status=status, transform_rule=final_rule or spec["transform_rule"]),
        "p2_spec")
    return {"spec_id": card["spec_id"], "qid": card.get("qid"), "source": source,
            **(git or git_state()), "action": action, "reviewer": reviewer.strip(),
            "status": status, "rule": final_rule,
            "edited": bool(rule and rule != spec["transform_rule"]), "note": note,
            "spec": resolved,
            "applied": applied_summary(applied) if action == "approve" else None,
            "preview_csv": None,
            "decided_at": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")}


def mock_row() -> dict:
    """A MOCK multi-agent run_output row with one needs_human spec (patients.gender, whose
    values are in the real snapshot). The proposer swaps the two OMOP gender concept ids,
    the verifier rejects it twice, and a person has to settle it. Illustration only: the row
    is marked `mock` and the card says so."""
    def spec(rule: str, evidence: list) -> dict:
        return {"spec_id": "patients.gender", "source_schema": "mimic_demo_v1_0_core",
                "source_table": "patients", "source_column": "gender",
                "target_table": "person", "target_field": "gender_concept_id",
                "mapping_type": "concept_lookup", "target_type": "integer",
                "transform_rule": rule, "evidence": evidence, "confidence": 0.7,
                "status": "needs_human", "agent": "multi:proposer"}
    doc = {"doc": "omop/OMOP_CDMv5.3_Field_Level.csv", "section": "person.gender_concept_id"}
    values = {"sql": "SELECT gender, COUNT(*) FROM mimic_demo_v1_0_core.patients GROUP BY 1",
              "result": "F 43, M 57"}
    swapped = "F -> 8507, M -> 8532, else 0"
    reason = ("The rule sends F to 8507 and M to 8532, the reverse of the concept ids for "
              "female (8532) and male (8507).")
    final = contracts.validate(spec(swapped, [doc, values]), "p2_spec")
    first = dict(final, status="proposed", evidence=[doc])
    short = {k: final[k] for k in ("source_column", "target_table", "target_field",
                                   "mapping_type")}
    return {"qid": "mimic_demo_v1_0_core.patients", "mock": True, "specs": [final],
            "initial_specs": [first], "verdicts": [
                {"round": 1, "spec_id": "patients.gender", "status": "rejected",
                 "reason": reason, "spec": short},
                {"round": 2, "spec_id": "patients.gender", "status": "rejected",
                 "reason": "Revised rule still maps F to 8507.", "spec": short}]}


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")


def write_outputs(out: Path, decision: dict, applied: dict | None) -> dict:
    """Append the decision to decisions.jsonl and, for an applied rule, write its own Silver
    preview CSV (never overwriting one) and record the file name in the decision."""
    out.mkdir(parents=True, exist_ok=True)
    decision = dict(decision)
    if applied and applied.get("executable"):
        stamp = datetime.fromisoformat(decision["decided_at"]).strftime("%Y%m%dT%H%M%SZ")
        base = (f"silver_preview_{slug(decision['qid'] or 'no_qid')}_"
                f"{slug(decision['spec_id'])}_{stamp}")
        path, n = out / f"{base}.csv", 2
        while path.exists():
            path, n = out / f"{base}_{n}.csv", n + 1
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["source_value", "n", "silver_value"])
            w.writeheader()
            w.writerows(applied["rows"])
        decision["preview_csv"] = path.name
    append_jsonl(out / "decisions.jsonl", decision)
    return decision


def summarize(applied: dict) -> str:
    unmatched = applied.get("unmatched_keys") or []
    extra = [f"Rule keys matching no source value: {', '.join(unmatched)}"] if unmatched else []
    if not applied["executable"]:
        return "\n".join([f"Rule not applied: {applied['reason']}"] + extra)
    if applied.get("kind") == "expression":
        shown = applied["rows"][:5]
        return "\n".join(
            [f"Rule run as SQL on {applied['n_rows']} rows: {applied['n_changed']} change from "
             f"the source value, {applied['n_null_result']} give null "
             f"({applied['n_null_source']} null in the source). First changed rows:"]
            + [f"  {r['source_value']} -> {r['silver_value']}" for r in shown])
    lines = [f"Rule applied to {applied['n_rows']} rows "
             f"({applied['n_unmapped']} unmapped, {applied['n_null_source']} null source):"]
    lines += [f"  {r['source_value']!s:>6} x {r['n']:<4} -> {r['silver_value']}"
              for r in applied["rows"]]
    return "\n".join(lines + extra)


def results_folder(mock: bool, now: datetime | None = None) -> Path:
    """`<results_dir>/<UTC date>_p2_decision_card[_mock]/` (docs/contracts.md section 9)."""
    day = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    name = f"{day}_p2_decision_card" + ("_mock" if mock else "")
    return PROJECT_ROOT / load_config("p2")["paths"]["results_dir"] / name


def ask(prompt: str, valid: tuple[str, ...] | None = None) -> str:
    """Ask until the answer is non-empty (and one of `valid`, if given)."""
    while True:
        answer = input(prompt).strip()
        if valid is not None:
            answer = answer.lower()
        if answer and (valid is None or answer in valid):
            return answer
        print(f"  please enter {' or '.join(valid)}" if valid else "  an answer is required",
              file=sys.stderr)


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
    if args.rule is not None and args.decide == "reject":
        ap.error("--rule only applies to an approval, not to --decide reject")
    if args.reviewer is not None and not args.reviewer.strip():
        ap.error("--reviewer is empty")
    if args.run is not None and not (args.run / "outputs.jsonl").is_file():
        ap.error(f"{args.run} has no outputs.jsonl; pass a multi-agent P2 run folder")

    rows = [mock_row()] if args.mock else read_jsonl(args.run / "outputs.jsonl")
    cards = [(r, s["spec_id"]) for r in rows for s in needs_human_specs(r)
             if args.spec_id in (None, s["spec_id"])]
    if not cards:
        print("no needs_human spec found", file=sys.stderr)
        return 1
    card = build_card(*cards[0])
    spec, interactive = card["spec"], args.decide is None
    con = db.connect()
    try:
        print(render_card(card, apply_rule(con, spec, spec["transform_rule"])))
        while True:
            action = args.decide or ask("[approve/reject] > ", ACTIONS)
            rule, applied = args.rule, None
            if action == "reject":
                break
            if rule is None and interactive:
                rule = input(f"rule (Enter keeps: {spec['transform_rule']}) > ").strip() or None
            applied = apply_rule(con, spec, rule or spec["transform_rule"])
            if applied["executable"]:
                break
            print("\n" + summarize(applied), file=sys.stderr)
            if not interactive:
                print("refused: this rule can't be approved; nothing logged", file=sys.stderr)
                return 2
            print("approve with an edited rule, or reject", file=sys.stderr)
        reviewer = args.reviewer or ask("reviewer > ")
    except EOFError:
        print("\nno input; nothing logged", file=sys.stderr)
        return 1
    finally:
        con.close()
    decision = decide(card, action, reviewer, rule, args.note, applied=applied,
                      source="mock" if args.mock else args.run.name)
    if applied is not None:
        print("\n" + summarize(applied))
    out = results_folder(args.mock)
    decision = write_outputs(out, decision, applied)
    try:
        shown = out.relative_to(PROJECT_ROOT)
    except ValueError:
        shown = out
    print(f"\n{decision['action']} by {decision['reviewer']} -> status {decision['status']}; "
          f"logged in {shown.as_posix()}/decisions.jsonl"
          + (f", preview {decision['preview_csv']}" if decision["preview_csv"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
