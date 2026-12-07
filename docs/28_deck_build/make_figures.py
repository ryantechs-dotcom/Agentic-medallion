"""Draw the five figures the final deck still lacks (slides 13, 14, 24, 25, 26).

Every plotted value is read from a results folder, the decision log or a read-only query on
the snapshot, and printed, so it can be checked against the slide. Deck style: Calibri, slate
ink text, amber for the highlighted series, transparent background.

    MEDRAG_DATA_DIR=<snapshot dir> python docs/28_deck_build/make_figures.py <decisions.jsonl>
"""
import json
import sys
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from medrag.db import connect  # noqa: E402
from medrag_p2.decision_card import apply_rule, build_card, needs_human_specs  # noqa: E402
from medrag_p2.decision_card import render_card  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "results"
OUT = Path(__file__).with_name("figures")
P2_SUMMARY = RESULTS / "2026-12-05_p2_test_summary" / "summary.json"
PAIRED = RESULTS / "2026-12-05_p1_paired_tests_bonferroni" / "summary.json"
CARD_RUN = RESULTS / "2026-12-05_p2_multi_test_r1"
CARD_SPEC = "prescriptions.stoptime#2"

INK = "#1B2A3A"
MUTED = "#5F6B7A"
GRID = "#D9DEE5"
AMBER = "#E8A33D"
SLATE = "#5F6B7A"
GREY = "#B9C2CC"
DPI = 220
COND = {"c1_closed_book": "C1 Memory", "c2_long_context": "C2 Whole doc",
        "c3_rag": "C3 RAG", "c4_rag_verify": "C4 + data check"}

plt.rcParams.update({
    "font.family": "Calibri", "font.size": 12, "text.color": INK, "axes.labelcolor": MUTED,
    "xtick.color": MUTED, "ytick.color": INK, "axes.edgecolor": GRID,
    "savefig.transparent": True,
})


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_axes(ax) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, name: str) -> None:
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / name, dpi=DPI)
    plt.close(fig)
    print(f"wrote {OUT / name}")


def dumbbell(ax, rows: list[tuple[str, dict, dict]], xlim=(0, 1)) -> None:
    """Rows of (label, single stat, team stat): dot = mean, line = min-max over repeats."""
    for i, (name, single, team) in enumerate(rows):
        y = len(rows) - 1 - i
        for stat, color, dy in ((single, AMBER, 0.16), (team, SLATE, -0.16)):
            ax.plot([stat["min"], stat["max"]], [y + dy] * 2, color=color, lw=2,
                    solid_capstyle="round")
            ax.scatter(stat["mean"], y + dy, s=70, color=color, zorder=3,
                       edgecolor="white", linewidth=1.5)
            ax.text(stat["max"] + 0.012, y + dy, f"{stat['mean']:.3f}", va="center",
                    fontsize=11.5, color=INK)
    ax.set_yticks(range(len(rows)), [r[0] for r in reversed(rows)], fontsize=12.5)
    ax.set_xlim(*xlim)
    ax.set_ylim(-0.6, len(rows) - 0.4)
    clean_axes(ax)


def legend(ax, loc="lower right") -> None:
    handles = [plt.Line2D([], [], marker="o", color=c, lw=2, markersize=7, label=t)
               for c, t in ((AMBER, "Single agent"), (SLATE, "Team of three"))]
    ax.legend(handles=handles, loc=loc, frameon=False, fontsize=11.5, ncol=2,
              bbox_to_anchor=(1.0, 1.02))


def fig_p2_single_vs_team() -> None:
    archs = read_json(P2_SUMMARY)["architectures"]
    pick = [("Strict F1", "overall", "f1"), ("Lenient F1", "overall", "f1_lenient"),
            ("Top-1 accuracy", "overall", "top1_accuracy"),
            ("Mapping type", "overall", "mapping_type_accuracy"),
            ("Valid evidence", "evidence", "evidence_valid_share")]
    rows = []
    for name, block, key in pick:
        s, t = (archs[a]["metrics"][block][key] for a in ("single", "multi"))
        rows.append((name, s, t))
        print(f"  p2 {name}: single {s['mean']:.3f} ({s['min']}-{s['max']}), "
              f"team {t['mean']:.3f} ({t['min']}-{t['max']})")
    fig, ax = plt.subplots(figsize=(7.5, 3.56))
    dumbbell(ax, rows)
    ax.set_xlabel("Score (dot = mean of 3 test repeats, line = range)", fontsize=11)
    legend(ax, loc="lower right")
    fig.tight_layout(pad=0.4)
    save(fig, "p2_single_vs_team.png")


def fig_p2_by_table() -> None:
    archs = read_json(P2_SUMMARY)["architectures"]
    rows = []
    for table in archs["single"]["by_table"]:
        s, t = (archs[a]["by_table"][table]["f1"] for a in ("single", "multi"))
        rows.append((table, s, t))
        print(f"  p2 {table} f1: single {s['mean']:.3f} ({s['min']}-{s['max']}), "
              f"team {t['mean']:.3f} ({t['min']}-{t['max']})")
    fig, ax = plt.subplots(figsize=(12.14, 4.11))
    dumbbell(ax, rows)
    ax.set_xlabel("Strict F1 by test table (dot = mean of 3 repeats, line = range)",
                  fontsize=11)
    legend(ax)
    fig.tight_layout(pad=0.4)
    save(fig, "p2_f1_by_table.png")


def fig_paired() -> None:
    pairs = read_json(PAIRED)["pairs"]
    fig, ax = plt.subplots(figsize=(12.14, 4.72))
    n = len(pairs)
    for i, p in enumerate(pairs):
        st = p["stats"]
        y = n - 1 - i
        clear = st["ci95_low"] > 0 or st["ci95_high"] < 0
        color = AMBER if clear else GREY
        ax.plot([st["ci_bonferroni_low"], st["ci_bonferroni_high"]], [y, y], color=color,
                lw=1.2, solid_capstyle="butt")
        ax.plot([st["ci95_low"], st["ci95_high"]], [y, y], color=color, lw=6,
                solid_capstyle="butt")
        ax.scatter(st["mean_diff"], y, s=60, color=INK, zorder=3, edgecolor="white",
                   linewidth=1.2)
        ax.text(0.47, y, f"{st['mean_diff']:+.3f}   [{st['ci95_low']:+.3f}, "
                f"{st['ci95_high']:+.3f}]", va="center", fontsize=12, color=INK)
        print(f"  paired {p['a']} vs {p['b']}: {st['mean_diff']:+.3f} "
              f"[{st['ci95_low']:+.3f}, {st['ci95_high']:+.3f}] "
              f"bonf [{st['ci_bonferroni_low']:+.3f}, {st['ci_bonferroni_high']:+.3f}]")
    ax.axvline(0, color=MUTED, lw=1)
    labels = [f"{COND[p['a']]}  vs  {COND[p['b']]}" for p in reversed(pairs)]
    ax.set_yticks(range(n), labels, fontsize=12.5)
    ax.set_xlim(-0.25, 0.45)
    ax.set_ylim(-0.6, n - 0.4)
    ax.text(0.47, n - 0.45, "Difference   [95% interval]", fontsize=11, color=MUTED,
            va="bottom")
    ax.set_xlabel("Difference in answerable accuracy, A minus B (thick = 95% interval, "
                  "thin = Bonferroni 99.17%)", fontsize=11)
    clean_axes(ax)
    fig.subplots_adjust(left=0.25, right=0.74, top=0.93, bottom=0.14)
    save(fig, "p1_paired_differences.png")


def fig_stoptime(con) -> None:
    total, null, inverted = con.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE stoptime IS NULL), "
        "COUNT(*) FILTER (WHERE stoptime < starttime) "
        "FROM mimic_demo_v1_0_hosp.prescriptions").fetchone()
    hours = [r[0] for r in con.execute(
        "SELECT date_diff('minute', stoptime, starttime) / 60.0 "
        "FROM mimic_demo_v1_0_hosp.prescriptions WHERE stoptime < starttime").fetchall()]
    hours.sort()
    median = hours[len(hours) // 2]
    print(f"  stoptime: {total} rows, {null} null, {inverted} inverted; gap median "
          f"{median:.1f} h, max {hours[-1]:.1f} h")
    assert (total, null, inverted) == (18154, 14, 755), "numbers differ from the slide"
    fig, ax = plt.subplots(figsize=(4.33, 1.88))
    bins = [0, 1, 2, 6, 12, 24, 48, 200]
    counts = [sum(lo < h <= hi for h in hours) for lo, hi in zip(bins, bins[1:])]
    names = ["≤1 h", "1–2 h", "2–6 h", "6–12 h", "12–24 h",
             "1–2 d", ">2 d"]
    ax.bar(range(len(counts)), counts, color=AMBER, width=0.8)
    for i, c in enumerate(counts):
        ax.text(i, c + max(counts) * 0.03, f"{c}", ha="center", fontsize=9.5, color=INK)
    ax.set_xticks(range(len(counts)), names, fontsize=9)
    ax.set_yticks([])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.set_title(f"{inverted} of {total:,} rows end before they start, by how long",
                 fontsize=10.5, color=INK, loc="left")
    ax.set_ylim(0, max(counts) * 1.22)
    fig.tight_layout(pad=0.3)
    save(fig, "stoptime_conflict_evidence.png")


def fig_card(con, decisions: Path) -> None:
    rows = [json.loads(line) for line in
            (CARD_RUN / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if line]
    row = next(r for r in rows if any(s["spec_id"] == CARD_SPEC for s in needs_human_specs(r)))
    card = build_card(row, CARD_SPEC)
    text = render_card(card, apply_rule(con, card["spec"], card["spec"]["transform_rule"]))
    log = next(json.loads(line) for line in decisions.read_text(encoding="utf-8").splitlines()
               if line and json.loads(line)["spec_id"] == CARD_SPEC)
    text += (f"\n\nDecision logged: {log['action']} (edited rule) by {log['reviewer']}, "
             f"{log['applied']['n_changed']} of {log['applied']['n_rows']:,} rows changed.\n"
             f"  {log['note']}")
    lines = []
    for line in text.splitlines():
        indent = " " * (len(line) - len(line.lstrip()))
        lines += textwrap.wrap(line, width=140, subsequent_indent=indent + "  ",
                               break_long_words=False) or [""]
    print(f"  card: {len(lines)} lines")
    fig = plt.figure(figsize=(12.14, 4.72))
    fig.patches.append(plt.Rectangle((0, 0), 1, 1, transform=fig.transFigure, color=INK,
                                     zorder=0))
    size = min(10.5, 4.72 * 72 / (len(lines) + 2) / 1.18)
    fig.text(0.02, 0.97, "\n".join(lines), family="Consolas", fontsize=size,
             color="#F1F3F6", va="top", linespacing=1.18)
    save(fig, "decision_card_real.png")


def main() -> None:
    decisions = Path(sys.argv[1])
    fig_p2_single_vs_team()
    fig_p2_by_table()
    fig_paired()
    with connect() as con:
        fig_stoptime(con)
        fig_card(con, decisions)


if __name__ == "__main__":
    main()
