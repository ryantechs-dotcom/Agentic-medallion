<!-- Tracker task 20 (Jack). DRAFT, written 2026-12-01. Describes (a) the system as built and
     (b) a proposed deployment. Facts about what we run are from docs/ARCHITECTURE.md,
     docs/contracts.md, configs/base.yaml and D18-D26. Section "Proposed deployment" is a design
     proposal, not something we built or tested. -->

# Deployment architecture and Model Ops

## What we built

The system answers documentation questions (P1) and proposes column mappings (P2) over three
sources, and can check its answers against the data. The P2 pipeline is built and tested with a
fake backend; no real P2 run exists yet. It has five parts.

```
 data/docs (MIMIC, OMOP, NHANES)                data/project.duckdb  (frozen snapshot v1, read-only)
        |                                                 ^                    ^
  build_corpus.py                                         |                    |
        v                                          verify/sql_tool.py   verify/profile.py
 corpus_v1.jsonl + manifest (sha256)                      ^                    ^
        |                                                 |                    |
  structure-aware chunks                                  +----------+---------+
        v                                                            |
 BM25 index  +  dense index (bge-small-en-v1.5 embeddings,           |
 (in memory)    cached as .npy keyed by chunk-text hash)             |
        \________ hybrid, reciprocal rank fusion ________/           |
                          v                                          |
                  top-k passages [doc#section]                       |
                          v                                          v
   P1: fixed pipeline (C3 answer; C4 adds a planning call -> SQL -> [sql:N] passages)
   P2: step loop, one JSON step per call (single agent, or retriever -> proposer -> verifier)
                          v
        generation/llm.py  backend interface  ->  claude_cli (headless Claude Code, claude-opus-5-5)
                          v
   evaluation/runner.py -> results/<date>_<pN>_<condition>/{config.json, outputs.jsonl, metrics.json}
                          v
   judge (judge_v1) -> judgments.jsonl;  scripts/sync_drive.py -> team Drive 04_results/<pN>/
```

| Layer | What we use | Why / limits |
|---|---|---|
| LLM | `claude-opus-5-5`, effort `high`, through headless Claude Code on one team seat (D20) | No team API credits. The model runs inside Claude Code's harness (about 1,300 extra input tokens), usage counts against the seat, and the CLI's cost figure is a list-price estimate. No temperature setting exists, so variance is measured with repeats. |
| Vector store | No database server. The corpus is small (1,325 structure chunks), so embeddings are a NumPy array cached on disk, keyed by a hash of the chunk texts, and searched in memory. | Simple and reproducible. It would not scale to a large or frequently updated corpus. |
| Keyword index | BM25 over the same chunks, fused with the dense ranking by reciprocal rank fusion (k = 60) | Hybrid had the best recall@1 and MRR on dev (D21). |
| Data store | DuckDB file, opened read-only through `medrag.db.connect()`; SQL tool allows a single SELECT/WITH, 50 rows, 10 s | The snapshot is frozen and never edited (project rule in CLAUDE.md). P2's tools refuse queries that touch the OMOP, v2.2 or NHANES schemas, so agents cannot read the answer key (D25). |
| Orchestration | P1: a fixed pipeline (C4 = retrieval, one planning call, up to 3 SQL queries, one answer call). P2: a step loop with step budgets and a forced finish at the last step (D25, D26). | A fixed pipeline makes C3 vs C4 differ in one thing. The P2 loop needs resume after backend failures. |
| Config and prompts | `configs/base.yaml` plus one YAML per condition; versioned prompt files with sha256 recorded per run | Thresholds and parameters live in config, not code. |
| Experiment tracking | One folder per run with config, outputs, metrics; git commit and dirty flag recorded; runs refuse a dirty tree | Every report number traces to a run folder. |
| Storage and sharing | Git for code; Shared Drive (rclone) for the snapshot, corpus, eval sets and run folders | `data/` and `results/` are gitignored. |

## How a request flows (C4, the most complete P1 path)

1. Retrieve the top 5 passages for the question (hybrid, structure chunks).
2. A planning call, given the tables and columns behind those passages, writes up to 3 read-only
   SQL checks (existence, value counts, join matches).
3. Each query runs once against the snapshot; each result becomes a passage `[sql:N]`.
4. The answer call (frozen `answer_v2`) returns JSON: answer, citations, abstain.
5. The run records tokens, latency, tool calls and errors per question.

Cost of the extra data step on the test split: about 2.2x the input tokens and 2.1x the latency of
plain RAG (8,605 vs 3,866 tokens; 13.7 vs 6.5 s; D27).

Dollar cost: every run records the CLI's list-price estimate (`answer_cost_usd_estimate` and
`judge_cost_usd_estimate` in `metrics.json`); on the seat nothing is billed per call. On the
test split (`results/2026-11-27_p1_<condition>_test_r1` to `_r3`), one run's answers cost
$0.95-1.06 for C1, $1.15-12.12 for C2 (47 questions), $0.84-1.75 for C3 and $3.14-4.13 for C4.
Per question in repeats 1 and 2 that is about $0.02 (C1), $0.26 (C2), $0.03 (C3) and $0.075
(C4). Judging costs $0.53-0.66 per run. Repeat 3 is cheaper because more of its input was read
from the prompt cache, which is priced lower: C2 read 1,447,899 of 1,477,641 input tokens from
the cache in repeat 3, against 71,010 of 1,503,747 in repeat 1. Dollar figures therefore
depend on cache hits, so we compare conditions on tokens and latency.

## Proposed deployment (design proposal, not built)

If this were used by a data team rather than run as an experiment:

- **Service:** a small API in front of the pipeline (question in; answer, citations, abstain flag
  and the SQL used out). The abstain flag and every citation are shown to the user, because
  our results show abstaining is the safer failure and C4 answers are less traceable to docs.
- **Model backend:** switch from the seat to the Anthropic API behind the same backend
  interface. The interface already isolates this change (D20), so it should be done for all
  conditions at once, never mid-comparison. Other providers and local models are future work.
- **Index refresh:** rebuild the corpus and indexes when docs change. Store the manifest
  sha256 with every answer. Re-run the dev set after each rebuild (see the monitoring plan).
- **Data access:** keep the database read-only, with the same single-statement and row-cap
  guards. Add a per-user query budget.
- **Data use:** C4's planning step and the P2 agents send query results to the model provider
  as part of the prompt. That is fine for the open-access demo data. Full MIMIC-IV is
  credentialed (D1), so a deployment on it needs a model setup that its data use agreement
  allows; we did not assess which.
- **Human in the loop:** in the multi-agent pipeline a spec the verifier rejects goes back to
  the proposer once. If it is still rejected, or the verifier finds the data can't settle it,
  it becomes `needs_human` and gets a decision card (D25). `verified` specs get no human
  review in this design, and nothing builds a Silver layer: the only output is an approved
  card's preview CSV. A deployment should also require sign-off on verified specs before a
  Silver build, since the verifier's catch rate is measured, not assumed.
- **Scale:** a vector database (or an approximate-nearest-neighbour index) only becomes
  worthwhile if the corpus grows by orders of magnitude. At 1,325 chunks the in-memory search
  is not the bottleneck; model calls are.

## Risks specific to this setup

- One model family generates, judges and (in C4) plans, so shared blind spots are possible. The
  judge was stricter than a human, not more lenient (D22), but validation covers only 30 items.
- The seat has usage limits and occasional start-up failures; the runner stops after repeated
  errors and `--resume` redoes only the failed items (D20, D26).
- Documentation and data can disagree, and C4 can follow misleading data (a stored 5.4e-79 "zero"
  made an equality check match no rows). Data checks need their own review.
