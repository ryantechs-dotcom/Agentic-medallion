"""scripts/p2_failure_table.py: spec kinds, missed pairs, stable failures, metrics check."""

import p2_failure_table as ft

from medrag_p2.scoring import gold_index


def gold_rows():
    def row(column, table, field, primary="Y", alternatives=""):
        return {"source_table": "t", "source_column": column, "target_table": table,
                "target_field": field, "is_primary": primary, "split": "test",
                "acceptable_alternatives": alternatives, "mapping_type": "direct"}
    return [row("a", "visit_detail", "visit_detail_id", alternatives="care_site.care_site_id"),
            row("b", "", ""),
            row("c", "drug_exposure", "drug_source_value")]


def spec(column, table, field, status="proposed"):
    return {"source_table": "t", "source_column": column, "target_table": table,
            "target_field": field, "status": status, "confidence": 0.9,
            "mapping_type": "direct"}


def test_spec_kinds():
    index = gold_index(gold_rows())

    def kind(s):
        return ft.spec_kind(s, index[("t", s["source_column"])])

    assert kind(spec("a", "visit_detail", "visit_detail_id")) == "hit"
    assert kind(spec("a", "care_site", "care_site_id")) == "alternative"
    assert kind(spec("a", "care_site", "care_site_name")) == "wrong_field"
    assert kind(spec("a", "person", "person_id")) == "wrong_table"
    assert kind(spec("a", None, None)) == "said_not_mapped"
    assert kind(spec("b", "person", "person_id")) == "gold_not_mapped"
    assert kind(spec("b", None, None)) == "hit"


def run_with(specs):
    index = gold_index(gold_rows())
    classified = ft.classify_run([{"table": "t", "specs": specs}], index)
    return index, classified, ft.run_measures(classified)


def test_classify_run_counts_and_missed_pairs():
    index, c, m = run_with([spec("a", "visit_detail", "visit_detail_id"),
                            spec("b", "person", "person_id", status="needs_human"),
                            spec("c", None, None)])
    assert c["n_specs"] == 3 and c["n_gold_pairs"] == 3
    assert [k for k, _ in c["missed"]] == [("t", "b"), ("t", "c")]
    assert m["precision"] == 0.3333 and m["recall"] == 0.3333
    assert m["share_wrong"] == 0.6667 and m["share_wrong_needs_human"] == 0.5
    assert c["by_table"]["t"] == {"wrong_specs": 2, "missed_pairs": 2, "gold_pairs": 3}


def test_metrics_problems_flags_a_mismatch():
    _, _, m = run_with([spec("a", "visit_detail", "visit_detail_id")])
    run = {"folder": "r1", "measures": m,
           "metrics": {"overall": {"precision": m["precision"], "recall": 0.9}}}
    assert ft.metrics_problems(run) == [f"r1: recall {m['recall']} != metrics.json 0.9"]
    run["metrics"]["overall"]["recall"] = m["recall"]
    assert ft.metrics_problems(run) == []


def test_stable_failures_need_every_repeat():
    index = gold_index(gold_rows())
    runs = []
    for repeat, specs in ((1, [spec("a", "person", "person_id")]),
                          (2, [spec("a", "person", "person_id"), spec("c", None, None)])):
        c = ft.classify_run([{"table": "t", "specs": specs}], index)
        runs.append({"arch": "single", "repeat": repeat, "folder": f"r{repeat}",
                     "classified": c})
    rows = ft.failure_rows(runs, index)
    stable = ft.stable_failures(rows, {"single": [1, 2], "multi": []})
    kinds = {(s["kind"], s["column"]) for s in stable}
    assert ("wrong_table", "a") in kinds and ("missed_pair", "a") in kinds
    assert ("said_not_mapped", "c") not in kinds      # only in repeat 2
