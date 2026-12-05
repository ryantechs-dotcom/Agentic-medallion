"""scripts/p2_verdict.py: the D29 win rule on synthetic summaries."""

import json

import pytest

import p2_verdict as pv


def summary(single, multi, **extra):
    archs = {"single": single, "multi": multi}
    return {"split": "test", "git_commit": "abc1234", **extra,
            "architectures": {a: {"metrics": {"overall": {"f1": {"values": v}}}}
                              for a, v in archs.items() if v is not None}}


def test_higher_mean_wins_when_ranges_are_apart():
    out = pv.verdict(summary([0.4, 0.5, 0.45], [0.6, 0.7, 0.65]))
    assert out["verdict"] == "multi" and out["ranges_overlap_or_touch"] is False
    assert pv.verdict(summary([0.7, 0.8, 0.75], [0.3, 0.4, 0.35]))["verdict"] == "single"


def test_touching_or_overlapping_ranges_are_no_clear_difference():
    assert pv.verdict(summary([0.4, 0.5, 0.6], [0.6, 0.7, 0.65]))["verdict"] == pv.NO_CLEAR
    assert pv.verdict(summary([0.4, 0.62, 0.5], [0.6, 0.7]))["verdict"] == pv.NO_CLEAR


def test_none_counts_as_zero():
    out = pv.verdict(summary([0.7, 0.8, None], [0.3, 0.4, 0.35]))
    assert out["stats"]["single"]["values_none_as_0"] == [0.7, 0.8, 0.0]
    assert out["stats"]["single"]["n_none"] == 1 and out["stats"]["single"]["min"] == 0.0
    assert out["verdict"] == pv.NO_CLEAR


def test_unequal_repeat_counts_are_applied_as_is():
    out = pv.verdict(summary([0.7, 0.8], [0.3, 0.4, 0.35]))
    assert out["verdict"] == "single"
    assert (out["stats"]["single"]["n"], out["stats"]["multi"]["n"]) == (2, 3)


def test_missing_architecture_is_an_error():
    with pytest.raises(ValueError, match="multi"):
        pv.verdict(summary([0.7], None))


def test_main_writes_verdict_with_summary_hash(tmp_path, capsys):
    (tmp_path / "summary.json").write_text(json.dumps(summary([0.7, 0.8], [0.3, 0.4])),
                                           encoding="utf-8")
    assert pv.main([str(tmp_path)]) == 0
    out = json.loads((tmp_path / "verdict.json").read_text(encoding="utf-8"))
    assert out["verdict"] == "single" and len(out["summary_sha256"]) == 64
    assert out["rule"] == "D29" and out["git_commit"] == "abc1234"
    assert pv.main([str(tmp_path / "missing")]) == 2
    assert "error" in capsys.readouterr().err
