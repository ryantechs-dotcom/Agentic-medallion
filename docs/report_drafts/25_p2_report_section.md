<!-- Tracker task 25 (owner Nikhil; this design-only draft is offered to him, with Skylar
     reviewing for accuracy). Written 2026-12-01 from main at 58d9a2b. It describes the design
     only: P2 results come from the task 18 runs after the task 12 ground-truth freeze.
     Every fact cites its source: D5, D16, D24, D25, D26 in docs/DECISIONS.md, docs/contracts.md
     sections 4, 5, 7, 10 and 11, configs/p2.yaml, configs/base.yaml, src/medrag_p2/ (CLAUDE.md,
     tools.py, agents.py, scoring.py, prompts/) and PR #33 (decision cards, merged).
     2026-12-03 (Ryan, task 29 peer review): D24 is DECIDED and the reference mapping is frozen
     (v2, PR #40), so its counts are quoted; primary metric and win rule from D29; added
     Limitations. 2026-12-05: D25 and D26 are DECIDED (Ryan, after the dev runs), and the
     Results section was added from results/2026-12-05_p2_test_summary/. -->

# Problem 2: schema mapping, single agent versus multi-agent

## Question

To build a Silver layer, a data engineer decides for each column of a messy source table where
its values go in the target model and how they are transformed. We ask whether a multi-agent
pipeline, in which a separate verifier checks each proposed mapping against the data, maps
MIMIC-IV source columns to the OMOP Common Data Model better than a single agent with the same
tools, and at what cost in model calls, tool calls, tokens and latency. The multi-agent
pipeline is the champion and the single agent the challenger (`src/medrag_p2/CLAUDE.md`).

## Data and reference mapping

- **Source and target.** The source is the MIMIC-IV demo v1.0 (schemas `mimic_demo_v1_0_core`,
  `_hosp` and `_icu`), the release the OMOP demo was built from (D5). The target is the OMOP
  CDM 5.3. The agents are told that the documentation describes MIMIC v2.x while the data is
  v1.0, and that where the two disagree the data is what they map (`base_v2` prompt).
- **Reference mapping (D16).** One row per (MIMIC v1.0 source column, OMOP target field) pair.
  `is_primary` marks a column's main target, and columns the ETL drops get a `not_mapped` row,
  so precision penalises invented mappings. Each row cites lines in the OHDSI/MIMIC ETL code and
  carries a `verify_sql` check against the OMOP demo that must find no mismatches. Rows follow
  the OMOP demo data where it disagrees with the ETL code. Field level only: concept values
  (code to `concept_id`) are out of scope. Acceptable alternatives are written before any
  agent output exists, because the OMOP demo is one ETL team's choices. NHANES is excluded, as
  it has no external expert mapping.
- **Split (D16, D24).** By whole source table. Dev is `patients` and `admissions`. The test
  tables are four `hosp` tables: `transfers`, `diagnoses_icd`, `prescriptions` and
  `procedures_icd`. With dev they cover person, visit, visit_detail, care_site, death,
  observation, condition, drug and procedure targets. Two tables were swapped out: `icustays`,
  which the ETL never reads (ICU stays come from `transfers`), and `labevents`, whose lab item
  ids were renumbered between the release the OMOP demo used and v1.0, so no row-level check
  could pass without loosening the checker's rule.
- **Size (D24).** The frozen reference mapping (v2, PR #40) has 78 rows. Dev has 21 source
  columns and 33 rows, test 35 columns and 45 rows; 4 dev and 10 test rows are `not_mapped`.
- **What mapping the test tables showed (D24).** Procedure codes without a Procedure-domain
  concept are dropped from the OMOP demo, procedure dates come from the admission's discharge
  time rather than `chartdate`, and some diagnosis codes land in both `condition_occurrence`
  and `observation`. These are the documentation-versus-data conflicts the verifier is meant
  to catch.

## Two architectures, one step loop

Both architectures run on one step loop (`medrag_p2.agents.run_agent`) over the same backend as
Problem 1 (`claude_cli`, `claude-opus-5-5`, effort `high`). Each call is stateless and has no
native tools, so it returns one JSON step (call a tool, or finish) and the next call gets the
whole transcript. Both use the same base prompt, model settings, tools and tool-result cut, so
only the role prompts and the pipeline differ (D25). One agent run covers one source table, and
every agent gets the table's columns, types and row count up front (D25).

| | Single agent (task 14) | Multi-agent (task 15) |
|---|---|---|
| Roles | one agent | retriever -> proposer -> verifier |
| Tools | `search_docs`, `profile_column`, `run_sql` | retriever: `search_docs`, `profile_column`; proposer: none; verifier: `run_sql`, `profile_column` |
| Step budget per table | 30 model calls (`single.max_steps`) | retriever 15 (`retriever_max_steps`), proposer 1 call, verifier 15 (`verifier_max_steps`) |
| Revision | none | rejected specs go back to the proposer once (`revision_rounds: 1`) and are verified again |
| Spec status | every spec stays `proposed` (no verifier) | `verified`, or `needs_human` when the verifier says the data can't settle it or a spec is still rejected after revision |

*Table P2-1. The two architectures (D25, `configs/p2.yaml`, `src/medrag_p2/tools.py`).*

The step budgets are not equalised. Model calls, tool calls, tokens and latency are reported as
cost metrics instead (D25).

## Prompts

Five versioned files in `src/medrag_p2/prompts/`, selected in `configs/p2.yaml` (`p2.prompts`):

- `base_v2.txt` (D30: `base_v1` plus one sentence saying reshaping counts as `transform`),
  shared by every role: the Silver-layer task, the spec fields and mapping types,
  the evidence rules ("never invent a citation or a result"), the v1.0 versus v2.x warning, that
  no OMOP data can be seen, and the one-JSON-step-per-reply protocol.
- `single_v1.txt`: the only agent on the table, with all three tools; check claims against the
  data, then finish with every spec for every source column.
- `retriever_v1.txt`: research each column in the documentation and profile it, do not propose
  mappings, finish with one note per column and its evidence.
- `proposer_v1.txt`: no tools; write the specs from the researcher's notes, cite only evidence
  in the message, and on revision replace only the rejected specs.
- `verifier_v1.txt`: check each spec against the source data and the claimed evidence, and
  return `verified`, `rejected` (with the reason) or `needs_human` with the SQL evidence.

As in Problem 1, a prompt is never edited after a run has used it; it is copied to `_v2`. Each
run records every prompt's file and sha256 in its `config.json` (docs/contracts.md section 10,
`src/medrag_p2/prompts/README.md`).

## Tools and guards

- **Tools.** `search_docs` is the shared hybrid retriever (docs/contracts.md section 4),
  `run_sql` the shared SQL tool, which allows one read-only `SELECT` or `WITH` statement with a
  cap of 50 rows and a 10 s timeout (section 5, `configs/base.yaml` `verify`), and
  `profile_column` the column profiler (section 11). Each tool result is cut to 6,000
  characters in the prompt (`p2.max_tool_result_chars`).
- **The answer key is off limits (D25).** The OMOP demo sits in the same database, and in a
  real Silver build the target would be empty. The guard in `src/medrag_p2/tools.py` refuses,
  before anything runs, any `run_sql` text that names a blocked term (`p2.blocked_sql_terms`:
  `omop_demo`, `mimic_demo_v2_2`, `nhanes_2017_2018`, `query_table`, `query(`), and any
  `profile_column` call outside the three v1.0 source schemas (`p2.source_schemas`). Agents
  learn OMOP from the CDM specification in the corpus.
- **Refused calls are counted.** The guard is a substring check, written against honest
  mistakes rather than an adversary, so every SQL call is logged and refused calls are counted
  as `cost.blocked_tool_calls` in `metrics.json` (`src/medrag_p2/scoring.py`).
- **Run guards (D25).** Real runs need the frozen reference mapping (D16) and a clean git tree,
  and the test split needs an explicit test flag. A fake backend exercises the pipeline without
  a model.

## Step budgets and the forced finish (D26)

- Every agent's last allowed call may only finish, and the prompt says so on that call. An
  agent that still doesn't finish ends with no output and a **warning**, not an error.
- Running out of steps is an outcome of the architecture and its budget, so it stays in the
  scored run. Only a backend failure (timeout, refusal, usage limit) is an error. Warnings are
  reported per table (`warnings` in `outputs.jsonl`, `cost.tables_with_warning` in
  `metrics.json`).
- A run stops after `generation.max_consecutive_errors` (3) tables in a row fail, and
  `--resume` redoes only the errored tables. It refuses if the architecture, split, repeat,
  tables, prompts, reference mapping, corpus, `generation` or `p2` settings changed, and, for
  real runs, if HEAD moved since the run started.
- The rule is the same for every role in both architectures, so the comparison stays fair.
  Before it, a retriever that used its 15 steps stopped the table before the verifier ran, and
  a single agent that used its 30 steps returned no specs at all.

## Spec format (docs/contracts.md section 7)

Each agent writes one JSON object per (source column, proposed target) to `outputs.jsonl`:
`spec_id`, the source schema, table and column, `target_table` and `target_field` (null for
`not_mapped`), `mapping_type` (`direct`, `transform`, `concept_lookup`, `derived`,
`not_mapped`), `target_type`, `transform_rule`, `evidence` (documentation sections and/or SQL
results), `confidence` (0 to 1), `status` (`proposed`, `verified`, `rejected`, `needs_human`)
and `agent`. The field names match the reference mapping, so scoring is a join on (source
table, source column, target table, target field). Every spec is validated with
`medrag.contracts.validate(spec, "p2_spec")`.

## Scoring (`src/medrag_p2/scoring.py`)

Per run, overall and per table, in `metrics.json`:

- `precision`, `recall`, `f1` over (column, target) pairs, strict (exact reference pair), and
  `precision_lenient`, `recall_lenient`, `f1_lenient`, which also accept a listed acceptable
  alternative;
- `top1_accuracy` and `top3_accuracy` (`p2.top_k` = 3), strict and lenient: the column's
  primary target is the agent's most confident spec, or among its three most confident;
- `mapping_type_accuracy` on strictly matched pairs;
- `evidence_valid_share`: specs with at least one evidence item, whose documentation citations
  exist in the corpus and whose SQL re-runs without error;
- multi-agent only, `verifier_catch_rate` (of the proposer's first-round specs that are wrong,
  the share the verifier rejected or sent to a human) and `verifier_false_alarm_rate` (the
  same share among the right ones);
- `cost`: `model_calls`, `tool_calls`, `input_tokens`, `output_tokens`, `latency_s`,
  `cost_usd_estimate`, `blocked_tool_calls`, `tables_with_error`, `tables_with_warning` and
  `needs_human_specs`.

Cleaning-rule correctness needs a judge and is not scored yet (D25). Each architecture ran three
times on the test split (D29), and we report the mean and the spread.

**Primary metric and win rule** (fixed before any real P2 run, D29). The headline is
strict `f1` on the test split, as mean (min-max) over the repeats. The architecture with the
higher mean strict F1 wins if the two repeat ranges don't overlap (ranges that touch count as
overlapping); otherwise we report no clear difference. A repeat that makes no specs counts as
F1 = 0. Every other metric, `f1_lenient` and cost included, is reported next to it but does
not pick the winner. Strict is the headline because lenient recall can credit an acceptable
alternative in place of a missed primary target (D24).

## Human in the loop: decision cards (task 19, PR #33)

Specs that end as `needs_human` become decision cards. A card shows the question, the
proposer's first and final spec, the verifier's verdicts, the documentation and data evidence,
the impact of the default rule on the Bronze column, and the options. Approving applies a plain
value-mapping rule through the read-only connection, writes a Silver preview CSV and logs
the decision; rejecting leaves the column unmapped. A rule that cannot run is refused rather
than approved. The demo (`src/medrag_p2/decision_card.py`, PR #33) runs on a labelled
mock (`patients.gender`, where the proposer swaps the gender concept ids and the verifier
rejects the spec), not on a run result; cards for the test runs' `needs_human` specs were not
built for this report.

## Design trade-offs

- The multi-agent pipeline separates finding evidence from checking it, and its verifier can
  send a spec back or to a human, at the cost of more model calls. Budgets are not equalised,
  so the comparison is made at the reported cost (D25).
- Both architectures share the model, base prompt and tools, so a difference reflects the
  architecture, not the wording (D25, `src/medrag_p2/CLAUDE.md`).
- The reference mapping is one ETL team's choices; lenient metrics credit the acceptable
  alternatives written before any run (D16).
- Only field-level mappings are scored. Concept values (D16) and cleaning-rule correctness
  (D25) are not.
- The answer-key guard is a substring check, so refused calls are counted rather than assumed
  impossible (`src/medrag_p2/tools.py`), and the monitoring plan reviews any above 0.

## Limitations

- **Small reference set.** The test split has 35 source columns and 45 reference pairs from 100
  demo patients, so one pair moves recall by about 0.02. The repeats measure run-to-run noise,
  not the uncertainty from sampling so few columns, and we run no significance test.
- **One ETL team's choices.** The reference follows one ETL and the OMOP demo it produced.
  Acceptable alternatives soften this for the lenient metrics; the headline is strict.
- **Field level only.** Concept values (D16) and cleaning-rule correctness (D25) are not
  scored.
- **The version conflict is given away.** The base prompt tells the agents that the
  documentation describes v2.x and the data is v1.0 (`base_v2.txt`, "Things to know"), so
  P2 cannot test whether agents notice that conflict on their own. P1's C4 is not told.

## Results (test split)

Three repeats per architecture ran on Dec 5 at commit `dde48b2` with a clean tree
(`results/2026-12-05_p2_{single,multi}_test_r{1,2,3}`). The table and the verdict come from
`results/2026-12-05_p2_test_summary/`: `table.md` from `scripts/p2_results_table.py` and
`verdict.json` from `scripts/p2_verdict.py` (the D29 rule). Cells are mean (min-max) over the three
repeats; cost is per run, summed over the four tables. In multi-agent repeat 2 a network outage
failed two tables; they were re-run with `--resume`, which redoes only the failed tables at the
same commit and settings (D26).

| Metric | Single agent | Multi-agent |
|---|---|---|
| `f1` | 0.710 (0.699–0.731) | 0.667 (0.648–0.692) |
| `precision` | 0.634 (0.621–0.644) | 0.588 (0.567–0.610) |
| `recall` | 0.807 (0.778–0.844) | 0.770 (0.756–0.800) |
| `f1_lenient` | 0.837 (0.828–0.842) | 0.808 (0.785–0.840) |
| `top1_accuracy` | 0.667 (0.629–0.714) | 0.648 (0.600–0.686) |
| `top3_accuracy` | 0.781 (0.743–0.829) | 0.733 (0.714–0.771) |
| `mapping_type_accuracy` | 0.908 (0.886–0.921) | 0.913 (0.882–0.941) |
| `evidence_valid_share` | 0.715 (0.638–0.763) | 0.254 (0.190–0.322) |
| `verifier_catch_rate` | — | 0.248 (0.154–0.375) |
| `verifier_false_alarm_rate` | — | 0.132 (0.114–0.170) |
| `model_calls` | 35.3 (33–37) | 84.3 (80–91) |
| `latency_s` | 560.376 (521.266–612.289) | 1004.951 (905.600–1168.613) |
| `cost_usd_estimate` | 2.793 (2.582–2.992) | 6.316 (5.859–6.763) |
| `needs_human_specs` | 0.0 (0–0) | 8.7 (7–11) |
| `blocked_tool_calls` | 0.0 (0–0) | 4.0 (4–4) |

**Verdict (D29): the single agent wins.** Its strict F1 range (0.699-0.731) lies above the
multi-agent range (0.648-0.692), so the ranges don't overlap. The gap between them is small,
though, and the repeats measure only run-to-run noise (see Limitations).

- **Mapping quality.** The single agent is also ahead on lenient F1 (0.837 against 0.808),
  top-1 (0.667 against 0.648) and top-3 accuracy (0.781 against 0.733). The multi-agent
  pipeline is ahead only on `mapping_type_accuracy` (0.913 against 0.908) and on the
  `transfers` table (strict F1 0.836 against 0.820).
- **Hardest table.** `diagnoses_icd` has the lowest strict F1 for both (0.567 single, 0.437
  multi): diagnosis codes route by concept domain to several OMOP tables (D24).
- **The verifier.** It rejected or sent to a human 0.248 of the proposer's wrong first-round
  specs and 0.132 of the right ones, and left 8.7 `needs_human` specs per run (7-11), the
  input for decision cards.
- **Evidence.** 0.715 of the single agent's specs have valid evidence against 0.254 for the
  multi-agent pipeline. Its proposer has no tools and writes its evidence from the retriever's
  findings, so more of its citations fail to re-run or to match a corpus section.
- **Cost.** The multi-agent pipeline used more than twice the model calls (84.3 against 35.3)
  and list-price cost ($6.32 against $2.79 per run), and took 1,005 s against 560 s.
- **Answer-key guard.** Each multi-agent run had 4 blocked tool calls, all `profile_column`
  calls outside the v1.0 source schemas; no SQL reached the OMOP answer key.

## Status

D24, D25, D26, D29 and D30 are DECIDED. The dev runs
(`results/2026-12-05_p2_{single,multi}_dev_r1`) were used only to check timing and warnings
before the test runs (D25, D26); no setting changed after them.
