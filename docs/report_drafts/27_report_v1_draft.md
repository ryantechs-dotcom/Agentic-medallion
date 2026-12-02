# Retrieval and Agents for a Medallion Architecture over a Messy System of Record

Ryan Dsouza, Skylar Liu, Jack Light, Nikhil Sharma (confirm spelling and order)
ADSP 32018, NLP and Agentic AI, University of Chicago. December 2026.

> **Compile draft v1 (Jack, offered to Nikhil for task 27; delete this box before submission).**
> Assembled from the section drafts in `docs/report_drafts/`; each source file holds the
> provenance of its numbers. Written here: abstract, introduction, conclusion, references.
> Still open:
> - Section 4 (Problem 2) is a placeholder: task 25 (Nikhil), results wait on tasks 12 and 18.
> - The abstract and conclusion need P2 results and a P2 sentence once they exist.
> - Comparison tables across approaches (task 23) are not included; the P1 table is in section 3.
> - Figures (UMAP, heatmap, deployment diagram) are not embedded yet.
> - The text cites decision-log entries (D10, D20-D27) that live in `docs/DECISIONS.md`; decide
>   whether to keep them, add an appendix, or cite the run folders instead.
> - References need model and library citations (Claude, bge-small-en-v1.5, DuckDB, spaCy, UMAP).
> - Sections 2 and 6 were re-synced with main after PRs #26, #34 and #37 merged (Ryan,
>   2026-12-01). Section 5 comes from PR #32 (still open); re-sync it if that PR changes.

## Abstract

We ask whether retrieving documentation and checking its claims against the data can help build
Bronze, Silver and Gold layers on top of a poorly documented system of record. We use the
MIMIC-IV demo (100 patients), its OMOP conversion and NHANES 2017-2018: 105 tables, 1,335
columns and a 1,270-record documentation corpus. In Problem 1, a model that retrieves
documentation and runs read-only SQL checks answers 0.851 of the 47 answerable test questions
correctly (mean of three repeats), against 0.702 for retrieval alone, 0.766 when handed the right
document whole, and 0.645 closed book. The gain is concentrated in questions where documentation
and data disagree. None of the three conditions run on the 8 unanswerable test questions
(closed book, retrieval, retrieval with SQL checks) hallucinated, though that is too few to
separate them. Problem 2 compares single- and multi-agent schema mapping [results to come]. A
conflict classifier (Problem 3) was scoped out.

## 1. Introduction

Many organisations hold a system of record that is badly structured: overloaded tables, logic that
only makes sense after reading scattered documentation, codes whose meaning changed over time. A
medallion architecture cleans it up in layers. Bronze lands the source unchanged. Silver
standardises, deduplicates and maps codes, in ways any consuming team would accept. Gold adds
business rules that depend on one team's judgment.

Our research question is whether large language models can help build these layers, and
specifically whether **retrieving documentation and then verifying it against the actual data**
works better than documentation alone or the model's own knowledge. Our test bed is one messy
source (MIMIC-IV demo, v1.0), the same patients converted by another team to the OMOP standard
(the reference mapping), and a documentation-heavy survey (NHANES). The documentation and
the data deliberately disagree in places: the OMOP demo was built from MIMIC v1.0, while current
MIMIC documentation describes v2.x.

We study two comparisons. Problem 1 asks whether retrieval, and then data verification, improves
answers to documentation questions. Problem 2 asks whether a multi-agent pipeline that verifies
proposals against the data maps source columns to OMOP better than a single agent. A third
comparison, conflict classification, was scoped out (section 5). Section 2 describes the data,
sections 3 and 4 the two comparisons, section 6 how the system would be run and monitored, and
section 7 concludes.


## 2. Data and exploratory analysis

### Sources

The project uses one deliberately messy source of record (MIMIC-IV), the same patients after an
expert ETL into a standard model (OMOP), and a documentation-heavy survey (NHANES). All data is a
frozen snapshot (v1); nothing in it was edited.

| Source | Version | Role in the project | Tables | Columns | Rows |
|---|---|---|---|---|---|
| MIMIC-IV Clinical Database Demo | v1.0 (`core`, `hosp`, `icu`) | Messy source system; the version the OMOP ETL used | 27 | 311 | 1,307,744 |
| MIMIC-IV Clinical Database Demo | v2.2 (`hosp`, `icu`) | Matches current MIMIC documentation | 32 | 343 | 1,398,600 |
| MIMIC-IV demo in OMOP CDM | v0.9 (CDM 5.3.1) | Mapping ground truth (one ETL team's choices) | 32 | 367 | 467,840 |
| NHANES 2017-2018 (CDC) | cycle suffix `_J` | Survey data with per-file codebooks | 14 | 314 | 111,459 |
| **Total** | | | **105** | **1,335** | **3,285,643** |

*Table 1. Sources in the frozen snapshot.*

Both MIMIC releases and the OMOP demo cover the same 100 patients. The largest table is ICU
`chartevents` (668,862 rows in v2.2). The retrieval corpus built from the documentation holds
1,270 section-level records: 432 from the NHANES codebooks, 405 from the MIMIC documentation and
433 from the OMOP specification (corpus_v1).

### What the data looks like

**The documentation and the data disagree on schema version.** The OMOP demo was built from MIMIC
v1.0, whereas current MIMIC documentation describes v2.x, where `core` is merged into `hosp`. Of
the 27 tables present in both releases, 12 changed columns. For example, `admissions` drops
`ethnicity` and gains `race` and `admit_provider_id`, `d_labitems` drops `loinc_code`, and
`procedureevents` drops five columns. Four tables exist only in v2.2 (`provider`, `omr`,
`caregiver`, `ingredientevents`). We keep this mismatch on purpose as a test case for Problem 1.

**Missing values vary widely by source.** Table 2 shows the share of columns that are fully
populated and fully null (tables with no rows are excluded).

| Schema | Columns | Fully populated | All null |
|---|---|---|---|
| MIMIC v1.0 `core` | 28 | 67.9% | 3.6% |
| MIMIC v1.0 `hosp` | 187 | 45.5% | 1.6% |
| MIMIC v1.0 `icu` | 96 | 83.3% | 4.2% |
| MIMIC v2.2 `hosp` | 229 | 48.9% | 1.3% |
| MIMIC v2.2 `icu` | 113 | 84.1% | 0.0% |
| OMOP v0.9 | 257 | 67.3% | 20.2% |
| NHANES 2017-2018 | 314 | 18.2% | 0.3% |

*Table 2. Column completeness by schema.* In total 64 columns are entirely null, 52 of them in
OMOP, and 10 of the 32 OMOP tables are empty (for example `note`, `cost` and `provider`). The
low NHANES completeness is mostly partial missingness: 46.2% of its columns are 50% to under
100% null, which fits questionnaire skip logic, though we have not verified this per variable.

**NHANES special codes must not be read as values.** In 122 of the 314 NHANES columns, 6,625
cells hold "Refused", "Don't know" or "Unknown" codes (Table 3). The same number can be a real
value in another variable (7 is "Refused" in DIQ010 but "7 or more people" in DMDHHSIZ), so we
take the codes from each variable's own codebook entry, not from the values. "Could not obtain"
is not counted: it only appears in body-measure comment columns, which record why a measurement
is missing (decision D19). The worst case is DID320, where 684 of 885 non-null rows (77.3%)
are a code.

| Code | Meaning | Variables | Cells |
|---|---|---|---|
| 9999 | Don't know | 11 | 2,096 |
| 9 | Don't know | 69 | 1,965 |
| 99999 | Don't know | 19 | 961 |
| 99 | Don't know | 12 | 627 |
| 77 | Refused | 6 | 394 |
| 999 | Don't know | 9 | 363 |
| 55555 | Unknown | 2 | 97 |
| 7 | Refused | 20 | 50 |
| 77777 / 7777 / 777 | Refused | 3 / 6 / 2 | 39 / 30 / 3 |

*Table 3. NHANES refused, don't-know and unknown codes by code.* A variable can carry several
codes, so the Variables column does not sum to 122.

**NHANES zeros are not zeros.** Every value documented as 0 is stored as 5.4e-79 (the SAS
transport encoding of zero, read without rounding), so `WHERE x = 0` finds nothing. It affects
27 of 303 numeric columns and 23,897 cells; in `DMDHHSZA` it hits 6,183 of 9,254 rows (66.8%).
We keep the snapshot as is and treat this as a Silver-layer rule (decision D10).

**Patient identifiers join cleanly.** All 100 `person_source_value` values in OMOP match the MIMIC
`subject_id` values, and none of the 46 MIMIC tables with a `subject_id` holds a patient outside
the 100-patient demo list.

### What the documentation text looks like

**The corpus.** The 1,270 records come from 53 documents: 405 MIMIC sections, 433 OMOP records
(396 field rows and 37 table rows) and 432 NHANES records (319 variables and 113 narrative
sections). The corpus holds 96,163 tokens and 6,546 unique words.

**Record length varies by type.** NHANES variable and OMOP field records are short (median 74
and 48 tokens), but NHANES narratives run up to 2,700 tokens, with 21.2% over 256 and 6.2%
over 512. OMOP table records are similar (27.0% over 256). These are corpus records, not
retrieval units: the retriever splits records over 300 tokens (`max_chunk_tokens`,
`configs/base.yaml`), so the long tail becomes several chunks. Cryptic identifiers are 12.7% of
all tokens (NHANES 13.3%).

**Most frequent phrases are templates, not content.** NHANES variable records are dominated by
field headers ("SAS label", "English text", "value description"), and OMOP field records by
schema attributes ("cdmdatatype integer", "fktablename"). Only NHANES narratives carry topical
phrases ("blood pressure", "sample weights"). Nouns and proper nouns are 43% of tokens in NHANES
variable records, 46% in NHANES narratives and OMOP fields, 40% in OMOP tables and 36% in MIMIC
sections; NHANES variable records are number-heavy (12.4% numerals versus under 4% elsewhere).
Because variable records are mostly template text and codes, dense retrieval alone may match
headers rather than meaning, which is one argument for the hybrid BM25 + dense retriever used in
Problem 1. Entity labels are of little use: NHANES variable records contain 299 DATE, 286 TIME
and 155 LANGUAGE entities, which in code tables are probably numeric ranges and values.

**Refusal codes vary by variable.** 94% of the 319 NHANES variables have a code table and 47%
list a refusal code. Of those 151, 83 use 7 (and 9 for "don't know"); the rest use 77, 777,
7777 or 77777, so a fixed 7/9 rule would miss about 45% of them. This counts codes listed in the
codebooks, whereas Table 3 counts codes that occur in the data (122 columns), so the two figures
answer different questions. It supports reading each variable's own codebook entry in Problem 2.

**Embedding structure (bge-small-en-v1.5, the retriever's model).** In a UMAP projection the
three sources form three clearly separate clusters, so cross-source confusion in retrieval
should be low. Inside NHANES, components form loose bands: the smoking (SMQ_J), diabetes (DIQ_J)
and medical-conditions (MCQ_J) files are visibly separate, the two blood-pressure files (BPX_J,
BPXO_J) lie along one line, and the lab files (cholesterol, triglycerides, HDL, glucose, HbA1c)
overlap one another. A small group at the lower right mixes several components; we have not
inspected it. A source filter should therefore change little for Problem 1, while a component
filter may help inside NHANES.

**Component-to-table similarity is a weak prior.** Cosine similarity between NHANES components
and OMOP tables spans only 0.63 to 0.75. The top pair is demographics with `person` (0.752),
but `drug_exposure` scores 0.74 for the prescription, diabetes, medical-conditions and
demographics files alike, so it is a generic match rather than evidence. For Problem 2 this is a
weak prior on candidate mappings; the agent still has to check each proposed mapping against the
data.

**A label can differ from the question asked.** The lowest label-to-question similarity comes
from the DIQ175 series (0.50 to 0.55 for labels such as "Race" or "Family history" under one
shared question stem, "Why do you think you are at risk for diabetes or prediabetes?"), with
SMQ852U (label "Unit of measure") also near the bottom. For Problem 1 questions about meaning,
a short label alone can mislead, so retrieval needs the question text and answer options. For
Problem 2, a column's name and label may not reflect what respondents were asked.

**The evaluation set.** The 132 questions have 112 answerable and 20 unanswerable items. Their
gold documents cover 35 of the 53 corpus documents. 31 questions are marked guessable (a model
might answer from training knowledge), so closed-book accuracy partly reflects what the model
already knows. 22 questions need the data, because part of the gold answer is not in the
documentation.

### Consequences for the medallion layers

- **Bronze** keeps every table unchanged and records a column profile (type, null count,
  distinct count, special codes) so that later layers can check claims against the data.
- **Silver** rules follow directly from the findings: map the renamed and dropped v1.0 columns,
  round the encoded NHANES zeros, and set refused, don't-know and unknown codes aside before
  computing anything. These are the places where documentation and data disagree, which is what our
  agents must detect.
- **Gold** definitions (for example what counts as "diabetes") depend on one team's judgment and
  are not decided by this profile.

### Limitations

- Only 100 patients, so distribution checks are weak and rare codes may appear once or never.
- The OMOP demo is one ETL team's set of choices, not universal truth; its empty tables and
  all-null columns reflect those choices.
- Completeness counts literal NULLs only. NHANES codes and encoded zeros are reported separately.
- Special codes come from the codebook text of the 2017-2018 cycle; variable names and codes
  change in other cycles.

### Reproducibility

Profile run `2026-11-10_p3_profile` (code commit `980202f`, data snapshot v1, corpus_v1 sha256
`6333aa6e...`), built by `scripts/profile_tables.py` and `notebooks/tabular_eda.ipynb`.

## 3. Problem 1: retrieval for documentation questions

### Question and hypothesis

A data engineer building Bronze/Silver/Gold layers over MIMIC-IV, the OMOP demo and NHANES needs
quick, correct answers about what a column or code means. We ask whether retrieval over the
documentation improves answer quality over a model answering from memory, and whether adding a
read-only data check (SQL on the snapshot) improves it further on questions where the
documentation and the data disagree, at what cost in tokens and latency.

### Evaluation set

132 questions in `eval/questions.csv`, written before any retrieval code and split once into
**77 dev** and **55 test** (the test split was used only for the final runs). Types: lookup (38
dev / 27 test), multihop (13 / 11), conflict (14 / 9) and unanswerable (12 / 8). Sources:
NHANES 52, MIMIC 44, OMOP 19, cross-source 17. Every gold answer cites its document and
section, and data-verifiable ones carry a SQL check. Of the test questions, 47 are answerable
and 8 are not (6 false-premise, 2 out-of-scope). Conflict questions are the novelty claim: the
documentation alone is misleading, most often because current MIMIC docs describe v2.x while
the data is v1.0.

### Approach: four conditions, one model

| Condition | What the model gets |
|---|---|
| C1 closed book | the question only |
| C2 long context | the gold document(s) pasted in whole (an oracle-like upper bound for "read the right page") |
| C3 RAG | top-5 passages from hybrid retrieval (BM25 + dense `bge-small-en-v1.5`, reciprocal rank fusion) over structure-aware chunks |
| C4 RAG + SQL checks | C3's passages, plus the results of up to 3 read-only SELECT queries written by a planning call |

**Held fixed (D20):** `claude-opus-5-5`, effort `high`, the same frozen answer prompt
(`answer_v2`) in every condition, answers returned as JSON with citations and an abstain flag.
There is no temperature setting, so we measure run-to-run noise with 3 repeats of every test
run, all at one clean commit.

**Prompts.** Three versioned prompt files in `src/medrag/generation/prompts/`: `answer_v1/v2`
(answering), `judge_v1` (scoring) and `verify_plan_v1` (C4's SQL planner). `answer_v2` says to
answer from the passages first, allows the model's own knowledge if it says so, and requires
abstaining when nothing supports an answer. It was chosen over a strict "passages only"
prompt on dev: the strict one turned retrieval misses into abstentions (C3 multihop 0.231 vs
0.923), so it would have counted the retriever's failures twice. The cost is that
out-of-scope questions get answered from general knowledge (dev hallucination 0.000 -> 0.167
for C3). We report both as a grounding-policy ablation.

**Design choices we can defend with dev data (D21):**
- *Retriever:* hybrid, BM25 and dense were within one or two questions of each other end to end,
  about the size of run-to-run noise, so we kept hybrid (best recall@1 and MRR).
- *Chunking:* structure-aware chunks (one per NHANES variable, MIMIC table section, OMOP field)
  beat every fixed-size window on recall@5 and MRR (hybrid 0.754 / 0.649 vs at best
  0.723 / 0.592). Fixed 60-word windows cut codebook tables off before the code list; four
  of their five dev losses were NHANES questions like that.
- *C4 is a fixed pipeline, not an agent loop (D23):* so a C3 vs C4 gap can be attributed to one
  thing, access to the data. No retry on failed SQL; that is future work.

**Scoring.** An LLM judge (`judge_v1`, same model as the generator) gives correct / partially
correct / incorrect / abstained. We validated it against 30 hand-labelled dev answers (D22):
agreement 0.50, Cohen's kappa 0.25, and in all 15 disagreements the judge was *stricter* than
the human, mostly because it required the reason in two-part conflict answers. Judged accuracy
is therefore more likely understated than overstated. A sensitivity check, in which the human
accepted the arguments of a same-model reviewer, gives agreement 0.80 and kappa 0.70, but that
figure is biased toward the judge (D22), so we report the frozen 0.50 / 0.25. One annotator
and 30 items is a small check (one item moves agreement 3.3 points).

### Results (test split, 3 repeats)

Answerable accuracy (n = 47), mean (min-max):

| | C1 closed book | C2 long context | C3 RAG | C4 RAG + SQL |
|---|---|---|---|---|
| Accuracy, answerable | 0.645 (0.638-0.660) | 0.766 (0.745-0.787) | 0.702 (0.702-0.702) | **0.851** (0.851-0.851) |
| conflict (n = 9) | 0.370 | 0.556 | 0.333 | 0.704 |
| multihop (n = 11) | 0.485 | 0.485 | 0.364 | 0.697 |
| lookup (n = 27) | 0.802 | 0.951 | 0.963 | 0.963 |
| needs_data = yes (answerable) | 0.359 | 0.256 | 0.231 | 0.641 |
| needs_data = no (answerable) | 0.755 | 0.961 | 0.882 | 0.931 |
| Mean input tokens | 2,017 | 31,652 | 3,866 | 8,605 |
| Mean latency (s) | 7.2 | 6.6 | 6.5 | 13.7 |

Compare conditions on the answerable row only. C2 skips the 8 unanswerable questions by
design, so its overall accuracy covers 47 questions and the others' cover 55 (including 8 that
C1, C3 and C4 all get right). On overall accuracy C3 (0.745) looks close to C2 (0.766); on the
same 47 questions it is clearly behind (0.702 vs 0.766, below C2's whole range).

Findings:
1. **C4 is best** on answerable accuracy, conflict, multihop and needs_data = yes. Its gain
   over C3 comes from the data questions (needs_data = yes 0.231 -> 0.641, conflict 0.333 ->
   0.704, multihop 0.364 -> 0.697). This supports the hypothesis that verifying against the
   data helps where documentation alone misleads.
2. **Retrieval helps over closed book, but does not beat reading the right document.** C3 beats
   C1 (0.702 vs 0.645) and matches C2 on lookup, but trails C2 on doc-only questions (0.882
   vs 0.961, answerable questions only, so every condition is scored on the same questions),
   consistent with top-5 retrieval missing context the full document has. C2 pays about 8x
   C3's input tokens.
3. **Closed book is strong on lookups** (0.802), since many NHANES codes follow conventions
   the model already knows. This is why the `guessable` and `needs_data` breakdowns matter.
4. **Differences are well above repeat noise.** C3 and C4 had range 0 across repeats; C1
   varied by up to 0.022 and C2 by 0.042. Three repeats at one commit measure sampling noise
   only, not sensitivity to prompt or retriever.
5. **Cost:** C4 uses about 2.2x C3's input tokens and 2.1x its latency, because of its
   planning call.

### Faithfulness and hallucination

- **Unanswerable questions (8 on test):** no hallucinations in C1, C3 or C4 in any repeat.
  Eight questions cannot separate the conditions. On dev (12 unanswerable) C3 hallucinated
  on 2 and C4 on 3, so we quote both and do not claim the problem is solved. C4's extra case
  came from its SQL step computing a value for a question the codebook cannot answer.
- **Errors are mostly abstentions, not invented answers.** Confidently wrong answers
  (incorrect share of answerable): C1 0.078, C2 0.014, C3 0.021, C4 0.007. Abstentions: C1
  0.199, C3 0.156, C4 0.064. For documentation work, "the docs don't say" is the safer failure.
- **Citations:** no condition ever cited a passage it was not given. Citing the gold section
  is only a weak proxy for faithfulness.
- **Citation support (Gemini, blind, 80 answers from repeat 1):** C3 31 of 36 fully supported
  (0.861), C4 30 of 44 (0.682), none unsupported. C4 often adds the meaning of a value its SQL
  result shows without citing the codebook, so it is more accurate but less traceable.
- **New failure mode with data (dev):** an answer can follow misleading data. For example, a
  storage artifact (zeros stored as about 5.4e-79) made an equality check match no rows and
  the answer said there were none.
- **Caveat:** the support checker is one model and was not validated against human labels.

### Pros and cons

| | Pros | Cons |
|---|---|---|
| C1 closed book | cheapest and fastest; strong on conventions | no citations; wrong on version-specific facts and data-dependent questions; 0.199 abstained |
| C2 long context | high doc-only accuracy; always cites the gold section | needs the right document known in advance (oracle-like); about 8x tokens; cannot handle unanswerable questions as run |
| C3 RAG | cheap, cited, scales to the whole corpus | top-5 misses context; weakest on conflict (0.333) and data questions |
| C4 RAG + SQL | best accuracy, fewest wrong or abstained answers; uses real data | 2 model calls; answers less traceable to cited docs; can trust misleading data; needs a read-only data connection |

### Limitations

55 test questions (8 unanswerable); one generator model that is also the judge; a judge
validated on 30 dev items by one annotator; the model runs inside Claude Code's harness
through one seat, not a bare API call (D20); C4's SQL planner has no retry; gold answers
reflect the team's reading of the docs (an acceptable-alternative judgment applies).

## 4. Problem 2: schema mapping, single agent versus multi-agent

> **Placeholder for task 25 (Nikhil, with Skylar reviewing).** Not drafted. Inputs on `main`:
> D24 (test tables and data findings), D25 (agent design), D26 (step budgets and resume) in
> `docs/DECISIONS.md`, and `src/medrag_p2/`. D24-D26 are still marked PROPOSED. Results wait on
> the task 12 ground-truth freeze and the task 18 runs. Task 19 (decision cards) belongs here
> once a real card exists (PR #33 has the demo on a mock).


## 5. Problem 3: conflict classification (scoped out)

We planned a third comparison, a classifier that labels a conflict between documentation and
data by type (a fine-tuned DistilBERT against a few-shot LLM), and cut it. It was optional in the
project plan, and with Problem 2 still waiting on its ground-truth freeze, the remaining time
went there. We also had too little to train on: the only labelled conflicts are the 23 Problem 1
conflict questions, of which the 9 test questions must stay out of training.

We kept the design and the evidence. The conflict types (version mismatch, document versus data,
inconsistent documents, data as loaded, data only) and the entered / stored / reported framing
already organise our conflict questions and data findings. The Problem 1 result shows why
conflicts matter: on conflict questions, checking the data raised accuracy from 0.333 (RAG) to
0.704 (RAG with SQL checks), the largest gain of any question type. Conflicts we found while
profiling and mapping include renumbered lab item IDs and dropped procedure codes between MIMIC
releases, procedure dates taken from the wrong column, diagnoses landing in two OMOP tables
(D24), NHANES zeros stored as 5.4e-79 (D10), and refusal codes that are not always 7 and 9.

**Future work.** Generate labelled conflicts by controlled corruption (renamed, repurposed or
mismatched fields), then compare a fine-tuned DistilBERT with a few-shot LLM on macro-F1, a
per-class confusion matrix, cost and latency.

## 6. Model Ops

### What we built

The system answers documentation questions (P1) and proposes column mappings (P2) over three
sources, and can check its answers against the data. It has five parts.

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

### How a request flows (C4, the most complete P1 path)

1. Retrieve the top 5 passages for the question (hybrid, structure chunks).
2. A planning call, given the tables and columns behind those passages, writes up to 3 read-only
   SQL checks (existence, value counts, join matches).
3. Each query runs once against the snapshot; each result becomes a passage `[sql:N]`.
4. The answer call (frozen `answer_v2`) returns JSON: answer, citations, abstain.
5. The run records tokens, latency, tool calls and errors per question.

Cost of the extra data step on the test split: about 2.2x the input tokens and 2.1x the latency of
plain RAG (8,605 vs 3,866 tokens; 13.7 vs 6.5 s; D27).

### Proposed deployment (design proposal, not built)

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
- **Human in the loop:** P2 specs the verifier rejects go to `needs_human` (decision cards);
  nothing is written to a Silver layer without approval.
- **Scale:** a vector database (or an approximate-nearest-neighbour index) only becomes
  worthwhile if the corpus grows by orders of magnitude. At 1,325 chunks the in-memory search
  is not the bottleneck; model calls are.

### Risks specific to this setup

- One model family generates, judges and (in C4) plans, so shared blind spots are possible. The
  judge was stricter than a human, not more lenient (D22), but validation covers only 30 items.
- The seat has usage limits and occasional start-up failures; the runner stops after repeated
  errors and `--resume` redoes only the failed items (D20, D26).
- Documentation and data can disagree, and C4 can follow misleading data (a stored 5.4e-79 "zero"
  made an equality check match no rows). Data checks need their own review.

### Prompt versioning (what we do now)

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
  accuracy to 0.877 but its hallucination rate from 0.000 to 0.167 (D20).

### What to monitor

Signals come from the run folders we already write, so monitoring needs no new instrumentation.
Baselines are the final test-split values (mean over 3 repeats) unless marked dev.

| Signal | Field | Baseline | Proposed alert |
|---|---|---|---|
| Answerable accuracy (canary: dev set only) | `metrics.json` | dev: C3 0.862, C4 0.954 (D23, C3 re-run vs C4). Test, for reference: C3 0.702, C4 0.851 (D27) | a drop of at least 2 questions (the larger of that and the observed repeat range: C1 0.022, C2 0.042, C3/C4 0) on two runs in a row |
| Hallucination rate on unanswerable questions | `metrics.json` | 0.000 on test (n = 8); dev C3 0.167, C4 0.250 (n = 12) | any rise over the dev baseline |
| Confidently wrong answers | verdict mix | incorrect share C3 0.021, C4 0.007 | doubling |
| Abstention on answerable questions | verdict mix | dev: C3 0.046, C4 0.015 (D23 "wrong abstain"). Test, for reference: C3 0.156, C4 0.064 | change in either direction by more than 0.05; a jump means retrieval or the prompt changed |
| Invalid citations (id not given to the model) | run outputs | 0.000 in every repeat | any value above 0 |
| Citation support (second model, blind) | spot check, 80-item sample | C3 0.861, C4 0.682 fully supported; none unsupported | any "no" rating; support below baseline on a refreshed sample |
| Gold-section citation rate | run outputs | C3 0.756, C4 0.727 | informational only (a weak proxy) |
| Retrieval quality | recall@5, MRR on dev | hybrid structure: 0.754, 0.649 (D21) | drop after any corpus or index rebuild |
| C4 SQL errors / queries per question | `tool_calls` | 0 errors in 199 queries on dev (D23) | any sustained error rate; a no-retry planner makes this the first thing to break |
| Cost and latency | `usage`, `latency_s` | tokens C3 3,866, C4 8,605; latency 6.5 s, 13.7 s | more than 25% above baseline |
| Run errors and seat stops | `error`, resume events | 0 error rows in 12 test runs; 1 unexplained stop (C4 test r1, 54/55), finished by `--resume` (D27) | any stop after consecutive errors |
| P2 blocked tool calls | `cost.blocked_tool_calls` | placeholder until #18 runs | any value above 0 is reviewed: the agent tried to read the answer key (D25) |
| P2 tables ending in a warning | `cost.tables_with_warning` | placeholder until #18 runs | rising trend in the count (the field lists table ids; agents running out of steps, D26) |

Rows that list only test values (confidently wrong answers, citation support) have no dev
baseline yet. A dev baseline for them needs one dev run through `scripts/p1_faithfulness.py`;
until then those rows are reference values, not alert baselines.

The unanswerable set is small (8 test, 12 dev), so a single question moves the rate by 8 to 12
points. Treat this signal as an alarm to look at the answers, not as an estimate. The canary
never runs on the test split: test questions are reserved for final runs (project
research-integrity rules), so scheduled checks use the dev set and its baselines.

### Drift: what can change and how we would see it

| Source of drift | How it shows | Check |
|---|---|---|
| Model update behind the same name | accuracy, abstention or verdict mix shifts with no code change | re-run the dev set on a schedule and compare with the baseline; model id, effort and prompt hash are recorded per run |
| Documentation updates (for example MIMIC v2.x text, new NHANES cycle) | retrieval metrics and conflict-question accuracy change | corpus manifest sha256 is stored per run; any change triggers a dev re-run before use |
| Data snapshot changes | SQL results and `needs_data` accuracy change | snapshot version is recorded per run; the snapshot is frozen, so a new version is a deliberate event |
| Doc/data mismatch (the version problem itself) | conflict-question accuracy, C4's use of SQL | keep conflict questions in the dev canary set and track them separately |
| Prompt edits | any of the above | versioning rules above; no unversioned edits |

### Human review

- Sample weekly: low-support or abstained answers, any C4 answer that cites no document, and any
  hallucination alarm.
- Re-validate the judge against fresh hand labels after any judge prompt or model change. The
  current check is 30 dev items, one annotator (agreement 0.50, kappa 0.25, judge stricter in
  all 15 disagreements; D22).
- P2: anything the verifier rejects goes to `needs_human`; nothing is accepted automatically.

### Limits of this plan

It is a design. We did not run it on a schedule or tune the thresholds, and the baselines come
from one commit and three repeats of one model, so they measure sampling noise only. The
citation-support check used one model that was not validated against humans. P2 baselines
remain open until the P2 runs exist.

## 7. Conclusion

In Problem 1, retrieval helped but did not by itself beat reading the right document: RAG
answered 0.702 of answerable test questions correctly, closed book 0.645, and long context 0.766.
Adding read-only SQL checks gave the best result, 0.851, with the largest gains on conflict,
multi-hop and data-dependent questions, at about twice the tokens and latency. Errors were mostly
abstentions, not invented answers, and no condition cited a passage it was not given. The data
checks came with a cost in traceability: their answers were less fully supported by the passages
they cited than plain RAG answers (0.682 against 0.861). The exploratory analysis shows why
verification matters for Silver rules: NHANES refusal codes are not just 7 and 9, NHANES zeros are
stored as 5.4e-79, and the OMOP conversion and current documentation describe different MIMIC
versions.
[Problem 2 findings to come.] We scoped out conflict classification and note it as future work.

**Limitations.** The test set has 55 questions, 8 of them unanswerable. One model generates the
answers, judges them and plans the data checks, and the judge was validated on 30 items by one
annotator. The demo data covers 100 patients, so distribution checks are weak. The OMOP
conversion is one team's choices, not universal truth.

## References

- Johnson, A., Bulgarelli, L., Pollard, T., Celi, L. A., Mark, R., & Horng, S. (2023).
  MIMIC-IV Clinical Database Demo (version 2.2). PhysioNet. https://doi.org/10.13026/dp1f-ex47
- MIMIC-IV Clinical Database Demo (version 1.0). PhysioNet. https://doi.org/10.13026/jwtp-v091
- Kallfelz, M., Tsvetkova, A., Pollard, T., Kwong, M., Lipori, G., Huser, V., Osborn, J., Hao,
  S., & Williams, A. (2021). MIMIC-IV demo data in the OMOP Common Data Model (version 0.9).
  PhysioNet.
- Goldberger, A., et al. (2000). PhysioBank, PhysioToolkit, and PhysioNet. Circulation 101(23).
- Centers for Disease Control and Prevention (CDC), National Center for Health Statistics.
  National Health and Nutrition Examination Survey Data, 2017-2018. Hyattsville, MD.
- MIT-LCP. MIMIC website and documentation. https://github.com/MIT-LCP/mimic-website
- OHDSI. MIMIC-IV to OMOP ETL. https://github.com/OHDSI/MIMIC
- OHDSI. OMOP Common Data Model v5.3. https://github.com/OHDSI/CommonDataModel
- [TODO: model and library citations: Claude Opus 5.5, bge-small-en-v1.5, DuckDB, spaCy, UMAP.]
