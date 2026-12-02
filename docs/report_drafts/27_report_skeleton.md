<!-- Tracker task 27 (compile report, owner Nikhil). Map of the report's sections. Written by
     Ryan on 2026-12-01 from the tracker (00_admin/project_tracker.xlsx on the Drive, as of
     that afternoon), docs/report_drafts/ on main (d495ded), open PRs #25-#27, Drive 07_report/
     and docs/sources.md. It holds facts only: no numbers, and no prose for other owners'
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

The Drive `07_report/` copies of `24_p1_faithfulness_hallucination.md` and
`26_eda_data_summary.md` match the repo files on main byte for byte. The Drive copy of
`26_eda_data_summary.md` doesn't have the text section from PR #27.

## Front matter (rubric: Abstract / Conclusion, task 27, Nikhil)

| Item | Source | Status |
|---|---|---|
| Title, author names (Ryan, Skylar, Jack, Nikhil) | team | not started |
| Abstract | written at compile time, from the sections below | not started |
| Table of contents | generated at compile time | not started |
| Introduction / research question | `docs/PROJECT_CONTEXT.md` (research framing), `CLAUDE.md` (research question). No tracker task covers it. | not started |
| Conclusion | written at compile time | not started |
| References | `docs/sources.md`, section "Citations" (MIMIC-IV demo v1.0 and v2.2, MIMIC-IV OMOP demo v0.9, PhysioNet, NHANES 2017-2018, MIMIC website docs, OHDSI MIMIC ETL, OMOP CDM v5.3). Add model and library citations as needed. | partial |

## 1. Data and EDA (rubric: EDA)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Data sources and licenses | 3, Ryan | `docs/sources.md`; "Sources" in `26_eda_data_summary.md` | main | none |
| RAG corpus | 5, Ryan | `docs/DECISIONS.md` D13; Drive `02_corpus/v1/` manifest | main (decision log only) | none |
| Tabular data summary | 8, 26, Jack | `docs/report_drafts/26_eda_data_summary.md` | main | none for the tabular part |
| Text-EDA summary | 10, 26, Jack (numbers from Nikhil's notebook) | section added to `26_eda_data_summary.md` on `jack/26-text-eda-section` | PR #27 | task 10 is Done, so PR #27 can be finalised against main |
| Notebooks behind both | 8 Jack, 10 Nikhil | `notebooks/tabular_eda.ipynb`, `notebooks/text_eda.ipynb` | main | none |
| Embeddings, similarity heatmap, output inspection | 22, Nikhil | none yet. bge UMAP and heatmap figures exist in Drive `04_results/p3/2026-12-01_p3_eda_text_rerun/` | not started | "Figures + short table of model failures" |

## 2. Problem 1: RAG vs. non-RAG for documentation Q&A (rubric: Model Training & Eval)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| P1 report section (question, eval set, conditions, prompts, scoring, results, pros/cons, limitations) | 24, Jack | `docs/report_drafts/24_p1_report_section.md` on `jack/24-p1-report-section` | PR #25 | Ryan's review comments; waits on Nikhil's check of PRs #23 and #24 |
| Faithfulness and hallucination (full text) | 17, 24, Ryan | `docs/report_drafts/24_p1_faithfulness_hallucination.md` | main | condensed into PR #25; the full text is for wherever space allows |
| Results table (source of every P1 number) | 17 | Drive `04_results/p1/2026-11-27_p1_test_summary/table.md`, D27 | main (script), Drive (table) | Nikhil's check of PR #23. An answerable-only `needs_data` breakdown is pending in a separate PR from Ryan. |
| Eval set, retriever, judge validation | 9, 11, 13, Ryan | D18, D20-D23 in `docs/DECISIONS.md`; `docs/PROBLEM1_PLAN.md` | main | none |

## 3. Problem 2: schema mapping, single- vs. multi-agent (rubric: Model Training & Eval)

**Blocked on task 12 (P2 ground-truth freeze, Skylar).** Tasks 18, 23 (P2 part), 25 and 19 all
wait on it.

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| P2 ground truth | 12, Skylar | `eval/p2/p2_ground_truth_draft.csv`, `p2_ground_truth_draft_review.md`, D24 | main (draft, not frozen) | review 77 rows, settle two counts, freeze, sha256 in D24, Nikhil review |
| Agent design (single and multi) | 14, 15, Skylar | D25, D26; `src/medrag_p2/` | main (code and decision log) | Skylar to check PRs #21 and #22 |
| P2 final runs and results table | 18, Skylar | `scripts/p2_results_table.py`; Drive `04_results/p2/` (empty) | not started | blocked by task 12 |
| P2 report section | 25, Skylar | none | not started | "Draft from D24/D25 now; results after #18" |

## 3a. Problem 3: conflict classification, scoped out

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| P3 scoped-out paragraph | D28 / issue #31, Jack | `docs/report_drafts/31_p3_scoped_out.md` | on main after this PR | none |

## 4. Comparison across approaches (rubric: Model Training & Eval)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Comparison tables and charts, one results table per problem | 23, Nikhil | P1: Drive `04_results/p1/2026-11-27_p1_test_summary/table.md`. P2: none yet | not started | P1 part ready; P2 part waits on task 18 |

## 5. Model Ops (rubric: Model Ops)

| Section | Task, owner | Draft source | Status | Open (tracker) |
|---|---|---|---|---|
| Deployment architecture diagram and write-up | 20, Jack | `docs/report_drafts/20_modelops_deployment.md` on `jack/20-21-modelops-monitoring` | PR #26 | Ryan's review comments; P2 baselines are placeholders until task 18 |
| Prompt versioning and monitoring plan | 21, Jack | `docs/report_drafts/21_modelops_monitoring.md`, same branch | PR #26 | same as above |
| Human-in-the-loop decision-card demo | 19, Skylar | none | not started | needs `needs_human` specs from a real multi-agent run (task 18 dev runs) |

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
| Rehearsal and backup demo video | 30, All | not started (due Dec 3) |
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
- **The `needs_data` breakdowns mix question sets in the same way.** See Ryan's comment on
  PR #25 and the pending answerable-only rows.
- **D24-D27 in `docs/DECISIONS.md` are still PROPOSED.** Check their status before quoting them
  as final.
- **Every number in the report must come from a run folder** (`results/<date>_<pN>_<condition>/`,
  on the Drive under `04_results/`) or a decision-log entry that cites one. No hand-typed numbers.
