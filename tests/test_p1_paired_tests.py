"""Paired comparison of P1 conditions: sign test, bootstrap interval, per-question scores."""
import json

import pytest

import p1_paired_tests as pt


def test_sign_test_known_values():
    assert pt.sign_test(0, 0) == 1.0
    assert pt.sign_test(5, 5) == 1.0
    assert pt.sign_test(8, 1) == pytest.approx(0.0390625)   # 2 * (1 + 9) / 512
    assert pt.sign_test(1, 8) == pt.sign_test(8, 1)


def test_paired_stats_separates_a_clear_gap():
    a = [1.0] * 30 + [0.0] * 10
    b = [0.0] * 10 + [1.0] * 30
    stats = pt.paired_stats([1.0] * 40, [0.0] * 40)
    assert stats["mean_diff"] == 1.0 and stats["ci95_low"] == 1.0 and stats["tied"] == 0
    stats = pt.paired_stats(a, b)
    assert stats["mean_diff"] == 0.0 and stats["ci95_low"] < 0 < stats["ci95_high"]
    assert stats["sign_test_p"] == 1.0


def test_paired_stats_counts_ties_and_is_reproducible():
    a, b = [1.0, 1.0, 0.0, 0.5], [1.0, 0.0, 1.0, 0.5]
    first, second = pt.paired_stats(a, b), pt.paired_stats(a, b)
    assert first == second
    assert (first["a_better"], first["b_better"], first["tied"]) == (1, 1, 2)


def test_bonferroni_interval_widens_without_moving_the_95_interval():
    a = [1.0, 0.0, 1.0, 1.0, 0.5, 0.0, 1.0, 0.5, 1.0, 0.0] * 4
    b = [0.0, 0.0, 1.0, 0.5, 0.5, 1.0, 0.0, 0.5, 1.0, 0.0] * 4
    single, six = pt.paired_stats(a, b), pt.paired_stats(a, b, n_comparisons=6)
    assert pt.bonferroni_level(6) == pytest.approx(1 - 0.05 / 6)
    assert six["bonferroni_level"] == pytest.approx(0.991667, abs=1e-6)
    assert (six["ci95_low"], six["ci95_high"]) == (single["ci95_low"], single["ci95_high"])
    assert (single["ci_bonferroni_low"], single["ci_bonferroni_high"]) == (
        single["ci95_low"], single["ci95_high"])
    assert six["ci_bonferroni_low"] < six["ci95_low"]
    assert six["ci_bonferroni_high"] > six["ci95_high"]


def write_judgments(folder, verdicts):
    folder.mkdir()
    (folder / "judgments.jsonl").write_text(
        "\n".join(json.dumps({"qid": q, "verdict": v}) for q, v in verdicts.items()) + "\n")
    return folder


def test_question_scores_average_the_repeats(tmp_path):
    r1 = write_judgments(tmp_path / "r1", {"A": "correct", "B": "abstained"})
    r2 = write_judgments(tmp_path / "r2", {"A": "correct", "B": "correct"})
    assert pt.question_scores([r1, r2], ["A", "B"]) == {"A": 1.0, "B": 0.5}


def test_question_scores_refuse_a_missing_judgment(tmp_path):
    run = write_judgments(tmp_path / "r1", {"A": "correct"})
    with pytest.raises(pt.RunSetError):
        pt.question_scores([run], ["A", "B"])
