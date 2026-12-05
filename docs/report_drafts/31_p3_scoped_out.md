<!-- Issue #31 (P3 scoped out), Jack. Every claim cites its source; nothing here is newly
     counted. Sources: D28 (P3 scoped out) and D10, D24, D27 in docs/DECISIONS.md;
     docs/contracts.md section 8; docs/PROJECT_CONTEXT.md; project plan 6.3 (Drive
     00_admin/project_plan.md); P1 conflict row in
     04_results/p1/2026-11-27_p1_test_summary/table.md; EDA in 26_eda_data_summary.md.
     D24's counts are still under review in task 12, so none are quoted here. -->

# Problem 3: conflict classification (scoped out)

We planned a third comparison, a classifier that labels a conflict between documentation and data
by type (a fine-tuned DistilBERT against a few-shot LLM), and cut it. It was optional in the
project plan, and with Problem 2 still waiting on its ground-truth freeze, the remaining time went
there. We also had too little to train on: the only labelled conflicts are the 23 Problem 1
conflict questions, of which the 9 test questions must stay out of training. That leaves 14 dev
examples across five conflict types, one type with a single example (D28).

We kept the design and evidence. The 23 Problem 1 conflict questions use the conflict types
(version mismatch, document versus data, inconsistent documents, data as loaded, data only), and
the label format (`docs/contracts.md` section 8) keeps the entered / stored / reported origin as a
field for routing each conflict to a reviewer. The Problem 1 result shows why conflicts matter: on
conflict questions, checking the data raised accuracy from 0.333 (RAG) to 0.704 (RAG with SQL
checks; D27), the largest gain of any question type. Conflicts we found while profiling and mapping
include renumbered lab item IDs between MIMIC releases, procedure codes the OMOP conversion drops,
procedure dates taken from the admission's discharge time rather than `chartdate`, some diagnoses
landing in two OMOP tables (D24), NHANES zeros stored as 5.4e-79 (D10), and refusal codes that are
not always 7 and 9 (section 2).

**Future work.** Generate labelled conflicts by controlled corruption (renamed, repurposed or
mismatched fields), then compare a fine-tuned DistilBERT with a few-shot LLM on macro-F1, a
per-class confusion matrix, cost and latency.
