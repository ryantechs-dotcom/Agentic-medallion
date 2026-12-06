"""Decision cards (task 19): card contents, rule parsing and applying, the decision record and
the CLI end to end. No snapshot needed: rules run on small in-memory tables, and the CLI's
database, git state and results folder are replaced by test doubles."""
import json

import duckdb
import pytest

from medrag import contracts
from medrag.config import load_config
from medrag.evaluation.runner import read_jsonl, write_jsonl
from medrag_p2 import agents, tools
from medrag_p2 import decision_card as dc
from medrag_p2 import run as p2_run

GIT = {"git_commit": "abc1234", "git_dirty": False}
FIXED_RULE = "F -> 8532, M -> 8507, else 0"
SWAPPED_RULE = "F -> 8507, M -> 8532, else 0"


def card():
    return dc.build_card(dc.mock_row(), "patients.gender")


def memory_db():
    con = duckdb.connect()
    con.execute("CREATE SCHEMA s")
    con.execute("CREATE TABLE s.t AS SELECT * FROM "
                "(VALUES ('F'), ('F'), ('M'), ('X'), (NULL)) v(g)")
    return con


def patients_db():
    """Stands in for db.connect(): the mock spec's column with the snapshot's counts."""
    con = duckdb.connect()
    con.execute("CREATE SCHEMA mimic_demo_v1_0_core")
    con.execute("CREATE TABLE mimic_demo_v1_0_core.patients AS SELECT CASE WHEN i < 43 "
                "THEN 'F' ELSE 'M' END AS gender FROM range(100) r(i)")
    return con


def spec(rule="F -> 1, M -> 2, else 0", schema="s", table="t", column="g"):
    return {"source_schema": schema, "source_table": table, "source_column": column,
            "transform_rule": rule}


def silver(applied):
    return {r["source_value"]: r["silver_value"] for r in applied["rows"]}


def approve(c, rule=None, con=None):
    """decide() for an approval, with the rule applied first as the CLI does."""
    applied = dc.apply_rule(con or patients_db(), c["spec"], rule or c["spec"]["transform_rule"])
    return dc.decide(c, "approve", "jack", rule, applied=applied, git=GIT)


# --- card ----------------------------------------------------------------------------------

def test_mock_row_has_one_needs_human_spec_that_validates():
    row = dc.mock_row()
    assert [s["spec_id"] for s in dc.needs_human_specs(row)] == ["patients.gender"]
    assert row["mock"] is True
    contracts.validate(row["specs"][0], "p2_spec")


def test_card_collects_first_proposal_verdicts_and_evidence():
    c = card()
    assert c["first_proposal"]["status"] == "proposed"
    assert [v["round"] for v in c["verdicts"]] == [1, 2]
    text = dc.render_card(c)
    for part in ("MOCK SPEC", "Question:", "Doc evidence:", "Data evidence:", "Options:",
                 "round 2: rejected",
                 "omop/OMOP_CDMv5.3_Field_Level.csv#person.gender_concept_id"):
        assert part in text


def test_card_impact_block_lists_the_default_rule_effect():
    c = card()
    text = dc.render_card(c, dc.apply_rule(patients_db(), c["spec"], c["spec"]["transform_rule"]))
    block = text.split("Impact if the default is approved:\n", 1)[1].split("\n\n", 1)[0]
    assert block.splitlines() == ["  Rule applied to 100 rows (0 unmapped, 0 null source):",
                                  "         M x 57   -> 8532",
                                  "         F x 43   -> 8507",
                                  "  (This is what the rule changes. It does not test the "
                                  "verifier's concern above.)"]


def test_card_impact_block_says_when_the_default_cannot_run():
    c = card()
    text = dc.render_card(c, dc.apply_rule(patients_db(), c["spec"], "look it up"))
    assert "Impact if the default is approved:\n  Rule not applied: rule is not" in text


def test_card_for_a_spec_that_does_not_need_a_person_is_refused():
    with pytest.raises(ValueError):
        dc.build_card(dc.mock_row(), "patients.dod")


# --- parsing and applying rules ------------------------------------------------------------

@pytest.mark.parametrize("rule,expected", [
    ("F -> 8532, M -> 8507, else 0", ({"F": "8532", "M": "8507"}, "0")),
    ("F -> 8532 (FEMALE), M -> 8507 (MALE), else 0", ({"F": "8532", "M": "8507"}, "0")),
    ("F -> 1, M -> 2", ({"F": "1", "M": "2"}, None)),
    ("'F' -> 'a', else -> 'b'", ({"F": "a"}, "b")),
    ("map F -> 8532 via gcpt lookup, else 0", None),
    ("lookup careunit in lk_visit_concept (e.g. Emergency Department [Observation] -> 8870)",
     None),
    ("F -> 1, F -> 2", None),
    ("round to 2 decimals", None), ("else 0", None), ("", None)])
def test_parse_rule(rule, expected):
    assert dc.parse_rule(rule) == expected


def test_apply_rule_counts_mapped_unmapped_and_null():
    applied = dc.apply_rule(memory_db(), spec("F -> 1, M -> 2"), "F -> 1, M -> 2")
    assert applied["n_rows"] == 5 and applied["n_unmapped"] == 1       # X has no mapping
    assert applied["n_null_source"] == 1 and applied["unmatched_keys"] == []
    assert silver(applied) == {"F": "1", "M": "2", "X": None, None: None}


def test_else_covers_unlisted_values():
    applied = dc.apply_rule(memory_db(), spec(), "F -> 1, M -> 2, else 0")
    assert applied["n_unmapped"] == 0 and silver(applied)["X"] == "0"


def test_free_text_rule_is_not_applied():
    assert dc.apply_rule(memory_db(), spec(), "trim and lower-case")["executable"] is False


def test_free_text_rule_with_an_arrow_is_not_executable():           # 1(a)
    applied = dc.apply_rule(memory_db(), spec(), "map F -> 8532 via gcpt lookup, else 0")
    assert applied["executable"] is False
    with pytest.raises(ValueError, match="not executable"):
        dc.decide(card(), "approve", "jack", applied=dict(applied, rule=SWAPPED_RULE), git=GIT)


def test_ground_truth_labels_are_dropped_from_silver_values():       # 1(b)
    rule = "F -> 8532 (FEMALE), M -> 8507 (MALE), else 0"
    applied = dc.apply_rule(memory_db(), spec(rule), rule)
    assert silver(applied) == {"F": "8532", "M": "8507", "X": "0", None: None}


@pytest.mark.parametrize("sql_type,rule", [("DOUBLE", "1 -> a, 2 -> b"),
                                           ("INTEGER", "1.0 -> a, 2 -> b"),
                                           ("DECIMAL(4,1)", "1 -> a, 2.0 -> b")])
def test_whole_number_keys_match_numeric_source_values(sql_type, rule):   # 1(c)
    con = duckdb.connect()
    con.execute("CREATE SCHEMA s")
    con.execute(f"CREATE TABLE s.n AS SELECT CAST(v AS {sql_type}) AS x "
                "FROM (VALUES (1), (1), (2), (3)) t(v)")
    applied = dc.apply_rule(con, spec(rule, table="n", column="x"), rule)
    assert sorted((float(k), v) for k, v in silver(applied).items()) == [
        (1.0, "a"), (2.0, "b"), (3.0, None)]
    assert applied["unmatched_keys"] == []


def test_keys_that_match_no_value_are_reported():                    # 1(d)
    applied = dc.apply_rule(memory_db(), spec(), "F -> 1, M -> 2, Z -> 9, else 0")
    assert applied["executable"] is True and applied["unmatched_keys"] == ["Z"]
    assert "Rule keys matching no source value: Z" in dc.summarize(applied)


def test_rule_matching_no_source_value_is_not_executable():          # 1(d)
    applied = dc.apply_rule(memory_db(), spec(), "female -> 8532, male -> 8507, else 0")
    assert applied["executable"] is False
    assert applied["unmatched_keys"] == ["female", "male"]


def test_nhanes_tables_are_refused(tiny_db):                         # 1(e)
    nhanes = spec("1 -> 8507, 2 -> 8532", "nhanes_2017_2018", "demo_j", "RIAGENDR")
    applied = dc.apply_rule(tiny_db, nhanes, nhanes["transform_rule"])
    assert applied["executable"] is False and "NHANES" in applied["reason"]


def test_unsafe_identifier_is_rejected():
    bad = dict(spec(), source_table='t"; DROP TABLE x; --')
    with pytest.raises(ValueError):
        dc.apply_rule(memory_db(), bad, "F -> 1")


# --- the decision record -------------------------------------------------------------------

def test_decision_records_edit_provenance_spec_and_applied_summary():
    c = card()
    edited = approve(c, FIXED_RULE)
    assert edited["status"] == "verified" and edited["edited"] is True
    assert (edited["source"], edited["qid"], edited["git_commit"]) == (
        "mock", "mimic_demo_v1_0_core.patients", "abc1234")
    assert edited["spec"]["status"] == "verified"
    assert edited["spec"]["transform_rule"] == FIXED_RULE
    contracts.validate(edited["spec"], "p2_spec")
    assert edited["applied"] == {"n_rows": 100, "n_unmapped": 0, "n_null_source": 0,
                                 "counts": {"8507": 57, "8532": 43}, "unmatched_keys": []}
    kept = approve(c)
    assert kept["rule"] == c["spec"]["transform_rule"] and kept["edited"] is False


def test_reject_records_the_rejected_spec_without_a_rule():
    rejected = dc.decide(card(), "reject", "jack", note="leave unmapped", git=GIT)
    assert rejected["status"] == "rejected" and rejected["rule"] is None
    assert rejected["spec"]["status"] == "rejected" and rejected["applied"] is None


def test_approval_needs_the_applied_result_of_the_same_rule():
    c = card()
    applied = dc.apply_rule(patients_db(), c["spec"], SWAPPED_RULE)
    with pytest.raises(ValueError):
        dc.decide(c, "approve", "jack", git=GIT)
    with pytest.raises(ValueError):
        dc.decide(c, "approve", "jack", FIXED_RULE, applied=applied, git=GIT)


def test_decision_needs_a_known_action_and_a_reviewer():
    with pytest.raises(ValueError):
        dc.decide(card(), "maybe", "jack", git=GIT)
    with pytest.raises(ValueError):
        dc.decide(card(), "reject", "  ", git=GIT)


def test_each_decision_gets_its_own_preview_csv(tmp_path):
    c = card()
    con = patients_db()
    applied = dc.apply_rule(con, c["spec"], FIXED_RULE)
    first = dc.write_outputs(tmp_path, approve(c, FIXED_RULE, con), applied)
    second = dc.write_outputs(tmp_path, dict(first, preview_csv=None), applied)
    assert first["preview_csv"].startswith(
        "silver_preview_mimic_demo_v1_0_core_patients_patients_gender_")
    assert second["preview_csv"] != first["preview_csv"]           # same second: suffixed
    assert [d["preview_csv"] for d in read_jsonl(tmp_path / "decisions.jsonl")] == [
        first["preview_csv"], second["preview_csv"]]


# --- CLI end to end ------------------------------------------------------------------------

@pytest.fixture
def cli(tmp_path, monkeypatch):
    """main() with an in-memory database, fixed git state and results under tmp_path."""
    monkeypatch.setattr(dc.db, "connect", patients_db)
    monkeypatch.setattr(dc, "git_state", lambda: dict(GIT))
    monkeypatch.setattr(dc, "PROJECT_ROOT", tmp_path)

    def decisions(mock=True):
        folders = list((tmp_path / "results").glob(
            "*_p2_decision_card" + ("_mock" if mock else "")))
        return (read_jsonl(folders[0] / "decisions.jsonl"), folders[0]) if folders else ([], None)
    return decisions


def test_cli_approve_with_edited_rule_logs_and_writes_preview(cli, capsys):
    assert dc.main(["--mock", "--decide", "approve", "--reviewer", "jack",
                    "--rule", FIXED_RULE]) == 0
    out = capsys.readouterr().out
    assert "MOCK SPEC" in out and "-> status verified" in out
    (decision,), folder = cli()
    assert decision["rule"] == FIXED_RULE and decision["source"] == "mock"
    preview = (folder / decision["preview_csv"]).read_text(encoding="utf-8").splitlines()
    assert preview == ["source_value,n,silver_value", "M,57,8507", "F,43,8532"]


def test_cli_uses_the_configured_results_dir(cli, tmp_path, monkeypatch):
    monkeypatch.setattr(dc, "load_config", lambda name: {"paths": {"results_dir": "elsewhere"}})
    assert dc.main(["--mock", "--decide", "reject", "--reviewer", "jack"]) == 0
    assert cli() == ([], None)
    assert len(list((tmp_path / "elsewhere").glob("*_p2_decision_card_mock"))) == 1


def test_cli_reject_logs_without_preview(cli):
    assert dc.main(["--mock", "--decide", "reject", "--reviewer", "jack",
                    "--note", "leave unmapped"]) == 0
    (decision,), folder = cli()
    assert decision["status"] == "rejected" and decision["preview_csv"] is None
    assert not list(folder.glob("silver_preview_*.csv"))


def test_cli_refuses_a_rule_that_cannot_run(cli, capsys):
    assert dc.main(["--mock", "--decide", "approve", "--reviewer", "jack",
                    "--rule", "map F -> 8532 via gcpt lookup, else 0"]) == 2
    assert "refused" in capsys.readouterr().err
    assert cli() == ([], None)                                      # nothing logged


@pytest.mark.parametrize("argv", [
    ["--mock", "--decide", "reject", "--rule", FIXED_RULE, "--reviewer", "jack"],
    ["--mock", "--decide", "reject", "--reviewer", " "]])
def test_cli_rejects_contradictory_arguments(cli, argv):
    with pytest.raises(SystemExit) as err:
        dc.main(argv)
    assert err.value.code == 2


def test_cli_run_folder_without_outputs_is_an_error(cli, tmp_path, capsys):
    with pytest.raises(SystemExit):
        dc.main(["--run", str(tmp_path / "empty_run"), "--decide", "reject"])
    assert "has no outputs.jsonl" in capsys.readouterr().err


def test_cli_reprompts_on_invalid_interactive_input(cli, monkeypatch):
    answers = iter(["maybe", "approve", "map F -> 8532 via gcpt lookup",   # refused rule
                    "approve", FIXED_RULE, "", "jack"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert dc.main(["--mock"]) == 0
    (decision,), _ = cli()
    assert (decision["rule"], decision["reviewer"]) == (FIXED_RULE, "jack")


def test_cli_stops_cleanly_without_input(cli, monkeypatch):
    def no_input(prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", no_input)
    assert dc.main(["--mock"]) == 1
    assert cli() == ([], None)


# --- a real multi-agent row (scripted backend) ---------------------------------------------

P2 = load_config("p2")["p2"]
TABLE = {"schema": "mimic_demo_v1_0_core", "table": "patients", "n_rows": 100,
         "columns": [{"name": "gender", "dtype": "VARCHAR"}]}
PROMPTS = {role: {"text": f"{role} prompt", "file": f"{role}.txt", "sha256": "x"}
           for role in ("base", "retriever", "proposer", "verifier")}


def finish(key, items):
    return {"action": "finish", "tool": "", "tool_input_json": "", "output": {key: items}}


def scripted(by_role):
    """A backend that replays finish steps per role (named by the role prompt in `system`)."""
    queues = {role: list(steps) for role, steps in by_role.items()}

    def backend(system, user, schema, settings):
        role = system.rsplit("\n\n", 1)[-1].split()[0]
        return {"data": queues[role].pop(0), "usage": {"input_tokens": 1, "output_tokens": 1},
                "model": "m", "cost_usd": 0.0, "error": None}
    return backend


def needs_human_run(run_dir):
    """outputs.jsonl of a multi-agent run whose gender spec is rejected twice."""
    gender = {"source_column": "gender", "target_table": "person",
              "target_field": "gender_concept_id", "mapping_type": "concept_lookup",
              "target_type": "integer", "transform_rule": SWAPPED_RULE, "confidence": 0.6,
              "evidence": [{"doc": "omop/OMOP_CDMv5.3_Field_Level.csv",
                            "section": "person.gender_concept_id"}]}
    no = {"spec_id": "patients.gender", "status": "rejected", "reason": "ids swapped",
          "evidence": []}
    backend = scripted({"retriever": [finish("notes", [])],
                        "proposer": [finish("specs", [gender]), finish("specs", [gender])],
                        "verifier": [finish("verdicts", [no]), finish("verdicts", [no])]})
    caller = tools.make_caller(lambda name, args: {"error": "unused"}, P2)
    result = agents.run_multi(TABLE, PROMPTS, backend, {}, caller, P2)
    run_dir.mkdir()
    write_jsonl(run_dir / "outputs.jsonl", [p2_run.output_line(TABLE, result, 0.1)])


def test_cli_on_a_multi_agent_run_folder(cli, tmp_path, capsys):
    run_dir = tmp_path / "2026-12-01_p2_multi_dev_r1_fake"
    needs_human_run(run_dir)
    assert dc.main(["--run", str(run_dir), "--decide", "approve", "--reviewer", "jack",
                    "--rule", FIXED_RULE]) == 0
    out = capsys.readouterr().out
    assert "MOCK SPEC" not in out and "round 2: rejected. ids swapped" in out
    (decision,), folder = cli(mock=False)
    assert (decision["source"], decision["qid"]) == (run_dir.name,
                                                     "mimic_demo_v1_0_core.patients")
    assert decision["spec"]["status"] == "verified"
    assert decision["applied"]["counts"] == {"8507": 57, "8532": 43}
    assert json.loads(json.dumps(decision)) == decision
    assert (folder / decision["preview_csv"]).exists()


# ---- SQL-expression rules (real cards: the proposer's rules are usually SQL, not mappings)
def times_db():
    con = duckdb.connect()
    con.execute("CREATE SCHEMA s")
    con.execute("CREATE TABLE s.t AS SELECT * FROM (VALUES "
                "(TIMESTAMP '2100-01-01 10:00', TIMESTAMP '2100-01-02 10:00'), "
                "(TIMESTAMP '2100-01-05 10:00', TIMESTAMP '2100-01-04 10:00'), "
                "(TIMESTAMP '2100-01-06 10:00', NULL)) v(starttime, stoptime)")
    return con


def times_spec():
    return {"source_schema": "s", "source_table": "t", "source_column": "stoptime"}


@pytest.mark.parametrize("rule", [
    "COALESCE(stoptime, starttime)", "CAST(stoptime AS DATE).",
    "CASE WHEN stoptime < starttime THEN starttime ELSE stoptime END",
    "TRY_CAST(stoptime AS VARCHAR)"])
def test_sql_expression_over_the_tables_own_columns_is_accepted(rule):
    columns = {"starttime", "stoptime"}
    assert dc.sql_expression(rule, "stoptime", columns) == rule.rstrip(".")


@pytest.mark.parametrize("rule", [
    "COALESCE(stoptime, starttime). The 14 nulls fall back to starttime.",   # prose after it
    "stoptime; DROP TABLE t", "(SELECT 1)", "omop_demo_v0_9.person.gender_concept_id",
    "COALESCE(stoptime, other_table)", 'COALESCE("stoptime", starttime)', "starttime",
    "stoptime -- comment", "trim and lower-case"])
def test_other_rules_fail_the_allowlist(rule):
    assert dc.sql_expression(rule, "stoptime", {"starttime", "stoptime"}) is None


# A comment opener makes the engine skip text that the allowlist reads as a 'string', so a
# sub-query on another table hid inside it; unbalanced parentheses close the wrapping CAST.
@pytest.mark.parametrize("rule", [
    "COALESCE(CAST(stoptime AS VARCHAR) /* ' */, (SELECT x FROM s.secret)::VARCHAR --'\n )",
    "COALESCE(CAST(stoptime AS VARCHAR) --'\n, (SELECT x FROM s.secret)::VARCHAR --'\n )",
    "stoptime--starttime", "stoptime /* starttime */",
    "stoptime) AS VARCHAR) AS starttime, CAST((stoptime", "COALESCE(stoptime, starttime",
    "COALESCE(CAST(stoptime AS VARCHAR), e'x')"])
def test_comments_and_unbalanced_parentheses_fail_the_allowlist(rule):
    columns = {"starttime", "stoptime", "e"}            # `e` would make e'...' an escape string
    assert dc.sql_expression(rule, "stoptime", columns) is None


def test_comment_cannot_smuggle_a_query_on_another_table():
    con = times_db()
    con.execute("CREATE TABLE s.secret AS SELECT 42 AS x")
    rule = "COALESCE(CAST(stoptime AS VARCHAR) /* ' */, (SELECT x FROM s.secret)::VARCHAR --'\n )"
    applied = dc.apply_rule(con, times_spec(), rule)
    assert applied["executable"] is False
    assert "42" not in json.dumps(applied)


def test_spaced_minus_signs_and_comment_text_in_a_string_still_run():
    rule = "COALESCE(CAST(stoptime AS VARCHAR), '-- /* none */')"
    assert dc.sql_expression(rule, "stoptime", {"starttime", "stoptime"}) == rule
    assert dc.sql_expression("stoptime - - 1", "stoptime", {"stoptime"}) == "stoptime - - 1"
    typed = "COALESCE(stoptime, TIMESTAMP'2100-01-01')"
    assert dc.sql_expression(typed, "stoptime", {"stoptime"}) == typed


def test_expression_rule_reports_changed_null_and_preview_rows():
    rule = "CASE WHEN stoptime IS NULL OR stoptime < starttime THEN starttime ELSE stoptime END"
    applied = dc.apply_rule(times_db(), times_spec(), rule)
    assert applied["executable"] and applied["kind"] == "expression"
    assert applied["n_rows"] == 3 and applied["n_null_source"] == 1
    assert applied["n_changed"] == 2 and applied["n_null_result"] == 0   # inverted + null row
    assert len(applied["rows"]) == 2
    assert "2 change from the source value" in dc.summarize(applied)


def test_expression_that_does_not_run_is_not_executable():
    applied = dc.apply_rule(times_db(), times_spec(), "CAST(stoptime AS INTEGER)")
    assert applied["executable"] is False and "does not run" in applied["reason"]


def test_expression_rule_can_be_approved_and_logged():
    row = dc.mock_row()
    card = dc.build_card(row, "patients.gender")
    card["spec"] = dict(card["spec"], source_schema="s", source_table="t",
                        source_column="stoptime", transform_rule="COALESCE(stoptime, starttime)")
    applied = dc.apply_rule(times_db(), card["spec"], "COALESCE(stoptime, starttime)")
    decision = dc.decide(card, "approve", "jack", applied=applied,
                         git={"git_commit": "x", "git_dirty": False})
    assert decision["status"] == "verified" and decision["applied"]["kind"] == "expression"
    assert decision["applied"]["n_changed"] == 1


def two_specs_one_column_row():
    """`stoptime` and `stoptime#2`: two specs on one source column, as in the real runs."""
    def spec(sid, target, rule):
        return {"spec_id": sid, "source_schema": "s", "source_table": "t",
                "source_column": "stoptime", "target_table": "drug_exposure",
                "target_field": target, "mapping_type": "transform", "target_type": None,
                "transform_rule": rule, "evidence": [], "confidence": 0.7,
                "status": "needs_human", "agent": "multi:proposer"}

    def verdict(sid, target, reason):
        return {"round": 1, "spec_id": sid, "status": "needs_human", "reason": reason,
                "spec": {"source_column": "stoptime", "target_table": "drug_exposure",
                         "target_field": target, "mapping_type": "transform"}}
    return {"qid": "s.t", "specs": [spec("t.stoptime", "end_date", "CAST(stoptime AS DATE)"),
                                    spec("t.stoptime#2", "end_datetime", "stoptime")],
            "initial_specs": [dict(spec("t.stoptime", "end_date", "CAST(stoptime AS DATE)"),
                                   status="proposed"),
                              dict(spec("t.stoptime#2", "end_datetime", "stoptime"),
                                   status="proposed")],
            "verdicts": [verdict("t.stoptime", "end_date", "about the date"),
                         verdict("t.stoptime#2", "end_datetime", "about the datetime")]}


def test_card_for_the_second_spec_of_a_column_shows_its_own_history():
    card = dc.build_card(two_specs_one_column_row(), "t.stoptime#2")
    assert card["first_proposal"]["target_field"] == "end_datetime"
    assert [v["reason"] for v in card["verdicts"]] == ["about the datetime"]
    other = dc.build_card(two_specs_one_column_row(), "t.stoptime")
    assert [v["reason"] for v in other["verdicts"]] == ["about the date"]


def test_card_for_a_spec_revised_to_another_target_keeps_the_column_history():
    row = two_specs_one_column_row()
    row["specs"] = [dict(row["specs"][1], spec_id="t.stoptime", target_field="end_moved")]
    row["initial_specs"] = row["initial_specs"][:1]
    row["verdicts"] = row["verdicts"][:1]
    card = dc.build_card(row, "t.stoptime")
    assert card["first_proposal"]["target_field"] == "end_date"
    assert [v["reason"] for v in card["verdicts"]] == ["about the date"]


def test_impact_block_says_it_does_not_test_the_verifiers_concern():
    card = dc.build_card(dc.mock_row(), "patients.gender")
    executable = {"executable": True, "rule": "x", "rows": [], "n_rows": 0, "n_unmapped": 0,
                  "n_null_source": 0, "unmatched_keys": []}
    assert "does not test the verifier's concern" in dc.render_card(card, executable)
    refused = {"executable": False, "rule": "x", "reason": "no", "unmatched_keys": []}
    assert "does not test the verifier's concern" not in dc.render_card(card, refused)
