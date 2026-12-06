<!-- Tracker task 22 (Ryan). Draft for the "Embeddings, similarity heatmap, output
     inspection" section. Every failure number below comes from
     results/2026-12-02_p1_failure_table/ (table.md, failures.csv; built by
     scripts/p1_failure_table.py at commit 8d1a185 from the 12 final test runs at 0b80f1e;
     Drive 04_results/p1/2026-12-02_p1_failure_table/). Figure numbers come from the Drive
     table 04_results/p3/2026-12-01_p3_eda_text_rerun/tables/
     component_vs_omop_table_similarity.csv; judge-agreement numbers from D22 in
     docs/DECISIONS.md. Quoted answers are from the runs' outputs.jsonl. P2 part: every number
     comes from results/2026-12-05_p2_failure_table/ (table.md, failures.csv; built by
     scripts/p2_failure_table.py at commit aaed81e from the 6 P2 test runs at dde48b2;
     Drive 04_results/p2/2026-12-05_p2_failure_table/). Gold-row notes (P2-0nn) are from
     eval/p2/p2_ground_truth.csv. First-round verifier rates in pattern 6 are from
     results/2026-12-05_p2_test_summary/table.md (Drive 04_results/p2/). -->

# Embeddings and output inspection

## Figures

Both figures are on the team Drive in `04_results/p3/2026-12-01_p3_eda_text_rerun/figures/`
(bge-small-en-v1.5, the retriever's embedding model).

- `umap_source_component.png`: UMAP of the corpus records, coloured by source (left) and, for
  NHANES, by component (right).
- `similarity_heatmap_component_omop.png`: cosine similarity between the centroids of 14 NHANES
  components and 10 OMOP tables.

In the UMAP, the three sources form separate clusters, so cross-source confusion in retrieval
should be low; inside NHANES the questionnaire files separate while the lab files overlap, so a
component filter may help more than a source filter. The heatmap's 140 cells span 0.631
(SMQ_J vs `specimen`) to 0.752 (DEMO_J vs `person`), which confirms the "0.63 to 0.75" quoted
in `26_eda_data_summary.md`. `drug_exposure` scores 0.740 to 0.742 for DEMO_J, MCQ_J, DIQ_J and
RXQ_RX_J alike, so embedding similarity is a weak prior for P2 mappings, not evidence.

## P1 failure table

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

## Failure patterns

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

## Limitations

- One judge model, the same as the generator (D20). On 30 hand-labelled dev answers, agreement
  was 0.50 with Cohen's kappa 0.25 (frozen labels), and in all 15 disagreements the judge was
  the stricter one; after the devil's-advocate review, 0.80 and kappa 0.70 (a sensitivity check
  biased toward the judge, D22).
- Only 8 unanswerable questions: a hallucination share of 0.000 cannot separate conditions.
- C3 and C4 vary little between repeats: all 14 questions C3 ever fails are stable (C4: 6 of
  8), so for them "stable" adds little beyond "failed".
- Rule-scored abstentions (pattern 4) can overstate wrong abstention on "nowhere" questions.

## P2 output inspection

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

## P2 failure patterns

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

## P2 limitations

- One reference ETL. Patterns 2, 3 and 5 are at least partly disagreements with that ETL's
  choices, not mapping mistakes (D24's "one ETL team's choices").
- 35 test columns and 45 gold pairs, so a single recurring miss moves a share by about 0.02.
- Cleaning-rule correctness and concept values are not scored (D25), so a spec with the right
  target and a wrong rule counts as a hit.
- Spec kinds use the target alone. A spec with the right target for the wrong reason is a hit.
