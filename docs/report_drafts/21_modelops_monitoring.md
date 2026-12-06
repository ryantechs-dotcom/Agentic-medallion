<!-- Tracker task 21 (Jack). DRAFT, written 2026-12-01. Baselines are copied from D23, D26, D27 and
     docs/report_drafts/24_p1_faithfulness_hallucination.md. Alert thresholds are PROPOSALS for the
     team to confirm; none are tuned or tested. P2 baselines are placeholders until the P2 runs (#18)
     exist (waiting on Skylar's #12 freeze). Prompt facts: docs/contracts.md section 10. -->

# Prompt versioning and monitoring plan

## Prompt versioning (what we do now)

- One file per version, `<purpose>_v<N>.txt`, in the problem's own package
  (`src/medrag/generation/prompts/`, `src/medrag_p2/prompts/`). Loaded with `load_prompt`, which
  returns file, text and sha256.
- **Never edit a version that has results.** Copy it to `_v<N+1>` and change the copy. P1's
  prompts: `answer_v1` (strict, passages only), `answer_v2` (frozen for all conditions),
  `judge_v1`, `verify_plan_v1`.
- Every run records each prompt's file and sha256 in `config.json`, and the judge's in
  `metrics.json`, along with the git commit and a dirty-tree flag. Full runs refuse a dirty
  tree, and resume refuses if HEAD moved, so a number can always be tied to the exact text that
  produced it.
- A `.gitattributes` rule keeps prompt bytes unchanged. We learned why on dev: a CRLF checkout
  changed a prompt's sha256 and the run no longer matched its files (D20). It is fixed and tested.
- Changing a prompt means a new version, a dev comparison, and re-running every condition that
  shares it. The v1 vs v2 grounding ablation is the example: v2 raised C3's dev answerable
  accuracy to 0.877 in the Nov 10 run, but its hallucination rate from 0.000 to 0.167 (D20).
  A re-run of the same setup scored 0.862, the dev baseline below (D21, D23).

## What to monitor

Signals come from the run folders we already write, so monitoring needs no new instrumentation.
Baselines are the final test-split values (mean over 3 repeats) unless marked dev.

| Signal | Field | Baseline | Proposed alert |
|---|---|---|---|
| Answerable accuracy (canary: dev set only) | `metrics.json` | dev: C3 0.862, C4 0.954, i.e. 56 and 62 of 65 answerable (D23, C3 re-run vs C4). Test, for reference: C3 0.702, C4 0.851 (D27) | a drop of at least 2 of the 65 answerable dev questions on two runs in a row (two identical dev C3 runs differed on 1 question, D21) |
| Hallucination rate on unanswerable questions | `metrics.json` | 0.000 on test (n = 8); dev C3 0.167, C4 0.250 (n = 12) | any rise over the dev baseline |
| Confidently wrong answers | verdict mix | incorrect, of 47 answerable test questions: C3 1 in each repeat, C4 0-1 (shares 0.021, 0.007) | 2 or more above the baseline count (one answer moves the share by 0.021) |
| Abstention on answerable questions | verdict mix | dev: C3 0.046, C4 0.015 (D23 "wrong abstain"). Test, for reference: C3 0.156, C4 0.064 | change in either direction by more than 0.05; a jump means retrieval or the prompt changed |
| Invalid citations (id not given to the model) | run outputs | 0.000 in every repeat | any value above 0 |
| Citation support (second model, blind) | spot check, 80-item sample | C3 0.861, C4 0.682 fully supported; none unsupported | any "no" rating; support below baseline on a refreshed sample |
| Gold-section citation rate | run outputs | C3 0.756, C4 0.727 | informational only (a weak proxy) |
| Retrieval quality | recall@5, MRR on dev | hybrid structure: 0.754, 0.649 (D21) | drop after any corpus or index rebuild |
| C4 SQL errors / queries per question | `tool_calls` | 0 errors in 199 queries on dev (D23) | any sustained error rate; a no-retry planner makes this the first thing to break |
| Cost and latency | `usage`, `latency_s` | tokens C3 3,866, C4 8,605; latency 6.5 s, 13.7 s | more than 25% above baseline |
| Run errors and seat stops | `error`, resume events | 0 error rows in 12 test runs; 1 unexplained stop (C4 test r1, 54/55), finished by `--resume` (D27) | any stop after consecutive errors |
| P2 blocked tool calls | `cost.blocked_tool_calls` | test: single 0, multi 4 per run, all `profile_column` outside the source schemas (`2026-12-05_p2_test_summary`) | any value above 0 is reviewed: the agent tried to read the answer key (D25) |
| P2 tables ending in a warning | `cost.tables_with_warning` | test: 0 in every run (`2026-12-05_p2_test_summary`) | rising trend in the count (the field lists table ids; agents running out of steps, D26) |

Rows that list only test values (confidently wrong answers, citation support) have no dev
baseline yet. A dev baseline for them needs one dev run through `scripts/p1_faithfulness.py`;
until then those rows are reference values, not alert baselines.

The unanswerable set is small (8 test, 12 dev), so a single question moves the rate by 8 to 12
points. Treat this signal as an alarm to look at the answers, not as an estimate. The canary
never runs on the test split: test questions are reserved for final runs (project
research-integrity rules), so scheduled checks use the dev set and its baselines.

## Drift: what can change and how we would see it

| Source of drift | How it shows | Check |
|---|---|---|
| Model update behind the same name | accuracy, abstention or verdict mix shifts with no code change | re-run the dev set on a schedule and compare with the baseline; model id, effort and prompt hash are recorded per run |
| Documentation updates (for example MIMIC v2.x text, new NHANES cycle) | retrieval metrics and conflict-question accuracy change | corpus manifest sha256 is stored per run; any change triggers a dev re-run before use |
| Data snapshot changes | SQL results and `needs_data` accuracy change | snapshot version is recorded per run; the snapshot is frozen, so a new version is a deliberate event |
| Doc/data mismatch (the version problem itself) | conflict-question accuracy, C4's use of SQL | keep conflict questions in the dev canary set and track them separately |
| Prompt edits | any of the above | versioning rules above; no unversioned edits |

## Human review

- Sample weekly: low-support or abstained answers, any C4 answer that cites no document, and any
  hallucination alarm.
- Re-validate the judge against fresh hand labels after any judge prompt or model change. The
  current check is 30 dev items, one annotator (agreement 0.50, kappa 0.25, judge stricter in
  all 15 disagreements; D22).
- P2: a spec the verifier rejects goes back to the proposer once, and to `needs_human` if it
  is still rejected or the data can't settle it (D25). `verified` specs get no human review in
  this design, so review every `needs_human` card and a sample of `verified` specs.

## Limits of this plan

It is a design. We did not run it on a schedule or tune the thresholds, and the baselines come
from one commit and three repeats of one model, so they measure sampling noise only. The
citation-support check used one model that was not validated against humans. The P2
baselines come from the three test runs of each architecture (`2026-12-05_p2_test_summary`).
