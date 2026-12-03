"""scripts/p1_failure_table.py on synthetic items (no model, no data, no network)."""

import pytest

import p1_failure_table as ft
from medrag.evaluation.metrics import answer_metrics


def item(qid, qtype="lookup", verdict="correct", abstained=False, subtype=""):
    judged_by = "rule" if abstained else "model"
    return {"row": {"qid": qid, "qtype": qtype, "subtype": subtype, "needs_data": "no",
                    "guessable": "no"},
            "output": {"qid": qid, "abstained": abstained, "answer": f"answer to {qid}",
                       "error": None, "usage": {"input_tokens": 1, "output_tokens": 1},
                       "latency_s": 1.0},
            "judgment": {"verdict": verdict, "judged_by": judged_by,
                         "rationale": "abstained" if abstained else f"why {qid}"}}


def run(condition, repeat, items):
    return {"config": {"condition": {"name": condition}}, "repeat": repeat,
            "folder": f"x_{condition}_r{repeat}", "items": items,
            "measures": ft.run_measures(items)}


ITEMS = [item("a"), item("b", verdict="incorrect"), item("c", verdict="partially_correct"),
         item("d", verdict="abstained", abstained=True),
         item("e", qtype="conflict", verdict="partially_correct"),
         item("u1", qtype="unanswerable", abstained=True),
         item("u2", qtype="unanswerable", verdict="incorrect"),
         item("u3", qtype="unanswerable", verdict="partially_correct"),
         item("u4", qtype="unanswerable")]


def test_failure_kind():
    kinds = {i["row"]["qid"]: ft.failure_kind(i) for i in ITEMS}
    assert kinds == {"a": None, "b": "incorrect", "c": "partially_correct",
                     "d": "wrong_abstention", "e": "partially_correct", "u1": None,
                     "u2": "hallucination", "u3": "hallucination", "u4": None}
    unjudged = item("z")
    unjudged["judgment"] = None
    assert ft.failure_kind(unjudged) is None


def test_failure_shares_and_denominators():
    shares = ft.failure_shares(ITEMS)
    assert shares["incorrect"] == {"value": 0.2, "n": 5}
    assert shares["partially_correct"] == {"value": 0.4, "n": 5}
    assert shares["wrong_abstention"] == {"value": 0.2, "n": 5}
    assert shares["hallucination"] == {"value": 0.5, "n": 4}
    no_unanswerable = ft.failure_shares(ITEMS[:5])
    assert no_unanswerable["hallucination"] == {"value": None, "n": 0}


def test_shares_match_answer_metrics_definitions():
    metrics = answer_metrics(ITEMS)
    shares = ft.failure_shares(ITEMS)
    assert shares["hallucination"]["value"] == metrics["hallucination_rate"]
    answerable = answer_metrics([i for i in ITEMS if i["row"]["qtype"] != "unanswerable"])
    assert shares["wrong_abstention"]["value"] == answerable["wrong_abstain_rate"]
    assert sum(shares[k]["value"] for k in ft.ANSWERABLE_KINDS) + answerable["accuracy"] \
        == pytest.approx(1.0)


def test_run_measures_by_type():
    m = ft.run_measures(ITEMS)
    assert m["conflict:partially_correct"] == {"value": 1.0, "n": 1}
    assert m["lookup:incorrect"] == {"value": 0.25, "n": 4}
    assert m["unanswerable:hallucination"] == {"value": 0.5, "n": 4}
    assert "lookup:hallucination" not in m          # no unanswerable lookups
    assert "unanswerable:incorrect" not in m


def test_metrics_problems():
    r = run("c3_rag", 1, ITEMS)
    answerable = answer_metrics([i for i in ITEMS if i["row"]["qtype"] != "unanswerable"])
    r["metrics"] = {"answerable": answerable, "overall": answer_metrics(ITEMS)}
    assert ft.metrics_problems(r) == []
    r["metrics"]["overall"] = {**r["metrics"]["overall"], "hallucination_rate": 0.25}
    assert len(ft.metrics_problems(r)) == 1
    r["metrics"]["overall"]["hallucination_rate"] = None
    assert "hallucination" in ft.metrics_problems(r)[0]


def test_aggregate_mean_over_repeats():
    runs = [run("c1_closed_book", 1, [item("a"), item("b", verdict="incorrect")]),
            run("c1_closed_book", 2, [item("a"), item("b")]),
            run("c1_closed_book", 3, [item("a", verdict="incorrect"),
                                      item("b", verdict="incorrect")]),
            run("c2_long_context", 1, [item("a")])]
    stats = ft.aggregate(runs)
    incorrect = stats["c1_closed_book"]["metrics"]["incorrect"]
    assert incorrect["mean"] == pytest.approx(0.5)
    assert (incorrect["min"], incorrect["max"]) == (0.0, 1.0)
    assert incorrect["values"] == [0.5, 0.0, 1.0]
    assert stats["c1_closed_book"]["repeats"] == [1, 2, 3]
    assert stats["c2_long_context"]["metrics"]["hallucination"]["mean"] is None
    assert list(stats) == ["c1_closed_book", "c2_long_context"]


def test_stable_failures():
    runs = [run("c3_rag", 1, [item("a", verdict="incorrect"), item("b", verdict="incorrect"),
                              item("d", verdict="abstained", abstained=True)]),
            run("c3_rag", 2, [item("a", verdict="partially_correct"), item("b"),
                              item("d", verdict="abstained", abstained=True)]),
            run("c3_rag", 3, [item("a", verdict="incorrect"), item("b", verdict="incorrect"),
                              item("d", verdict="abstained", abstained=True)])]
    rows = ft.failure_rows(runs)
    assert len(rows) == 8
    stable = ft.stable_failures(rows, {"c3_rag": [1, 2, 3]})
    assert [s["qid"] for s in stable] == ["a", "d"]        # b passes in repeat 2
    a, d = stable
    assert a["kind"] == "incorrect / partially_correct"
    assert a["kinds_by_repeat"] == ["incorrect", "partially_correct", "incorrect"]
    assert (a["evidence_from"], a["evidence"]) == ("judge", "why a")
    assert (d["kind"], d["evidence_from"], d["evidence"]) == ("wrong_abstention", "answer",
                                                              "answer to d")
    assert ft.stable_failures(rows, {"c3_rag": [1, 2, 3, 4]}) == []


def test_truncate_words():
    assert ft.truncate_words("one two three", 3) == "one two three"
    assert ft.truncate_words("one two  three four", 2) == "one two ..."


def test_render_table_sections():
    runs = [run("c1_closed_book", r, ITEMS) for r in (1, 2, 3)]
    for r in runs:
        r["config"]["git_commit"] = "abc1234"
    stable = ft.stable_failures(ft.failure_rows(runs), {"c1_closed_book": [1, 2, 3]})
    summary = {"generated_at": "now", "runs_git_commit": "abc1234",
               "runs": [{"folder": r["folder"], "git_commit": "abc1234"} for r in runs],
               "measure_keys": sorted(runs[0]["measures"]), "metrics_check": "pass",
               "n_failed_any_repeat": {"c1_closed_book": 7},
               "qtypes": ["conflict", "lookup", "unanswerable"],
               "conditions": ft.aggregate(runs)}
    text = ft.render_table(summary, stable, 5)
    assert "## (a) Failure shares per condition" in text
    assert "| incorrect | 0.200 (0.200–0.200), n=5 |" in text
    assert "| unanswerable: hallucination" in text
    assert "| c1_closed_book | 1 | 2 | 1 | 2 | 6 | 7 |" in text
    assert "| d | c1_closed_book | wrong_abstention | lookup | *answer:* answer to d |" in text
