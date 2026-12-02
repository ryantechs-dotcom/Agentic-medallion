"""Decision cards (task 19): card contents, rule parsing and applying, the decision record.
No snapshot needed: rules are applied to a small in-memory table."""
import duckdb
import pytest

from medrag_p2 import decision_card as dc


def card():
    return dc.build_card(dc.mock_row(), "patients.gender")


def memory_db():
    con = duckdb.connect()
    con.execute("CREATE SCHEMA s")
    con.execute("CREATE TABLE s.t AS SELECT * FROM "
                "(VALUES ('F'), ('F'), ('M'), ('X'), (NULL)) v(g)")
    return con


def spec(rule="F -> 1, M -> 2, else 0"):
    return {"source_schema": "s", "source_table": "t", "source_column": "g",
            "transform_rule": rule}


def test_mock_row_has_one_needs_human_spec_that_validates():
    row = dc.mock_row()
    assert [s["spec_id"] for s in dc.needs_human_specs(row)] == ["patients.gender"]


def test_card_collects_first_proposal_verdicts_and_evidence():
    c = card()
    assert c["first_proposal"]["status"] == "proposed"
    assert [v["round"] for v in c["verdicts"]] == [1, 2]
    text = dc.render_card(c)
    for part in ("Question:", "Doc evidence:", "Data evidence:", "Options:", "round 2: rejected"):
        assert part in text


def test_card_for_a_spec_that_does_not_need_a_person_is_refused():
    with pytest.raises(ValueError):
        dc.build_card(dc.mock_row(), "patients.dod")


@pytest.mark.parametrize("rule,expected", [
    ("F -> 8532, M -> 8507, else 0", ({"F": "8532", "M": "8507"}, "0")),
    ("F -> 1, M -> 2", ({"F": "1", "M": "2"}, None)),
    ("'F' -> 'a', else -> 'b'", ({"F": "a"}, "b")),
    ("round to 2 decimals", None), ("else 0", None), ("", None)])
def test_parse_rule(rule, expected):
    assert dc.parse_rule(rule) == expected


def test_apply_rule_counts_mapped_unmapped_and_null():
    applied = dc.apply_rule(memory_db(), spec("F -> 1, M -> 2"), "F -> 1, M -> 2")
    assert applied["n_rows"] == 5 and applied["n_unmapped"] == 1       # X has no mapping
    assert applied["n_null_source"] == 1
    by_value = {r["source_value"]: r["silver_value"] for r in applied["rows"]}
    assert by_value == {"F": "1", "M": "2", "X": None, None: None}


def test_else_covers_unlisted_values():
    applied = dc.apply_rule(memory_db(), spec(), "F -> 1, M -> 2, else 0")
    assert applied["n_unmapped"] == 0
    assert {r["source_value"]: r["silver_value"] for r in applied["rows"]}["X"] == "0"


def test_free_text_rule_is_not_applied():
    applied = dc.apply_rule(memory_db(), spec(), "trim and lower-case")
    assert applied["executable"] is False


def test_unsafe_identifier_is_rejected():
    bad = dict(spec(), source_table='t"; DROP TABLE x; --')
    with pytest.raises(ValueError):
        dc.apply_rule(memory_db(), bad, "F -> 1")


def test_decision_records_edit_and_reject():
    c = card()
    edited = dc.decide(c, "approve", "jack", rule="F -> 8532, M -> 8507, else 0")
    assert edited["status"] == "verified" and edited["edited"] is True
    kept = dc.decide(c, "approve", "jack")
    assert kept["rule"] == c["spec"]["transform_rule"] and kept["edited"] is False
    rejected = dc.decide(c, "reject", "jack", note="leave unmapped")
    assert rejected["status"] == "rejected" and rejected["rule"] is None


def test_decision_needs_a_known_action_and_a_reviewer():
    with pytest.raises(ValueError):
        dc.decide(card(), "maybe", "jack")
    with pytest.raises(ValueError):
        dc.decide(card(), "approve", "  ")
