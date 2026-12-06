<!-- Tracker task 27 (compile report, owner Nikhil). Map of the report's sections. Written by
     Ryan on 2026-12-01 from the tracker (00_admin/project_tracker.xlsx on the Drive, as of
     that afternoon), docs/report_drafts/ on main (d495ded), open PRs #25-#27, Drive 07_report/
     and docs/sources.md. Refreshed 2026-12-01 evening against main at 3e5f381 (PRs #25, #27
     and #30 merged). Refreshed again 2026-12-01 late against main at ee45e2f (PRs #26, #34
     and #37 merged; compile draft in PR #36). It holds facts only: no numbers, and no prose for other owners'
     sections. The compile owner decides how to use it. -->

# Report skeleton: sections, sources and status

What this file is for: putting the report together should be mostly assembly. Each section below
lists its tracker task, its owner, where the draft is, and what's still open according to the
tracker. Sections are grouped by the tracker's "Rubric section" column. The order is a suggested
reading order, and the tracker doesn't fix one.

**Status key:**
- **main** means the draft is merged in `docs/report_drafts/`.
- **PR #n** means the draft is in an open pull request.
- **not started** means there is no draft anywhere.

The Drive `07_report/` copy of `24_p1_faithfulness_hallucination.md` matches the repo file on
main byte for byte. The Drive copy of `26_eda_data_summary.md` is older than main: it doesn't
have the text section merged in PR #27.

## Front matter (rubric: Abstract / Conclusion, task 27, Nikhil)

| Item | Source | Status |
|---|---|---|
| Title, author names (Ryan, Skylar, Jack, Nikhil) | team; draft in `docs/report_drafts/27_report_v1_draft.md` | PR #36 (Jack's offer; Nikhil decides) |
| Abstract | written at compile time, from the sections below; draft in the same file | PR #36 (Jack's offer; needs P2 results) |
| Table of contents | generated at compile time | not started |
| Introduction / research question | `docs/PROJECT_CONTEXT.md` (research framing), `CLAUDE.md` (research question). No tracker task covers it. Draft in the same file | PR #36 (Jack's offer) |
| Conclusion | written at compile time; draft in the same file | PR #36 (Jack's offer; needs P2 results) |
| References | `docs/sources.md`, section "Citations" (MIMIC-IV demo v1.0 and v2.2, MIMIC-IV OMOP demo v0.9, PhysioNet, NHANES 2017-2018, MIMIC website docs, OHDSI MIMIC ETL, OMOP CDM v5.3). Add model and library citations as needed. | partial (PR #36 lists them; model and library citations still TODO) |

## 1. Data and EDA (rubric: EDA)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Data sources and licenses | 3, Ryan | `docs/sources.md`; "Sources" in `26_eda_data_summary.md` | main | none |
| RAG corpus | 5, Ryan | `docs/DECISIONS.md` D13; Drive `02_corpus/v1/` manifest | main (decision log only) | none |
| Tabular data summary | 8, 26, Jack | `docs/report_drafts/26_eda_data_summary.md` | main | none for the tabular part |
| Text-EDA summary | 10, 26, Jack (numbers from Nikhil's notebook) | text section of `docs/report_drafts/26_eda_data_summary.md` | main (PR #27, follow-up #34) | none |
| Notebooks behind both | 8 Jack, 10 Nikhil | `notebooks/tabular_eda.ipynb`, `notebooks/text_eda.ipynb` | main | none |
| Embeddings, similarity heatmap, output inspection | 22, Ryan | `docs/report_drafts/22_output_inspection.md` (P1 only); bge UMAP and heatmap figures in Drive `04_results/p3/2026-12-01_p3_eda_text_rerun/` | draft in PR | P1 only; P2 output inspection after #18 |

## 2. Problem 1: RAG vs. non-RAG for documentation Q&A (rubric: Model Training & Eval)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| P1 report section (question, eval set, conditions, prompts, scoring, results, pros/cons, limitations) | 24, Jack | `docs/report_drafts/24_p1_report_section.md` | main (PR #25) | none; figures and word budget at compile |
| Faithfulness and hallucination (full text) | 17, 24, Ryan | `docs/report_drafts/24_p1_faithfulness_hallucination.md` | main | condensed into the P1 section; the full text is for wherever space allows |
| Results table (source of every P1 number) | 17 | Drive `04_results/p1/2026-12-01_p1_test_summary/table.md` (adds answerable-only `needs_data` rows, PR #30; other rows identical to the 11-27 table), D27 | main (script), Drive (table) | none. Jack reproduced the tables from the run folders (PR #25 comment); D27 DECIDED 2026-12-05 |
| Eval set, retriever, judge validation | 9, 11, 13, Ryan | D18, D20-D23 in `docs/DECISIONS.md`; `docs/PROBLEM1_PLAN.md` | main | none |

## 3. Problem 2: schema mapping, single- vs. multi-agent (rubric: Model Training & Eval)

**Blocked on task 12 (P2 ground-truth freeze, Skylar).** Tasks 18, 23 (P2 part), 25 and 19 all
wait on it.

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| P2 ground truth | 12, Skylar | `eval/p2/p2_ground_truth_draft.csv`, `p2_ground_truth_draft_review.md`, D24 | main (draft, not frozen) | review 77 rows, settle two counts, freeze, sha256 in D24, Nikhil review |
| Agent design (single and multi) | 14, 15, Skylar | D25, D26; `src/medrag_p2/` | main (code and decision log) | Skylar to check PRs #21 and #22 |
| P2 final runs and results table | 18, Skylar | `scripts/p2_results_table.py`; Drive `04_results/p2/` (empty) | not started | blocked by task 12 |
| P2 report section | 25, Nikhil (from Skylar 2026-12-01; Skylar reviews) | none; placeholder section 4 in PR #36 | not started | draft approach, prompts and design from D24-D26 now; results after #18 |

## 3a. Problem 3: conflict classification, scoped out

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| P3 scoped-out paragraph | D28 / issue #31, Jack | `docs/report_drafts/31_p3_scoped_out.md` | on main after this PR | none |

## 4. Comparison across approaches (rubric: Model Training & Eval)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Comparison tables and charts, one results table per problem | 23, Nikhil | P1: Drive `04_results/p1/2026-12-01_p1_test_summary/table.md`. P2: none yet | not started | P1 part ready; P2 part waits on task 18 |

## 5. Model Ops (rubric: Model Ops)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Deployment architecture diagram and write-up | 20, Jack | `docs/report_drafts/20_modelops_deployment.md` | main (PR #26) | P2 baselines are placeholders until task 18 |
| Prompt versioning and monitoring plan | 21, Jack | `docs/report_drafts/21_modelops_monitoring.md` | main (PR #26, follow-up #37) | same as above |
| Human-in-the-loop decision-card demo | 19, Jack (from Skylar 2026-12-01; Skylar reviews) | `src/medrag_p2/decision_card.py` on `jack/19-decision-card-demo` | PR #33 | demo on a mock spec; real cards need `needs_human` specs from task 18 dev runs |

## 6. Source code (rubric: Source Code)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Repo, environment, shared formats | 2, 4, Ryan | `README.md`, `docs/contracts.md`, `docs/ARCHITECTURE.md` | main | none |
| Bronze ingest and profiler | 7, Jack | `src/medrag_p3/bronze_profile.py`, `scripts/profile_tables.py` | main | none |
| Code cleanup and run instructions | 31, Jack | none | not started | due Dec 4; waits on task 18 |

## 7. Management and delivery (rubric: Management, Presentation)

| Item | Task, owner | Status |
|---|---|---|
| Peer review: swap sections and give feedback | 29, All | not started (due Dec 1, waits on task 27) |
| Slide deck | 28, Skylar | Done (v2 in Drive `07_report/28_deck_v2_draft`); owners fill in their slides |
| Rehearsal and backup demo video | 30, All | not started (due Dec 5) |
| Submission of report, slides and code | 32, Nikhil | not started (due Dec 6, 11:59) |

## Not covered by any tracker task

- **Problem 3 (conflict classification, Jack).** Scoped out; see section 3a (issue #31, D28).
- **Introduction / research question.** It falls under the front matter above, and no task owns
  it.
- **Task 16** doesn't exist in the tracker; the numbering skips from 15 to 17.

## Number caveats for the compile

These point to the source and don't restate values:
- **Compare P1 conditions on answerable accuracy only.** C2 skips the unanswerable questions, so
  overall accuracy covers different question sets. See D27 and the note under the P1 results
  table.
- **The plain `needs_data` rows mix question sets in the same way.** Quote the
  `needs_data (answerable)` rows of the 12-01 table instead, as the P1 section does (PR #30).
- **D24-D27 in `docs/DECISIONS.md` are DECIDED** (2026-12-05 update: D24 by Skylar, D25 by
  Skylar and Ryan, D26 and D27 by Ryan; D27 was merged with admin rights without Nikhil's
  review, and he can amend it).
- **Every number in the report must come from a run folder** (`results/<date>_<pN>_<condition>/`,
  on the Drive under `04_results/`) or a decision-log entry that cites one. No hand-typed numbers.
