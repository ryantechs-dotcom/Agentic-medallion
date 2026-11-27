"""scripts/p1_faithfulness.py on synthetic items (no model, no data, no network)."""

import pytest

import p1_faithfulness as faith


def item(qid, qtype="lookup", verdict="correct", citations=("c1",), hit=True, n_passages=5,
         subtype="", abstained=False, invalid=()):
    return {"row": {"qid": qid, "qtype": qtype, "subtype": subtype, "question": f"q {qid}",
                    "gold_answer": f"gold {qid}"},
            "output": {"qid": qid, "citations": list(citations), "citation_hit": hit,
                       "n_passages": n_passages, "abstained": abstained,
                       "invalid_citations": list(invalid), "answer": f"answer {qid}",
                       "tool_calls": [{"tool": "run_sql", "input": {"sql": "SELECT 1"}}]},
            "judgment": {"verdict": verdict}}


def test_citation_status():
    assert faith.citation_status(item("a")["output"]) == "gold"
    assert faith.citation_status(item("a", hit=False)["output"]) == "other"
    assert faith.citation_status(item("a", citations=(), hit=False)["output"]) == "none"
    assert faith.citation_status(item("a", citations=(), hit=None, n_passages=0)["output"]) \
        is None
    assert faith.citation_status(item("a", hit=None)["output"]) is None


def test_run_measures_shares_and_ns():
    items = [item("a"), item("b", hit=False), item("c", verdict="incorrect", citations=(),
                                                   hit=False),
             item("d", verdict="abstained", citations=(), hit=False, abstained=True),
             item("u1", qtype="unanswerable", subtype="false_premise", abstained=True,
                  citations=(), hit=None),
             item("u2", qtype="unanswerable", subtype="out_of_scope", verdict="incorrect",
                  hit=None)]
    m = faith.run_measures(items, sql_condition=False)
    assert m["answerable_correct"] == {"value": 0.5, "n": 4}
    assert m["answerable_abstained"] == {"value": 0.25, "n": 4}
    assert m["answerable_incorrect"] == {"value": 0.25, "n": 4}
    assert m["cites_gold"]["n"] == 3                     # abstained answer left out
    assert m["cites_gold"]["value"] == pytest.approx(1 / 3)
    assert m["cites_none"]["value"] == pytest.approx(1 / 3)
    assert m["cites_sql"] == {"value": None, "n": 0}
    assert m["false_premise_correct"] == {"value": 1.0, "n": 1}
    assert m["false_premise_abstained"] == {"value": 1.0, "n": 1}
    assert m["out_of_scope_correct"] == {"value": 0.0, "n": 1}


def test_sql_only_citations_count_as_other():
    m = faith.run_measures([item("s", citations=("sql:1",), hit=False), item("t")],
                           sql_condition=True)
    assert m["cites_sql_only"] == {"value": 0.5, "n": 2}
    assert m["cites_other"]["value"] == 0.5


def test_closed_book_has_no_citation_rows():
    items = [item("a", citations=(), hit=None, n_passages=0)]
    m = faith.run_measures(items, sql_condition=False)
    assert m["cites_gold"] == {"value": None, "n": 0}
    assert m["answerable_correct"]["value"] == 1.0


def test_hand_check_is_blind_and_rebuilds_sql_passages(monkeypatch):
    import medrag.retrieval
    monkeypatch.setattr(medrag.retrieval, "load_chunks",
                        lambda config: [{"chunk_id": "c1", "text": "chunk one text"}])
    monkeypatch.setattr(faith, "sql_passage", lambda query, verify: f"rebuilt {query}")
    runs = [{"folder": "r_c4", "repeat": 1,
             "config": {"condition": {"name": "c4_rag_verify"}, "verify": {}},
             "items": [item("a"), item("b", citations=("c1", "sql:1"), hit=False),
                       item("c", verdict="abstained"), item("d", citations=(), hit=False),
                       item("u", qtype="unanswerable", hit=None)]},
            {"folder": "r_c4_2", "repeat": 2,
             "config": {"condition": {"name": "c4_rag_verify"}}, "items": [item("x")]},
            {"folder": "r_c1", "repeat": 1,
             "config": {"condition": {"name": "c1_closed_book"}}, "items": [item("y")]}]
    items, key = faith.hand_check_rows(runs)
    assert sorted(k["qid"] for k in key) == ["a", "b"]
    assert set(items[0]) == {"item_id", "question", "gold_answer", "answer", "cited_passages",
                             "supports", "note"}
    text = next(i["cited_passages"] for i, k in zip(items, key) if k["qid"] == "b")
    assert text == "[c1]\nchunk one text\n\n[sql:1]\nrebuilt SELECT 1"
    assert [i["item_id"] for i in items] == [k["item_id"] for k in key]
