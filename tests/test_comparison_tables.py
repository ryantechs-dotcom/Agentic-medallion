"""Tests for scripts/comparison_tables.py on tiny synthetic summaries (no data needed)."""

import json

import pytest

import comparison_tables as ct


def p1_stats(mean, low, high, n):
    return {"mean": mean, "min": low, "max": high, "n_repeats": 3,
            "values": [low, mean, high], "n_values": [n, n, n]}


def p2_stats(mean, low, high):
    return {"mean": mean, "min": low, "max": high, "n": 3, "values": [low, mean, high]}


def p1_summary():
    conditions = {}
    for i, condition in enumerate(ct.P1_LABELS):
        conditions[condition] = {"metrics": {
            "answerable_accuracy": p1_stats(0.6 + i / 10, 0.59 + i / 10, 0.61 + i / 10, 47),
            "mean_input_tokens": p1_stats(2000.0 * (i + 1), 1990.0 * (i + 1),
                                          2010.0 * (i + 1), 55),
            "mean_latency_s": p1_stats(7.0, 6.9, 7.1, 55)}}
    return {"conditions": conditions}


def p2_summary():
    archs = {}
    for i, arch in enumerate(("single", "multi")):
        archs[arch] = {"n_repeats": 3, "metrics": {
            "overall": {"f1": p2_stats(0.7 - i / 20, 0.69 - i / 20, 0.73 - i / 20),
                        "f1_lenient": p2_stats(0.8, 0.79, 0.81)},
            "cost": {"model_calls": p2_stats(35.333333, 33, 37),
                     "latency_s": p2_stats(560.5, 521.25, 612.75),
                     "cost_usd_estimate": p2_stats(2.75 * (i + 1), 2.5 * (i + 1),
                                                   3.0 * (i + 1))}}}
    return {"architectures": archs}


def test_rows_use_the_shared_cell_formats():
    p1 = ct.p1_rows(p1_summary())
    assert [r["label"] for r in p1] == list(ct.P1_LABELS.values())
    assert p1[0]["cells"] == ["0.600 (0.590–0.610)", "2,000 (1,990–2,010), n=55",
                              "7.0 (6.9–7.1), n=55"]
    p2 = ct.p2_rows(p2_summary())
    assert [r["label"] for r in p2] == ["Single agent", "Multi-agent"]
    assert p2[0]["cells"] == ["0.700 (0.690–0.730)", "0.800 (0.790–0.810)", "35.3 (33–37)",
                              "560.500 (521.250–612.750)", "2.750 (2.500–3.000)"]


def test_missing_condition_or_metric_is_refused():
    summary = p1_summary()
    del summary["conditions"]["c3_rag"]
    with pytest.raises(ValueError, match="c3_rag"):
        ct.p1_rows(summary)
    summary = p2_summary()
    del summary["architectures"]["multi"]["metrics"]["cost"]["cost_usd_estimate"]
    with pytest.raises(ValueError, match="cost_usd_estimate"):
        ct.p2_rows(summary)


def test_main_writes_table_and_summary(tmp_path):
    (tmp_path / "p1.json").write_text(json.dumps(p1_summary()), encoding="utf-8")
    (tmp_path / "p2.json").write_text(json.dumps(p2_summary()), encoding="utf-8")
    out = tmp_path / "out"
    assert ct.main(["--p1-summary", str(tmp_path / "p1.json"), "--p2-summary",
                    str(tmp_path / "p2.json"), "--out", str(out), "--no-figure"]) == 0
    table = (out / "table.md").read_text(encoding="utf-8")
    assert "| C4 RAG + SQL checks | 0.900 (0.890–0.910) |" in table
    assert "| Multi-agent | 0.650 (0.640–0.680) |" in table
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert len(summary["sources"]) == 2 and all(len(s["sha256"]) == 64
                                                for s in summary["sources"])
    assert not (out / "comparison.png").exists()


def test_draw_writes_a_png(tmp_path):
    pytest.importorskip("matplotlib")
    out = tmp_path / "comparison.png"
    ct.draw(ct.p1_rows(p1_summary()), ct.p2_rows(p2_summary()), out)
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
