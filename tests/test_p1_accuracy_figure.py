"""P1 accuracy figure: plotted values come straight from the test summary."""
import json

import pytest

import p1_accuracy_figure as fig
from medrag.config import PROJECT_ROOT

SUMMARY = PROJECT_ROOT / "results" / "2026-11-27_p1_test_summary" / "summary.json"


def metric(mean, low, high, n):
    return {"mean": mean, "min": low, "max": high, "n_repeats": 3, "n_values": [n] * 3,
            "values": [low, mean, high]}


def fake_summary():
    conditions = {}
    for i, name in enumerate(fig.CONDITIONS):
        base = 0.5 + 0.1 * i
        metrics = {"answerable_accuracy": metric(base, base - 0.02, base + 0.01, 47)}
        for qtype, n in zip(fig.QTYPES, (9, 11, 27)):
            metrics[f"accuracy_qtype_{qtype}"] = metric(base, base, base, n)
        conditions[name] = {"metrics": metrics}
    return {"conditions": conditions}


def test_plotted_values_read_means_ranges_and_counts():
    values = fig.plotted_values(fake_summary())
    assert values["conditions"] == list(fig.CONDITIONS)
    assert values["overall"]["c1_closed_book"] == pytest.approx((0.5, 0.48, 0.51))
    assert values["overall_n"] == 47
    assert values["type_n"] == {"conflict": 9, "multihop": 11, "lookup": 27}
    assert values["by_type"]["lookup"]["c4_rag_verify"] == pytest.approx(0.8)


def test_plotted_values_refuse_a_missing_condition_or_mixed_counts():
    summary = fake_summary()
    del summary["conditions"]["c2_long_context"]
    with pytest.raises(ValueError):
        fig.plotted_values(summary)
    summary = fake_summary()
    summary["conditions"]["c3_rag"]["metrics"]["accuracy_qtype_conflict"]["n_values"][1] = 8
    with pytest.raises(ValueError):
        fig.plotted_values(summary)


def test_report_values_match_the_test_summary():
    if not SUMMARY.exists():
        pytest.skip("P1 test summary not present (results/ is gitignored)")
    values = fig.plotted_values(json.loads(SUMMARY.read_text(encoding="utf-8")))
    means = [round(values["overall"][c][0], 3) for c in fig.CONDITIONS]
    assert means == [0.645, 0.766, 0.702, 0.851]   # Table and Figure 8 of the report
    assert values["type_n"] == {"conflict": 9, "multihop": 11, "lookup": 27}


def test_draw_writes_a_png(tmp_path):
    pytest.importorskip("matplotlib")
    out = tmp_path / "figure.png"
    fig.draw(fig.plotted_values(fake_summary()), out)
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
