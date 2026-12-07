# Slide deck build (tracker #28)

These scripts build the final presentation decks. Every number on the slides they draw is read
from `results/`, `configs/`, `eval/`, the corpus manifest, the read-only snapshot or the P2
decision log. A few speaker notes quote extra numbers, and each one names its source file. The
slides that come from the Google Slides draft (step 5) are edited there. The built decks are written to `out/`, which is gitignored. Their shared copies
live on the team Drive in `07_report/`.

| Deck | File | Built by |
|---|---|---|
| 15-minute talk (16 main slides and 12 backups) | `out/28_deck_final.pptx` | `finish_deck.py` |
| 8-minute talk (7 light slides, then the 15-minute deck as a clickable appendix) | `out/28_deck_8min.pptx` | `make_8min.py` |

## Prerequisites
- **Node** with `pptxgenjs`, found through `NODE_PATH`.
- **`PPTX_SKILL_DIR`** for `build_deck.js` and `make.sh`: the folder of the Anthropic pptx
  skill, which holds `scripts/apply_theme.js` and `scripts/office/validate.py`.
- **PowerPoint on Windows**, because `finish_deck.py`, `make_8min.py` and `render.ps1` drive it
  through COM. They need `pywin32`.
- **Python**: `pip install -e .` (the scripts import `medrag` and `medrag_p2`) and
  `matplotlib` for `make_figures.py`.
- **`MEDRAG_DATA_DIR`** pointing at the v1 snapshot, outside OneDrive (see D3).
- **`results/`** synced from Drive (`04_results/`). The scripts read:
  - the P1 test summaries `2026-11-27_p1_test_summary` and `2026-12-01_p1_test_summary`, and
    the run folders they list;
  - `2026-12-05_p1_paired_tests_bonferroni`, `2026-11-27_p1_test_faithfulness`,
    `2026-11-18_p1_retrieval_hybrid` (chunk count) and `2026-11-10_p3_profile`;
  - the P2 test summary `2026-12-05_p2_test_summary`, its run folders, and
    `2026-12-05_p2_multi_test_r1` (the decision-card run).
- **`corpus/corpus_v1.manifest.json`** (Drive `02_corpus/`) and `eval/` (in git).
- **The P2 decision log**, from Drive
  `04_results/p2/2026-12-05_p2_decision_card/decisions.jsonl`.

## Build order
Run each command from the repo root.

1. `python docs/28_deck_build/additions_numbers.py <decisions.jsonl>` writes
   `additions_numbers.json`. That file holds the cost, scale and stoptime numbers, and it is
   committed so the slides stay traceable.
2. `python docs/28_deck_build/make_figures.py <decisions.jsonl>` writes `figures/*.png`.
3. `node docs/28_deck_build/build_deck.js --additions` writes `out/28_deck_v4_additions.pptx`.
4. `node docs/28_deck_build/build_enterprise_deck.js` writes `out/sor_rag_agents_story.pptx`.
5. `python docs/28_deck_build/finish_deck.py <export.pptx>` writes `out/28_deck_final.pptx`.
   - `<export.pptx>` is a PowerPoint export of the Drive Google Slides file
     `07_report/28_deck_v2_draft`.
   - The script fills its placeholders, applies text fixes and merges in steps 3 and 4.
   - Every fix must match its old text exactly once, so the script stops if the draft has
     changed.
6. `node docs/28_deck_build/build_enterprise_deck.js --exec` writes
   `out/28_deck_8min_slides.pptx`.
7. `python docs/28_deck_build/make_8min.py` writes `out/28_deck_8min.pptx`. It takes about
   3 minutes in PowerPoint.

`finish_deck.py` edits the draft export by slide number, and a text check guards each edit.
The merge step and `make_8min.py` find slides by title prefix. If you rename a slide title,
update the prefix lists in `finish_deck.py` and `make_8min.py`.

## Other files
- `make.sh` and `render.ps1` were used for the v2 theme comparison. `render.ps1` exports a
  deck's slides to PNG for visual checks.
- Older and theme-test decks are kept locally in `docs/archive/`, which is gitignored.
