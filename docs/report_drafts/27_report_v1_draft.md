# Retrieval and Agents for a Medallion Architecture over a Messy System of Record

Ryan Dsouza, Jack Light, Skylar Liu, Nikhil Sharma
ADSP 32018, NLP and Agentic AI, University of Chicago. December 2026.

## Contents

- [Abstract][abstract]
- [1. Introduction][s1]
- [2. EDA: data and exploratory analysis][s2]
- [3. Model Training & Eval][s3]
  - [3.1 Problem 1: retrieval for documentation questions][s31]
  - [3.2 Problem 2: schema mapping, single agent versus multi-agent][s32]
  - [3.3 Problem 3: conflict classification (scoped out)][s33]
  - [3.4 Comparison across approaches][s34]
- [4. Model Ops][s4]
  - [4.1 Deployment architecture][s41]
  - [4.2 Prompt versioning and monitoring plan][s42]
- [5. Source Code][s5]
- [6. Management][s6]
- [7. Conclusion][s7]
- [References][refs]

[abstract]: #abstract
[s1]: #1-introduction
[s2]: #2-eda-data-and-exploratory-analysis
[s3]: #3-model-training--eval
[s31]: #31-problem-1-retrieval-for-documentation-questions
[s32]: #32-problem-2-schema-mapping-single-agent-versus-multi-agent
[s33]: #33-problem-3-conflict-classification-scoped-out
[s34]: #34-comparison-across-approaches
[s4]: #4-model-ops
[s41]: #41-deployment-architecture
[s42]: #42-prompt-versioning-and-monitoring-plan
[s5]: #5-source-code
[s6]: #6-management
[s7]: #7-conclusion
[refs]: #references


## Abstract

We ask whether retrieving documentation and checking its claims against the data can help build
Bronze, Silver and Gold layers on top of a poorly documented system of record. We use the MIMIC-IV
demo (100 patients), its OMOP conversion and NHANES 2017-2018: 105 tables, 1,335 columns and a
1,270-record documentation corpus. In Problem 1, a model that retrieves documentation and runs
read-only SQL checks (C4) answers 0.851 of the 47 answerable test questions correctly (mean of
three repeats), against 0.702 for retrieval alone (C3), 0.766 when handed the right document whole
(C2), and 0.645 closed book (C1). Paired tests over the 47 questions separate C4 from C3 and C1 but not from C2 (section 3.1). The gain is concentrated in questions that need the data (0.231
to 0.641 against C3), including conflict and multi-hop questions. C4 uses about 2.2x C3's input
tokens, and a second-model check found fewer of its answers fully supported by their citations
(0.682 against 0.861). None of C1, C3 and C4 hallucinated on the 8 unanswerable test questions (C2
is not run on them), though that is too few to separate them; on the 12 unanswerable dev questions
C3 hallucinated on 2 and C4 on 3, so the problem is not solved. In Problem 2, a single agent with
all tools mapped MIMIC columns to OMOP better than a retriever-proposer-verifier pipeline (strict
F1 0.710 against 0.667 on the test split, mean of three repeats; section 3.2) at less than half the
model calls. A conflict classifier (Problem 3) was scoped out (section 3.3).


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
answers to documentation questions. Problem 2 asks whether splitting schema mapping into agents,
with a separate verifier role, maps source columns to OMOP better than a single agent with the same
tools. A third comparison, conflict classification, was scoped out (section 3.3). Section 2
describes the data, sections 3.1 and 3.2 the two comparisons, section 4 how the system would be run
and monitored, sections 5 and 6 the source code and how we ran the project, and section 7
concludes. "Dn" (D1, D2, ...) refers to entry n of our decision log (`docs/DECISIONS.md`), and
"task n" to row n of the project tracker (section 6).

**Related work.** Retrieval-augmented generation conditions a language model on retrieved passages
(Lewis et al., 2020). Our retriever fuses BM25 (Robertson & Zaragoza, 2009) and dense rankings
(Xiao et al., 2023) with reciprocal rank fusion (Cormack et al., 2009). Using a strong model to
judge answers can reach agreement with humans close to the level humans reach with each other
(Zheng et al., 2023); we check our judge against human labels with Cohen's kappa (Cohen, 1960).
Foundation models have also been applied to data-wrangling tasks, including schema matching
(Narayan et al., 2022). The planned Problem 3 classifier would have used DistilBERT (Sanh et al.,
2019).


<!-- Source: docs/report_drafts/26_eda_data_summary.md @ 00f13f1 -->

## 2. EDA: data and exploratory analysis

### 2.1 Sources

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

*Table 1. Sources in the frozen snapshot. The v2.2 row's 32 tables include the demo patient-ID list.*

Both MIMIC releases and the OMOP demo cover the same 100 patients. The largest table is ICU
`chartevents` (668,862 rows in v2.2). The retrieval corpus built from the documentation holds
1,270 section-level records: 432 from the NHANES codebooks, 405 from the MIMIC documentation and
433 from the OMOP specification (corpus_v1).

### 2.2 What the data looks like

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

### 2.3 What the documentation text looks like

**The corpus.** The 1,270 records come from 53 documents: 405 MIMIC sections, 433 OMOP records
(396 field rows and 37 table rows) and 432 NHANES records (319 variables and 113 narrative
sections). The corpus holds 96,163 tokens and 6,546 unique words.

**Record length varies by type.** NHANES variable and OMOP field records are short (median 74
and 48 tokens), but NHANES narratives run up to 2,700 tokens, with 21.2% over 256 and 6.2%
over 512. OMOP table records are similar (27.0% over 256). These are corpus records, not
retrieval units: the retriever splits records over 300 words (`max_chunk_tokens` in `configs/base.yaml`, which counts whitespace-separated words, D18, not the tokens counted here), so the long tail becomes several chunks and the 1,270 records give 1,325 chunks (D21). Cryptic identifiers are 12.7% of
all tokens (NHANES 13.3%).

![Figure 1: length of the corpus records by kind](figures/chunk_length_distributions.png)

*Figure 1. Length of the corpus records by kind, in tokens (words and identifiers): box plots with outliers hidden (left) and cumulative share on a log scale (right). NHANES narratives and OMOP table rows have the long tails. Source: Drive `04_results/p3/2026-12-01_p3_eda_text_rerun/figures/` (same folder for Figures 1 to 7).*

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

![Figure 2: most frequent bigrams by record kind](figures/top_bigrams.png)

*Figure 2. The 15 most frequent two-word phrases for each record kind (lower-cased, English stop words removed, phrases found in at least 2 records; counts are total occurrences in the group). OMOP table rows are not shown. Most NHANES-variable and OMOP-field phrases are template headers ("sas label", "isprimarykey isforeignkey").*

![Figure 3: word clouds by record kind](figures/wordclouds.png)

*Figure 3. Word clouds for the four largest record kinds (English stop words and template words such as "variable", "code" and "value" removed; word size is frequency).*

![Figure 4: part-of-speech shares by record kind](figures/pos_distribution.png)

*Figure 4. Part-of-speech shares (spaCy `en_core_web_md`) in a sample of up to 120 records per kind, first 1,500 characters of each. The ten most common tags are shown, so the bars sum to less than 1. NHANES variable records have the most proper nouns (26.8%) and adverbs (14.4%) and the fewest determiners (2.6%).*

**Refusal codes vary by variable.** 94% of the 319 NHANES variables have a code table and 47%
list a refusal code. Of those 151, 83 use 7 (and 9 for "don't know"); the rest use 77, 777,
7777 or 77777, so a fixed 7/9 rule would miss about 45% of them. This counts codes listed in the
codebooks, whereas Table 3 counts codes that occur in the data (122 columns), so the two figures
answer different questions. It supports reading each variable's own codebook entry when writing cleaning rules. Problem 2 maps MIMIC columns only and excludes NHANES, which has no reference mapping (D16), so this applies to Problem 1 questions and to any future NHANES mapping.

**Embedding structure (bge-small-en-v1.5, the retriever's model).** In a UMAP projection (Figure 5)
the three sources form three clearly separate clusters, so cross-source confusion in retrieval
should be low. Inside NHANES, components form loose bands: the smoking (SMQ_J), diabetes (DIQ_J)
and medical-conditions (MCQ_J) files are visibly separate, the two blood-pressure files (BPX_J,
BPXO_J) lie along one line, and the lab files (cholesterol, triglycerides, HDL, glucose, HbA1c)
overlap one another. A small group at the lower right mixes several components; we have not
inspected it. A source filter should therefore change little for Problem 1, while a component
filter may help inside NHANES.

![Figure 5: UMAP of the corpus records by source, and NHANES records by component](figures/umap_source_component.png)

*Figure 5. UMAP of the documentation corpus records embedded with bge-small-en-v1.5, coloured
by source (left) and, for NHANES only, by component (right). Source: Drive
`04_results/p3/2026-12-01_p3_eda_text_rerun/figures/`.*

**Component-to-table similarity is a weak prior.** Cosine similarity between NHANES components and
OMOP tables (Figure 6) spans only 0.63 to 0.75. The top pair is demographics with `person` (0.752),
but `drug_exposure` scores 0.74 for the prescription, diabetes, medical-conditions and demographics
files alike, so it is a generic match rather than evidence. As a prior for mapping NHANES to OMOP (not part of Problem 2, which excludes NHANES, D16) it is weak: a mapping agent would still have to check each proposed mapping against the data.

![Figure 6: cosine similarity between NHANES components and OMOP tables](figures/similarity_heatmap_component_omop.png)

*Figure 6. Cosine similarity between the centroids of 14 NHANES components and 10 OMOP tables
(bge-small-en-v1.5). Values: `tables/component_vs_omop_table_similarity.csv` in the same Drive
folder as Figure 5.*

**A label can differ from the question asked.** The lowest label-to-question similarity comes
from the DIQ175 series (0.50 to 0.55 for labels such as "Race" or "Family history" under one
shared question stem, "Why do you think you are at risk for diabetes or prediabetes?"), with
SMQ852U (label "Unit of measure") also near the bottom. For Problem 1 questions about meaning,
a short label alone can mislead, so retrieval needs the question text and answer options. The same caution would apply to a future NHANES column-mapping task.

**The evaluation set.** Section 3.1 gives the split and question types. The gold documents of the 132 questions cover 35 of the 53 corpus documents. A question is `guessable` if a model could answer it from training knowledge or naming conventions alone (31 of 132; for example that 7 means "refused"), so closed-book accuracy partly reflects what the model already knows. It is `needs_data` if part of the gold answer is not in the documentation (counts, concept ids, ETL choices; 22 of 132), so only the data can supply it.

![Figure 7: composition of the evaluation set](figures/eval_set_composition.png)

*Figure 7. The 132 evaluation questions by type (lookup 65, multihop 24, conflict 23, unanswerable 20), source (NHANES 52, MIMIC 44, OMOP 19, cross-source 17), split (77 dev, 55 test), `needs_data` (22 yes), `guessable` (31 yes), and question length in tokens by type.*

### 2.4 Inspection of generated outputs

The final test runs produced the answers and mapping specs we inspected: 55 test questions per condition and repeat for Problem 1 (four conditions, three repeats), and mapping specs for 35 test columns for Problem 2 (two designs, three repeats). We looked for what the rubric names: wrong answers, abstentions on questions the manual does answer, hallucinations on questions it does not, and errors that recur. A failure is *stable* if it occurs in every repeat of its condition. The figures of the embeddings are in the previous subsection.

<!-- Source: docs/report_drafts/22_output_inspection.md @ 3c4cc0c (as on main at 8e8a162, merged into this branch at d06d1d3; P1 and P2 failure tables, written by Ryan); numbers from the Drive failure-table folders named in Reproducibility. The source's "Figures" part is covered in 2.3. -->

#### P1 failure table

Shares of the 47 answerable questions (first three rows) and of the 8 unanswerable ones
(hallucination), mean (min–max) over the 3 test repeats. C2 skips unanswerable questions.

| Failure | C1 closed book | C2 long context | C3 RAG | C4 RAG + SQL |
|---|---|---|---|---|
| Incorrect | 0.078 (.064–.085) | 0.014 (.000–.021) | 0.021 (.021–.021) | 0.007 (.000–.021) |
| Partial | 0.078 (.064–.085) | 0.142 (.128–.149) | 0.121 (.106–.128) | 0.078 (.064–.085) |
| Wrong abstain | 0.199 (.170–.213) | 0.078 (.064–.085) | 0.156 (.149–.170) | 0.064 (.064–.064) |
| Hallucination | 0.000 (.000–.000) | n/a | 0.000 (.000–.000) | 0.000 (.000–.000) |
| Stable failures | 15 | 10 | 14 | 6 |
| Failed in any repeat | 19 | 12 | 14 | 8 |

Definitions follow `metrics.json`: wrong abstention is the verdict `abstained` on an answerable
question; hallucination is an unanswerable question not judged correct. The script refuses to
write unless both equal every run's `metrics.json` values; the incorrect row reproduces
`2026-11-27_p1_test_faithfulness/table.md`. A stable failure fails (any kind) in all 3 repeats
of its condition. By-type rows are in `table.md` (b).

**Design choices.** We report the mean over repeats, with the range, as for the main results
(D27): the 3 repeats measure sampling noise, and the mean uses all of them. We illustrate with
stable failures because a question that fails in every repeat is a systematic weakness, not a
sampling accident.

#### P1 failure patterns

1. **The answer needs a count the passages don't give.** C3's stable wrong abstentions say the
   passages lack a count (MI-019, MI-022, MI-027, NH-040, NH-044), and its other failures name
   the right table but miss the figure (CR-007, CR-013, MI-021). Multihop wrong abstention
   falls from 0.212 (C3) to 0.000 (C4). All 6 C4 stable failures are also C3 stable failures.
2. **Two-part golds lose one part.** CR-007 ("misses the required figure of 15 deaths"), CR-009
   and MI-022 stay partially correct even in C4; multihop partial shares are 0.424 (C2, C3) and
   0.303 (C4). D22 found the judge stricter than the hand labels on two-part golds (12 of its
   15 disagreements).
3. **Version mismatch.** CR-015 fails in every repeat of C1, C2 and C3. The judge notes that C3
   builds DEATH "mainly from patients.dod", while the gold uses `admissions.deathtime` because
   the v1.0 source has no dod values. It is not a stable failure in C4, which checks the data.
4. **Correct negatives scored as abstentions.** For MI-029 (stable in all four conditions) the C3
   answer says v1.0 "does not store them anywhere", the gold's conclusion (C4 says the same);
   NH-043 in C4 says DIQ159 is not in the data, the gold's conclusion without its reason. The
   model set its abstain flag, and abstentions are scored by rule without a judge call, so wrong
   abstention partly measures the flag. We have not re-scored them (proposal: say so in the
   report rather than change the scoring after the final runs).
5. **Closed-book codebook details.** C1's lookup incorrect share is 0.136 vs 0.000 for C3 and
   C4; NH-002, NH-025 (DIQ070 instead of DIQ065) and NH-010 (bottom-coded age) are stable.

#### P1 limitations

- One judge model, the same as the generator (D20). On 30 hand-labelled dev answers, agreement
  was 0.50 with Cohen's kappa 0.25 (frozen labels), and in all 15 disagreements the judge was
  the stricter one; after the devil's-advocate review, 0.80 and kappa 0.70 (a sensitivity check
  biased toward the judge, D22).
- Only 8 unanswerable questions: a hallucination share of 0.000 cannot separate conditions.
- C3 and C4 vary little between repeats: all 14 questions C3 ever fails are stable (C4: 6 of
  8), so for them "stable" adds little beyond "failed".
- Rule-scored abstentions (pattern 4) can overstate wrong abstention on "nowhere" questions.

#### P2 output inspection

From `results/2026-12-05_p2_failure_table/` (`table.md`, `failures.csv`), built by
`scripts/p2_failure_table.py` at commit `aaed81e` from the 6 P2 test runs at `dde48b2` (Drive
`04_results/p2/2026-12-05_p2_failure_table/`). Shares are of the scored final specs (all
statuses) or of the 45 gold pairs, mean (min–max) over the 3 repeats. The script refuses to
write unless its recomputed strict precision and recall equal every run's `metrics.json`.

| Outcome | Single agent | Multi-agent |
|---|---|---|
| Strict hit | 0.634 (0.621–0.644) | 0.588 (0.567–0.610) |
| Acceptable alternative | 0.169 (0.152–0.182) | 0.175 (0.167–0.186) |
| Right OMOP table, wrong field | 0.127 (0.091–0.152) | 0.152 (0.138–0.167) |
| Wrong OMOP table | 0.000 (0.000–0.000) | 0.000 (0.000–0.000) |
| Said not mapped (the gold has a target) | 0.058 (0.051–0.073) | 0.062 (0.051–0.069) |
| Mapped a column the gold leaves unmapped | 0.012 (0.000–0.018) | 0.023 (0.000–0.035) |
| Gold pairs missed | 0.193 (0.156–0.222) | 0.230 (0.200–0.244) |
| Stable failures (in every repeat) | 12 | 18 |

**Design choices.** A spec's kind compares its normalised target with the column's gold pairs
and acceptable alternatives, as `medrag_p2.scoring` does, so the hits and misses here add up to
the reported precision and recall. As for P1, we illustrate with stable failures, the ones
that recur in all 3 repeats.

#### P2 failure patterns

1. **No wrong tables.** Neither architecture put a spec in an OMOP table the reference doesn't
   use for that column. The errors are about which field, or whether to map the column at all.
2. **Extra fields derived through a join.** Most right-table, wrong-field specs are `derived`
   (single 17 of 22, multi 21 of 27, summed over the repeats). The largest group maps
   `diagnoses_icd.hadm_id` to the condition dates by joining `admissions` (single 7 specs, multi
   11). The rule is close to what the ETL does (it starts at COALESCE(edregtime, admittime)), but
   the reference credits those dates to the `admissions` columns (P2-047), so they count as wrong.
   The single agent also derives `visit_detail.admitting_source_value` and
   `discharge_to_source_value` from `careunit` in every repeat (with LAG and LEAD over the
   admission's stays), which the ETL doesn't do.
3. **ETL-specific choices the reference itself calls defensible.** Six of the single agent's
   12 stable failures, and 6 of the multi-agent pipeline's 18, are on four columns where the
   OHDSI ETL made one particular choice. Both architectures:
   - take `dose_unit_rx` for `drug_exposure.dose_unit_source_value`, where the ETL uses
     `form_unit_disp` (the reference note on P2-066 calls the agents' choice "defensible");
   - call `pharmacy_id` not mapped, although the ETL joins on it to build `drug_source_value`
     (P2-054: "arguable");
   - map `procedures_icd.chartdate`, which the ETL ignores (D24; P2-076 calls mapping it to
     `procedure_date` "defensible").

   The frozen reference lists two of these choices as acceptable alternatives (`dose_unit_rx`
   to `dose_unit_source_value`, P2-066; `chartdate` to `procedure_date` and
   `procedure_datetime`, P2-076), so they count only against the strict scores. The other two
   (`form_unit_disp` and `pharmacy_id` said not mapped) have no alternative and count against
   both the strict and the lenient scores. We leave the reference unchanged (D24) and report
   them as a limit of scoring against one ETL.
4. **Domain routing.** Both architectures miss `diagnoses_icd.icd_code` to
   `observation.observation_source_value` in every repeat. They send every diagnosis code to
   `condition_occurrence`, while the ETL routes each code by its concept's domain (P2-049, D24).
   This is part of why `diagnoses_icd` has the lowest F1 of the four tables.
5. **Identifier keys.** The single agent builds `visit_detail_id` from `transfers.transfer_id`
   in every repeat, where the reference puts a concatenated key in `visit_detail_source_value`
   and generates the ID. The multi-agent pipeline misses that pair in every repeat.
6. **What the verifier flags.** The multi-agent pipeline left 0.224 (0.083–0.375) of its wrong
   final specs `needs_human`, and 0.118 (0.114–0.128) of its right ones. Wrong specs are
   flagged at about twice the rate of right ones, but most of them pass as `verified`, so a
   decision card shows the reviewer a mix of right and wrong specs. These shares are on the
   verifier's final specs; the report's section 3.2 and conclusion give the first-round figures
   (`verifier_catch_rate` 0.248 (0.154–0.375) of the proposer's wrong first-round specs rejected
   or sent to a human, `verifier_false_alarm_rate` 0.132 (0.114–0.170) of its right ones, from
   `results/2026-12-05_p2_test_summary/`), so the two pairs measure different things.

#### P2 limitations

- One reference ETL. Patterns 2, 3 and 5 are at least partly disagreements with that ETL's
  choices, not mapping mistakes (D24's "one ETL team's choices").
- 35 test columns and 45 gold pairs, so a single recurring miss moves a share by about 0.02.
- Cleaning-rule correctness and concept values are not scored (D25), so a spec with the right
  target and a wrong rule counts as a hit.
- Spec kinds use the target alone. A spec with the right target for the wrong reason is a hit.

**Diversity and bias.** Outputs vary little between repeats (C3's answerable accuracy has range
0, and all 14 questions C3 ever fails are stable), so three repeats show little sampling
diversity. The judge is the same model as the generator, which risks favouring its own answers;
against 30 hand labels it was stricter than the human, not more lenient (D22). The evaluation
set leans toward NHANES (52 of 132 questions), and Problem 2 is scored against one ETL team's
choices, so both results partly reflect those sources.

### 2.5 Consequences for the medallion layers

- **Bronze** keeps every table unchanged and records a column profile (type, null count,
  distinct count, special codes) so that later layers can check claims against the data.
- **Silver** rules follow directly from the findings: map the renamed and dropped v1.0 columns,
  round the encoded NHANES zeros, and set refused, don't-know and unknown codes aside before
  computing anything. These are the places where documentation and data disagree, which is what our
  agents must detect.
- **Gold** definitions (for example what counts as "diabetes") depend on one team's judgment and
  are not decided by this profile.

### 2.6 Limitations

- Only 100 patients, so distribution checks are weak and rare codes may appear once or never.
- The OMOP demo is one ETL team's set of choices, not universal truth; its empty tables and
  all-null columns reflect those choices.
- Completeness counts literal NULLs only. NHANES codes and encoded zeros are reported separately.
- Special codes come from the codebook text of the 2017-2018 cycle; variable names and codes
  change in other cycles.

### 2.7 Reproducibility

Tabular numbers: profile run `2026-11-10_p3_profile` (code commit `980202f`, data snapshot v1, corpus_v1 sha256 `6333aa6e...`), built by `scripts/profile_tables.py` and `notebooks/tabular_eda.ipynb`.

Text and embedding numbers: `notebooks/text_eda.ipynb`, re-run unchanged at notebook commit `a777cdc` (later commits changed only its explanatory text), with the corpus above, `eval/qa_eval.jsonl`, `BAAI/bge-small-en-v1.5`, spaCy `en_core_web_md` and seed 42. Outputs: Drive `04_results/p3/2026-12-01_p3_eda_text_rerun/` (tables, figures, executed notebook and `config.json`).

Output inspection: `scripts/p1_failure_table.py` (Drive `04_results/p1/2026-12-02_p1_failure_table/`) and `scripts/p2_failure_table.py` (Drive `04_results/p2/2026-12-05_p2_failure_table/`).


## 3. Model Training & Eval

Problem 1 (section 3.1) and Problem 2 (section 3.2) are the two comparisons. Problem 3
(section 3.3) was planned and scoped out (D28). Section 3.4 compares the approaches.


<!-- Source: docs/report_drafts/24_p1_report_section.md @ 00f13f1 -->

### 3.1 Problem 1: retrieval for documentation questions

#### Question and hypothesis

A data engineer building Bronze/Silver/Gold layers over MIMIC-IV, the OMOP demo and NHANES needs
quick, correct answers about what a column or code means. We ask whether retrieval over the
documentation improves answer quality over a model answering from memory, and whether adding a
read-only data check (SQL on the snapshot) improves it further on questions where the
documentation and the data disagree, at what cost in tokens and latency.

#### Evaluation set

132 questions in `eval/questions.csv`, written before any retrieval code and split once into
**77 dev** and **55 test** (the test split was used only for the final runs). Types: lookup (38
dev / 27 test), multihop (13 / 11), conflict (14 / 9) and unanswerable (12 / 8). Sources:
NHANES 52, MIMIC 44, OMOP 19, cross-source 17. Every gold answer cites its document and
section, and data-verifiable ones carry a SQL check. Of the test questions, 47 are answerable and 8 are not (6 false-premise, 2 out-of-scope). `needs_data` and `guessable` are defined in section 2. Conflict questions are the novelty claim: the
documentation alone is misleading, most often because current MIMIC docs describe v2.x while
the data is v1.0.

#### Approach: four conditions, one model

| Condition | What the model gets |
|---|---|
| C1 closed book | the question only |
| C2 long context | the gold document(s) pasted in whole (a right-document reference: the model is handed the gold page, which a real user would not have) |
| C3 RAG | top-5 passages from hybrid retrieval (BM25 + dense `bge-small-en-v1.5`, reciprocal rank fusion) over structure-aware chunks |
| C4 RAG + SQL checks | C3's passages, plus the results of up to 3 read-only SELECT queries written by a planning call |

**Held fixed (D20):** `claude-opus-5-5`, effort `high`, the same frozen answer prompt
(`answer_v2`) in every condition, answers returned as JSON with citations and an abstain flag.
There is no temperature setting, so we measure run-to-run noise with 3 repeats of every test
run, all at one clean commit.

**Prompts.** Four versioned prompt files in `src/medrag/generation/prompts/`: `answer_v1/v2`
(answering), `judge_v1` (scoring) and `verify_plan_v1` (C4's SQL planner). `answer_v2` says to
answer from the passages first, allows the model's own knowledge if it says so, and requires
abstaining when nothing supports an answer. It was chosen over a strict "passages only"
prompt on dev: the strict one turned retrieval misses into abstentions (C3 multihop 0.231 vs
0.923), so it would have counted the retriever's failures twice. The cost is that
out-of-scope questions get answered from general knowledge (dev hallucination 0.000 -> 0.167
for C3). Dev results of the two prompts (one run each, D20). In every row, accuracy and wrong
abstention are on the 65 answerable dev questions and hallucination on the 12 unanswerable ones;
C2 has no hallucination figure because it skips the unanswerable questions:

| Run | Accuracy (answerable) | Wrong abstain | Hallucination (unanswerable) |
|---|---|---|---|
| C1 closed book, `answer_v1` | 0.862 | 0.077 | 0.167 |
| C1 closed book, `answer_v2` | 0.862 | 0.062 | 0.167 |
| C2 long context, `answer_v1` | 0.785 | 0.169 | n/a |
| C2 long context, `answer_v2` | 0.892 | 0.031 | n/a |
| C3 RAG, `answer_v1` | 0.631 | 0.231 | 0.000 |
| C3 RAG, `answer_v2` | 0.877 | 0.031 | 0.167 |

*Wrong abstain = answerable questions the model declined. C1 was re-run with `answer_v2` so that every condition uses identical prompt text.*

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

#### Results (test split, 3 repeats)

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

![Figure 8: P1 answerable accuracy by condition and by question type](figures/p1_answerable_accuracy.png)

*Figure 8. Answerable accuracy on the test split, mean of 3 repeats. Left: all 47 answerable questions, with the min-max range over repeats as a black line. Right: by question type. Colours are the same in both panels. Drawn by `scripts/p1_accuracy_figure.py` from Drive `04_results/p1/2026-11-27_p1_test_summary/summary.json`, the same 12 runs as `2026-12-01_p1_test_summary` (section 3.4), which regenerates this summary at the same commit and adds the needs_data rows.*

Compare conditions on the answerable row only. C2 skips the 8 unanswerable questions by design, so its overall accuracy covers 47 questions and the others' cover 55 (including 8 that C1, C3 and C4 all get right). On overall accuracy C3 (0.745) looks close to C2 (0.766); on the same 47 questions C3 is about 3 questions behind (0.702 vs 0.766, which is 33 against 36 of 47).

The three repeats re-ask the same 47 questions, so they measure run-to-run noise, not how far a gap could move with different questions. Table 4 compares the conditions pairwise instead, with a paired bootstrap interval over questions and a sign test on the questions where two conditions differ.

| A vs B | Difference | 95% interval | A better / B better / tied | Sign test p |
|---|---|---|---|---|
| C4 vs C1 | +0.206 | +0.092 to +0.333 | 13 / 2 / 32 | 0.007 |
| C4 vs C3 | +0.149 | +0.057 to +0.255 | 8 / 1 / 38 | 0.039 |
| C4 vs C2 | +0.085 | -0.014 to +0.191 | 7 / 3 / 37 | 0.344 |
| C2 vs C1 | +0.121 | +0.014 to +0.241 | 8 / 4 / 35 | 0.388 |
| C3 vs C1 | +0.057 | -0.028 to +0.156 | 5 / 3 / 39 | 0.727 |
| C3 vs C2 | -0.064 | -0.142 to +0.000 | 1 / 4 / 42 | 0.375 |

*Table 4. Paired comparisons of answerable accuracy (question score = share of its 3 repeats judged correct). Source: `scripts/p1_paired_tests.py`; Drive `04_results/p1/2026-12-05_p1_paired_tests/`. An interval that includes 0 means this test set cannot separate the two conditions.*

We tested six pairs. With a Bonferroni adjustment for 6 comparisons (99.17% intervals from the same 10,000 resamples, seed 0), C4 vs C3 (+0.028 to +0.305) and C4 vs C1 (+0.057 to +0.376) still exclude 0, while C2 vs C1 no longer does (-0.014 to +0.279). The adjusted intervals for all six pairs are in Drive `04_results/p1/2026-12-05_p1_paired_tests_bonferroni/` (`table.md`, `summary.json`), written by the same script (`scripts/p1_paired_tests.py`), whose 95% intervals there equal Table 4's.

Findings:
1. **C4 scores highest** on answerable accuracy, conflict, multihop and needs_data = yes. Its gain over C3 (+0.149, interval +0.057 to +0.255; better on 8 questions, worse on 1) comes from the data questions (needs_data = yes 0.231 -> 0.641, conflict 0.333 -> 0.704, multihop 0.364 -> 0.697). Against closed book the gain is +0.206 (interval +0.092 to +0.333). Against long context it is +0.085 and the interval includes 0, so this test set cannot separate C4 from the right-document reference. The results support the hypothesis that verifying against the data helps where documentation alone misleads.
2. **Retrieval alone is not clearly better than closed book, and is a little behind reading the right document.** C3 is 0.057 above C1 (interval -0.028 to +0.156) and 0.064 below C2 (interval -0.142 to +0.000; better on 1 question, worse on 4). With 47 questions neither gap is separable from chance. C3 matches C2 on lookup (0.963 vs 0.951) but trails it on doc-only questions (0.882 vs 0.961, answerable questions only, so every condition is scored on the same questions), consistent with top-5 retrieval missing context the full document has. C2 pays about 8x C3's input tokens.
3. **Closed book is strong on lookups** (0.802), since many NHANES codes follow conventions
   the model already knows. This is why the `guessable` and `needs_data` breakdowns matter.
4. **Repeat noise is small, but it is not the whole uncertainty.** On answerable accuracy, C3 and C4 had range 0 across repeats, C1 varied by up to 0.022 and C2 by 0.042. Per-type figures vary more (C4 conflict 0.667 to 0.778, C1 conflict 0.333 to 0.444), and one conflict question is worth 0.111, so the per-type differences in Figure 8 are suggestive, not tested. Three repeats at one commit measure sampling noise only, not sensitivity to prompt or retriever; Table 4 addresses the sampling of questions.
5. **Cost:** C4 uses about 2.2x C3's input tokens and 2.1x its latency, because of its
   planning call.

#### Faithfulness and hallucination

- **Unanswerable questions (8 on test):** no hallucinations in C1, C3 or C4 in any repeat.
  Eight questions cannot separate the conditions. On dev (12 unanswerable) C3 hallucinated
  on 2 and C4 on 3, so we quote both and do not claim the problem is solved. C4's extra case
  came from its SQL step computing a value for a question the codebook cannot answer.
- **Errors are mostly abstentions, not invented answers.** Confidently wrong answers
  (incorrect share of answerable): C1 0.078, C2 0.014, C3 0.021, C4 0.007. Abstentions: C1
  0.199, C3 0.156, C4 0.064. For documentation work, "the docs don't say" is the safer failure.
- **Citations:** no condition ever cited a passage it was not given. Citing the gold section
  is only a weak proxy for faithfulness.
- **Citation support (Gemini 4 Hydrogen, blind, 80 answers from repeat 1):** C3 31 of 36 fully
  supported (0.861), C4 30 of 44 (0.682), none unsupported. C4 often adds the meaning of a value
  its SQL result shows without citing the codebook, so it is more accurate but less traceable.
- **New failure mode with data (dev):** an answer can follow misleading data. For example, a
  storage artifact (zeros stored as about 5.4e-79) made an equality check match no rows and
  the answer said there were none.
- **Caveat:** the support checker is one model and was not validated against human labels.

#### Pros and cons

| | Pros | Cons |
|---|---|---|
| C1 closed book | cheapest and fastest; strong on conventions | no citations; wrong on version-specific facts and data-dependent questions; 0.199 abstained |
| C2 long context | high doc-only accuracy; always cites the gold section | needs the right document known in advance (oracle-like); about 8x tokens; cannot handle unanswerable questions as run |
| C3 RAG | cheap, cited, scales to the whole corpus | top-5 misses context; weakest on conflict (0.333) and data questions |
| C4 RAG + SQL | highest accuracy, fewest wrong or abstained answers; uses real data | 2 model calls; answers less traceable to cited docs; can trust misleading data; needs a read-only data connection |

#### Limitations

55 test questions (8 unanswerable); one generator model that is also the judge; a judge
validated on 30 dev items by one annotator; the model runs inside Claude Code's harness on one team member's Claude subscription login (a "seat"; we had no API credits), not through a bare API call (D20); C4's SQL planner has no retry; gold answers
reflect the team's reading of the docs (an acceptable-alternative judgment applies).


<!-- Source: docs/report_drafts/25_p2_report_section.md @ this branch (design, task 29 fixes and the P2 test results; the decision-card paragraph here adds the #49 card results) -->

### 3.2 Problem 2: schema mapping, single agent versus multi-agent

#### Question

To build a Silver layer, a data engineer decides for each column of a messy source table where
its values go in the target model and how they are transformed. We ask whether a multi-agent
pipeline, in which a separate verifier checks each proposed mapping against the data, maps
MIMIC-IV source columns to the OMOP Common Data Model better than a single agent with the same
tools, and at what cost in model calls, tool calls, tokens and latency. The multi-agent
pipeline is the champion and the single agent the challenger (`src/medrag_p2/CLAUDE.md`).

#### Data and reference mapping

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

#### Two architectures, one step loop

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

#### Prompts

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

#### Tools and guards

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

#### Step budgets and the forced finish (D26)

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

#### Spec format (docs/contracts.md section 7)

Each agent writes one JSON object per (source column, proposed target) to `outputs.jsonl`:
`spec_id`, the source schema, table and column, `target_table` and `target_field` (null for
`not_mapped`), `mapping_type` (`direct`, `transform`, `concept_lookup`, `derived`,
`not_mapped`), `target_type`, `transform_rule`, `evidence` (documentation sections and/or SQL
results), `confidence` (0 to 1), `status` (`proposed`, `verified`, `rejected`, `needs_human`)
and `agent`. The field names match the reference mapping, so scoring is a join on (source
table, source column, target table, target field). Every spec is validated with
`medrag.contracts.validate(spec, "p2_spec")`.

#### Scoring (`src/medrag_p2/scoring.py`)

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

#### Human in the loop: decision cards (task 19, PRs #33 and #49)

Specs that end as `needs_human` become decision cards. A card shows the question, the
proposer's first and final spec, the verifier's verdicts, the documentation and data evidence,
the impact of the default rule on the Bronze column, and the options. Approving applies the rule
through the read-only connection, either a value mapping or a single SQL expression over the
source table's own columns (checked against an allowlist), writes a preview of the changed rows
and logs the decision; rejecting leaves the column unmapped. A rule that cannot run is refused
rather than approved. A labelled mock (`patients.gender`) lets the flow be shown without a run.

We ran the cards on the three multi-agent test runs. They left 26 `needs_human` specs in total,
of which 4 carry a rule the tool can run; the rest carry prose or multi-table rules and must be
edited down or rejected. On a real card, `prescriptions.stoptime` (run `2026-12-05_p2_multi_test_r1`),
the verifier found that 755 of 18,154 prescriptions end before they start, which the proposed
rule would have left in place. Most of those are small: 96% are off by less than a day (median
1 hour), but 30 are off by a day or more, so the gap is not all noise. The reviewer approved an
edited rule that sets the end time to the start time for those rows and for the 14 rows with no
end (769 rows changed). The OMOP specification says to infer a missing end date from the start date and duration;
setting the end to the start is the zero-duration case. The raw stop times stay in Bronze and in the preview file, so the change is
traceable, but the rule assumes the start time is the reliable one. The decision log and
preview are on the Drive in `04_results/p2/2026-12-05_p2_decision_card/`.

#### Design trade-offs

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

#### Limitations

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

#### Results (test split)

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

#### Pros and cons

| | Pros | Cons |
|---|---|---|
| Single agent | higher strict F1 (0.710) and lenient F1 (0.837); 0.715 of specs have valid evidence; 35.3 model calls and $2.79 per run | no independent check: every spec stays `proposed`, so nothing is routed to a human |
| Multi-agent | a separate verifier checks specs against the data and sends 8.7 per run to `needs_human` decision cards; slightly higher `mapping_type_accuracy` (0.913) | lower strict F1 (0.667); the verifier caught 0.248 of wrong first-round specs and flagged 0.132 of right ones; 0.254 valid evidence (the proposer has no tools); 84.3 model calls, $6.32 and 1,005 s per run |

#### Status

D24, D25, D26, D29 and D30 are DECIDED. The dev runs
(`results/2026-12-05_p2_{single,multi}_dev_r1`) were used only to check timing and warnings
before the test runs (D25, D26); no setting changed after them.


<!-- Source: docs/report_drafts/31_p3_scoped_out.md @ 00f13f1 -->

### 3.3 Problem 3: conflict classification (scoped out)

We planned a third comparison, a classifier that labels a conflict between documentation and data
by type (a fine-tuned DistilBERT against a few-shot LLM), and cut it. It was optional in the
project plan, and when we cut it on Dec 2 the Problem 2 reference mapping had not yet been frozen
(it was frozen on Dec 3, D24), so the remaining time went there. We also had too little to train on: the only labelled conflicts are the 23 Problem 1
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


### 3.4 Comparison across approaches

One table per problem, on the test split: mean (min-max) over three repeats. Both tables and
Figure 9 are generated by `scripts/comparison_tables.py` from the two test summaries
(`2026-12-01_p1_test_summary`, `2026-12-05_p2_test_summary`). Output: Drive
`04_results/p1/2026-12-05_p1_p2_comparison/` (`table.md`, `comparison.png`, and `summary.json`
with the sha256 of both inputs).

**Problem 1: accuracy on the 47 answerable questions**

| Condition | Accuracy | Mean input tokens | Mean latency (s) |
|---|---|---|---|
| C1 closed book | 0.645 (0.638–0.660) | 2,017 (1,996–2,054), n=55 | 7.2 (7.1–7.3), n=55 |
| C2 long context | 0.766 (0.745–0.787) | 31,652 (31,439–31,995), n=47 | 6.6 (6.5–6.8), n=47 |
| C3 RAG | 0.702 (0.702–0.702) | 3,866 (3,735–3,976), n=55 | 6.5 (6.5–6.7), n=55 |
| C4 RAG + SQL checks | 0.851 (0.851–0.851) | 8,605 (8,533–8,707), n=55 | 13.7 (13.5–13.9), n=55 |

**Problem 2: mapping the 35 test columns (cost per run)**

| Architecture | Strict F1 | Lenient F1 | Model calls | Latency (s) | Cost estimate (USD) |
|---|---|---|---|---|---|
| Single agent | 0.710 (0.699–0.731) | 0.837 (0.828–0.842) | 35.3 (33–37) | 560.376 (521.266–612.289) | 2.793 (2.582–2.992) |
| Multi-agent | 0.667 (0.648–0.692) | 0.808 (0.785–0.840) | 84.3 (80–91) | 1004.951 (905.600–1168.613) | 6.316 (5.859–6.763) |

![Figure 9: quality against cost for each approach, Problem 1 and Problem 2](figures/comparison.png)

*Figure 9. Quality against cost on the test split, mean of 3 repeats, with the min-max range over
repeats as thin lines (often shorter than the marker). Left: Problem 1 answerable accuracy
(n = 47) against mean input tokens per question, on a log scale (C2's tokens cover its 47
answerable questions, the others' all 55). Right: Problem 2 strict F1 against the estimated
cost of one run over the 35 test columns. The panels have separate axes; the colours of C1-C4
match Figure 8. Drawn by `scripts/comparison_tables.py` (source above).*

In Problem 1, checking answers against the data (C4) gave the largest gain over retrieval
alone. In Problem 2 both architectures can query the data, and splitting the work into a
retriever, a proposer and a verifier did not beat one agent with all three tools: it scored
lower on strict F1 at more than twice the model calls. So data access helped where it was the
difference (P1); an extra checking agent on top of it did not (P2).


## 4. Model Ops

<!-- Source: docs/report_drafts/20_modelops_deployment.md @ this branch (00f13f1 + task 29 fixes) -->

### 4.1 Deployment architecture

#### What we built

The system answers documentation questions (P1) and proposes column mappings (P2) over three
sources, and can check its answers against the data. Both P2 pipelines ran on the
P2 test split (section 3.2). It has five parts.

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
| Orchestration | P1: a fixed pipeline (C4 = retrieval, one planning call, up to 3 SQL queries, one answer call). P2: a step loop with step budgets and a forced finish at the last step (D25, D26). Planning: C4's planning call (`verify_plan_v1`) chooses up to 3 SQL checks; in P2 the agent chooses its next tool call at every step, and the multi-agent order (retriever -> proposer -> verifier) is fixed. Memory: short-term only. Each call is stateless and is sent the whole transcript of its table's run; nothing carries over between tables or runs. | A fixed pipeline makes C3 vs C4 differ in one thing. The P2 loop needs resume after backend failures. |
| Config and prompts | `configs/base.yaml` plus one YAML per condition; versioned prompt files with sha256 recorded per run | Thresholds and parameters live in config, not code. |
| Experiment tracking | One folder per run with config, outputs, metrics; git commit and dirty flag recorded; runs refuse a dirty tree | Every report number traces to a run folder. |
| Storage and sharing | Git for code; Shared Drive (rclone) for the snapshot, corpus, eval sets and run folders | `data/` and `results/` are gitignored. |

#### How a request flows (C4, the most complete P1 path)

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

#### Proposed deployment (design proposal, not built)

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

#### Risks specific to this setup

- One model family generates, judges and (in C4) plans, so shared blind spots are possible. The
  judge was stricter than a human, not more lenient (D22), but validation covers only 30 items.
- The seat has usage limits and occasional start-up failures; the runner stops after repeated
  errors and `--resume` redoes only the failed items (D20, D26).
- Documentation and data can disagree, and C4 can follow misleading data (a stored 5.4e-79 "zero"
  made an equality check match no rows). Data checks need their own review.


<!-- Source: docs/report_drafts/21_modelops_monitoring.md @ this branch (00f13f1 + task 29 fixes) -->

### 4.2 Prompt versioning and monitoring plan

#### Prompt versioning (what we do now)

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

#### What to monitor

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

#### Drift: what can change and how we would see it

| Source of drift | How it shows | Check |
|---|---|---|
| Model update behind the same name | accuracy, abstention or verdict mix shifts with no code change | re-run the dev set on a schedule and compare with the baseline; model id, effort and prompt hash are recorded per run |
| Documentation updates (for example MIMIC v2.x text, new NHANES cycle) | retrieval metrics and conflict-question accuracy change | corpus manifest sha256 is stored per run; any change triggers a dev re-run before use |
| Data snapshot changes | SQL results and `needs_data` accuracy change | snapshot version is recorded per run; the snapshot is frozen, so a new version is a deliberate event |
| Doc/data mismatch (the version problem itself) | conflict-question accuracy, C4's use of SQL | keep conflict questions in the dev canary set and track them separately |
| Prompt edits | any of the above | versioning rules above; no unversioned edits |

#### Model updates and fine-tuning

We do not fine-tune. The model runs through a Claude seat with no fine-tuning access (D20), and
our labelled data (132 questions, 78 reference-mapping rows) is too small to train on without
touching the test split. A model update is treated like a prompt change: record the new model
id, re-run the dev set against the baselines above, and re-run every condition before comparing,
never switching mid-comparison (section 4.1). If labelled data grows, the first candidate is the
retriever's embedding model, fine-tuned on question-to-gold-section pairs from dev questions and
reviewed answers and checked on dev recall@5 and MRR (baseline 0.754 / 0.649, D21). The second
is the conflict classifier of section 3.3, trained on approved decision cards and generated
conflicts.

#### Human review

- Sample weekly: low-support or abstained answers, any C4 answer that cites no document, and any
  hallucination alarm.
- Re-validate the judge against fresh hand labels after any judge prompt or model change. The
  current check is 30 dev items, one annotator (agreement 0.50, kappa 0.25, judge stricter in
  all 15 disagreements; D22).
- P2: a spec the verifier rejects goes back to the proposer once, and to `needs_human` if it
  is still rejected or the data can't settle it (D25). `verified` specs get no human review in
  this design, so review every `needs_human` card and a sample of `verified` specs.
- **Feedback loop.** Reviewed failures and approved or rejected decision cards feed the *next*
  version of the evaluation set and reference mapping, not edits to the current one: a new dev
  question or acceptable alternative is added under a new version with a decision-log entry, and
  test gold answers are never changed to match outputs. Approved card rules are logged with their
  preview so a later Silver build can reuse them. A store that reuses past decisions
  automatically was planned and not built.

#### Limits of this plan

It is a design. We did not run it on a schedule or tune the thresholds, and the baselines come
from one commit and three repeats of one model, so they measure sampling noise only. The
citation-support check used one model that was not validated against humans. The P2
baselines come from the three test runs of each architecture (`2026-12-05_p2_test_summary`).


## 5. Source Code

The code is one Python 3.11 repository, installed with `pip install -e ".[dev,dense]"`
(`README.md`). Each problem keeps its code, prompts, evaluation files and run folders in its
own place (`docs/contracts.md` section 1).

- `src/medrag/`: Problem 1 and the shared parts: corpus building, retrieval, the read-only SQL
  and column-profile tools, generation (backend and prompts) and evaluation (runner, judge).
- `src/medrag_p2/`: Problem 2 agents, tool guard, scoring, runner and prompts (D15).
- `src/medrag_p3/`: the Bronze column profiler used by the EDA.
- `configs/`: `base.yaml` plus one YAML per condition (`p2.yaml` for Problem 2), so parameters
  live in config, not code.
- `scripts/`: snapshot ingestion and verification, corpus build, Problem 1 runs, judging,
  results tables, table profiling and Drive sync.
- `tests/`: pytest, with no API key or network needed. CI runs pytest and a PEP 8 check
  (99-character lines) on every pull request.
- `docs/`: the decision log (`DECISIONS.md`, cited as D1, D2, ...), the shared formats
  (`contracts.md`) and the data sources with their citations (`sources.md`).
- `notebooks/`: the tabular and text EDA notebooks and the Colab setup.
  `src/medrag_p2/decision_card.py` builds the human-review cards for `needs_human` specs
  (section 3.2).

**Reproducing.** The README sections "Running Problem 1", "Running Problem 2" and "Exploration
(EDA)" give the commands for every run, results table and notebook.

The data snapshot (`data/`) and the run folders (`results/`) are gitignored and shared on the team
Drive. Graders can open the run folders, with a UChicago account, in its `04_results/` folder, one
subfolder per problem (<https://drive.google.com/drive/folders/1egxC-GFYgNDuWBEk0S_UsKNvC_SaG8rm>).
Every run folder holds its config, outputs and metrics, with the git commit and prompt hashes
(`docs/contracts.md` section 9), so the numbers in this report trace to a run folder or a decision
entry.

- **Repository:** https://github.com/ryantechs-dotcom/Agentic-medallion (public). The submitted
  version is the tag `submission` on `main`.
- **Commits behind the numbers:** the Problem 1 test runs ran at commit `0b80f1e` with a clean
  tree (D23, D27), the Problem 2 test runs at `dde48b2` with a clean tree (section 3.2, D29),
  and the EDA profile run at `980202f` (section 2). Each run folder records its
  own commit, so any other number traces the same way.


## 6. Management

- **Roles (project tracker, owner column).** Ryan Dsouza: project management (tracker, task
  assignments), scope check, repository, data download, shared formats, documentation corpus,
  retriever and agent tools, Problem 1 evaluation set, conditions and final runs, embeddings and
  output inspection, Problem 2 report section and final runs. Jack Light: Bronze profiler and
  tabular EDA, data summary, Problem 1 report section, Model Ops write-ups, decision-card demo and
  code cleanup. Skylar Liu: Problem 2 reference mapping, single- and multi-agent pipelines, slide
  deck. Nikhil Sharma: text EDA, comparison tables, submission. Shared: report compile (Jack and
  Ryan); kickoff, peer review and rehearsal (all).
- **Tracker.** One table of tasks with owner, due date, rubric section, a "done when"
  criterion, status and the tasks each one waits on.
- **Git.** One branch per tracker task, a pull request to `main` for every change, and a review by
  the owner of any shared file it touches (the contributor guide, `CLAUDE.md`, "Working together").
- **Decision log.** Every methodological choice is a numbered entry in `docs/DECISIONS.md`, marked
  PROPOSED until its owner accepts it. Some entries were merged before their owner's review so work
  could continue, with the review following. D26 and D27 (the Problem 1 test results) were both
  DECIDED by Ryan on 2026-12-05 for the deadline; D27 was merged with admin rights without its
  owner Nikhil's review, and he can amend it in a follow-up entry.
- **Research integrity.** Evaluation sets and reference mappings are built before the system they
  score, gold answers are never edited to match outputs, test splits are used only for final runs,
  and report numbers come only from run folders (contributor guide).
- **Use of AI tools.** We used Claude, through Claude Code, as a coding and writing assistant. It
  drafted code, tests, documentation and report text, which team members reviewed and merged
  through pull requests. It also drafted the Problem 2 reference-mapping rows (marked `author =
  Claude (draft)` and reviewed before the freeze, D16, D24) and seven notes on Problem 1 judge
  labels whose verdicts were Ryan's (D22). A read-only Claude reviewer argued against those judge labels (D22), and Claude gave the first pass of the section-swap review comments on this report (task 29), which the reviewers confirmed, edited or dismissed. In the experiments, Claude Opus 5.5 is the system under
  test and the judge, and Gemini is the citation-support checker (section 3.1). Every reported
  number comes from a run folder, not from a model's summary.

**Timeline.** Planned dates are the tracker's due dates, or the Problem 1 plan's milestones
(`docs/PROBLEM1_PLAN.md`) where the tracker has no task; actual dates come from the repository
history and the decision log.

| Milestone | Planned | Actual |
|---|---|---|
| Repository and frozen Problem 1 question set v1 | Nov 6 | Nov 3 (first commit) |
| Problem 1 conditions C1 and C2 on dev | Nov 10 | Nov 10 (D20) |
| C3 retriever and chunking ablation on dev | Nov 17 | Nov 19 (D21) |
| Problem 1 final test runs (C1-C4) | Nov 20 | Nov 27, commit `0b80f1e` (D23, D27) |
| Problem 2 reference mapping frozen | Nov 6 | Dec 3, version 2 (D24) |
| Problem 2 final runs | Dec 5 | Dec 5, commit `dde48b2` (D29) |
| Report v1 compiled and peer reviewed | Nov 24, Dec 1 | Dec 1, Dec 2 |

**Scope changes.** Problem 3 (conflict classification) was scoped out on Dec 2 (D28). The
Problem 2 reference mapping was frozen on Dec 3, about four weeks after its planned date (D24),
and the Problem 2 final runs followed on Dec 5. Some task owners changed on Dec 1-3 to match
who did the work.


## 7. Conclusion

**Answer.** Partly. Checking documentation against the data helped answer documentation questions
(Problem 1: 0.851 with SQL checks against 0.702 for retrieval alone). Splitting schema mapping into
a separate verifier agent did not beat one agent with the same tools (Problem 2: strict F1 0.667
against 0.710).

In Problem 1, retrieval alone did not clearly help: RAG answered 0.702 of answerable test questions correctly against 0.645 closed book and 0.766 with long context, and neither gap is separable from chance with 47 questions (section 3.1). Adding read-only SQL checks gave the highest result, 0.851, which is separable from RAG and closed book but not from long context, with the largest gains on conflict, multi-hop and data-dependent questions, at about twice the tokens and latency. Errors were mostly
abstentions, not invented answers, and no condition cited a passage it was not given. The data
checks came with a cost in traceability: their answers were less fully supported by the passages
they cited than plain RAG answers (0.682 against 0.861). The exploratory analysis shows why
verification matters for Silver rules: NHANES refusal codes are not just 7 and 9, NHANES zeros are
stored as 5.4e-79 (D10), and the OMOP conversion and current documentation describe different
MIMIC versions. In Problem 2, a single agent with all three tools beat the multi-agent pipeline
on strict F1 (0.710 against 0.667, D29) at less than half the model calls; its verifier caught
0.248 of the proposer's wrong specs but also flagged 0.132 of the right ones. We scoped out
conflict classification (D28) and note it as future work.

**Limitations.** The test sets are small: 55 questions in Problem 1 (8 unanswerable) and 35 columns
in Problem 2. In Problem 1 the conditions are compared with paired tests over the 47 answerable
questions (Table 4); in Problem 2 the repeats measure run-to-run noise only, and we run no
significance test. One model
generates the answers, judges them and plans the data checks. The judge was validated on 30 items
by one annotator, and the citation-support checker was not validated against human labels. The demo
data covers 100 patients, so distribution checks are weak. The OMOP conversion is one team's
choices, not universal truth.

**Future work.** An agent loop for C4 that retries failed or empty SQL checks (D23); a direct API
backend, so runs don't depend on one seat and Claude Code's harness (D20); and conflict
classification (section 3.3).


## References

<!-- Copied from docs/sources.md, section Citations. -->

### Data and documentation
- Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R. (2022).
  MIMIC-IV Clinical Database Demo (version 1.0). PhysioNet. RRID:SCR_007345.
  https://doi.org/10.13026/jwtp-v091
- Johnson, A., Bulgarelli, L., Pollard, T., Horng, S., Celi, L. A., & Mark, R. (2023).
  MIMIC-IV Clinical Database Demo (version 2.2). PhysioNet. RRID:SCR_007345.
  https://doi.org/10.13026/dp1f-ex47
- Kallfelz, M., Tsvetkova, A., Pollard, T., Kwong, M., Lipori, G., Huser, V., Osborn, J., Hao,
  S., & Williams, A. (2021). MIMIC-IV demo data in the OMOP Common Data Model (version 0.9).
  PhysioNet. RRID:SCR_007345. https://doi.org/10.13026/p1f5-7x35
- Pollard, T., Moody, B. E., Lehman, L., Gow, B., Fernandes, C., Xie, C., Johnson, A., Mark,
  R. G., & Heldt, T. (2026). PhysioNet as a global platform for biomedical research. Nature
  Health. https://doi.org/10.1038/s44360-026-00096-z (the standard PhysioNet citation that
  each project page asks for)
- Centers for Disease Control and Prevention (CDC), National Center for Health Statistics.
  National Health and Nutrition Examination Survey Data, 2017-2018. Hyattsville, MD.
  https://wwwn.cdc.gov/nchs/nhanes/continuousnhanes/default.aspx?BeginYear=2017
- MIT-LCP. MIMIC website and documentation. https://github.com/MIT-LCP/mimic-website
- OHDSI. MIMIC-IV to OMOP ETL. https://github.com/OHDSI/MIMIC
- OHDSI. OMOP Common Data Model v5.3. https://github.com/OHDSI/CommonDataModel

### Models, libraries and methods
- Anthropic. Claude Opus 5.5 (model id `claude-opus-5-5`), used to generate and judge answers,
  plan C4's SQL checks and run the P2 agents (D20, D23, D25). Models overview, Claude Platform
  documentation.
  https://platform.claude.com/docs/en/about-claude/models/overview (accessed 2026-12-01)
- Google. Gemini 4 Hydrogen (version confirmed by the team), used as the blind citation-support
  checker in Problem 1 (section 3.1).
- Xiao, S., Liu, Z., Zhang, P., Muennighoff, N., Lian, D., & Nie, J.-Y. (2023). C-Pack: Packed
  resources for general Chinese embeddings. arXiv:2309.07597.
  https://arxiv.org/abs/2309.07597 (the paper for the BAAI bge models; we use
  `BAAI/bge-small-en-v1.5`, https://huggingface.co/BAAI/bge-small-en-v1.5)
- Raasveldt, M., & Mühleisen, H. (2019). DuckDB: An embeddable analytical database. In
  Proceedings of the 2019 International Conference on Management of Data (SIGMOD '19)
  (pp. 1981-1984). ACM. https://doi.org/10.1145/3299869.3320212
- Honnibal, M., Montani, I., Van Landeghem, S., & Boyd, A. (2020). spaCy: Industrial-strength
  natural language processing in Python. https://doi.org/10.5281/zenodo.1212303 (we use the
  `en_core_web_md` pipeline, https://spacy.io/models/en#en_core_web_md)
- McInnes, L., Healy, J., & Melville, J. (2018). UMAP: Uniform manifold approximation and
  projection for dimension reduction. arXiv:1802.03426. https://arxiv.org/abs/1802.03426
- Robertson, S., & Zaragoza, H. (2009). The probabilistic relevance framework: BM25 and beyond.
  Foundations and Trends in Information Retrieval, 3(4), 333-389.
  https://doi.org/10.1561/1500000019
- Cormack, G. V., Clarke, C. L. A., & Buettcher, S. (2009). Reciprocal rank fusion outperforms
  Condorcet and individual rank learning methods. In Proceedings of the 32nd International ACM
  SIGIR Conference on Research and Development in Information Retrieval (pp. 758-759). ACM.
  https://doi.org/10.1145/1571941.1572114
- Lewis, P., Perez, E., Piktus, A., Petroni, F., Karpukhin, V., Goyal, N., Küttler, H., Lewis, M.,
  Yih, W., Rocktäschel, T., Riedel, S., & Kiela, D. (2020). Retrieval-augmented generation for
  knowledge-intensive NLP tasks. In Advances in Neural Information Processing Systems 33 (NeurIPS
  2020). https://arxiv.org/abs/2005.11401
- Zheng, L., Chiang, W.-L., Sheng, Y., Zhuang, S., Wu, Z., Zhuang, Y., Lin, Z., Li, Z., Li, D.,
  Xing, E. P., Zhang, H., Gonzalez, J. E., & Stoica, I. (2023). Judging LLM-as-a-judge with
  MT-Bench and Chatbot Arena. In NeurIPS 2023 Datasets and Benchmarks Track.
  https://arxiv.org/abs/2306.05685
- Narayan, A., Chami, I., Orr, L., & Ré, C. (2022). Can foundation models wrangle your data?
  Proceedings of the VLDB Endowment, 16(4), 738-746. https://doi.org/10.14778/3574245.3574258
- Sanh, V., Debut, L., Chaumond, J., & Wolf, T. (2019). DistilBERT, a distilled version of BERT:
  smaller, faster, cheaper and lighter. 5th Workshop on Energy Efficient Machine Learning and
  Cognitive Computing, NeurIPS 2019. https://arxiv.org/abs/1910.01108
- Cohen, J. (1960). A coefficient of agreement for nominal scales. Educational and Psychological
  Measurement, 20(1), 37-46. https://doi.org/10.1177/001316446002000104
