<!-- Tracker task 17 / 24 (Ryan). Draft of the faithfulness and hallucination part of the P1
     report section; Jack folds it into #24. Every number below comes from
     results/2026-11-27_p1_test_faithfulness/ (table.md, hand_check_key.csv,
     hand_check_scores.md), built by scripts/p1_faithfulness.py from the 12 test runs at commit
     0b80f1e, or from D22/D23 in docs/DECISIONS.md where marked "dev". Regenerate with:
     python scripts/p1_faithfulness.py --hand-check (set MEDRAG_DATA_DIR to a local copy of
     the data, D3), then, after the checker's ratings are saved as hand_check_ratings.csv,
     python scripts/p1_faithfulness.py --score-hand-check <that folder>. Values in the results
     tables are means over 3 repeats; ranges are in table.md. The support check uses repeat 1.
     -->

# Faithfulness and hallucination

A documentation assistant for data engineers fails in two ways that accuracy alone does not
show. It can **hallucinate**, giving a specific answer (a variable name, a code, a table) to a
question the documentation can't answer. Or it can be **unfaithful**, giving an answer that the
passages it cites don't back up. We measured both on the 55 test questions. For comparison we
also measured the opposite, safe failure: **abstaining** on a question the corpus does answer.

## What we measured

| Measure | Definition | Source |
|---|---|---|
| Hallucination | An unanswerable question (8 on test: 6 false-premise, 2 out-of-scope) not judged correct. A correct answer declines, or for out-of-scope questions gives what the gold notes accept. | judge verdicts |
| Verdict mix | The share of the 47 answerable questions judged correct, partially correct, incorrect or abstained. | judge verdicts |
| Invalid citation | The answer cites a passage id it was not given. | run outputs |
| Gold-section citation | Among answered questions with passages, a cited passage is the gold document section. This is a proxy: it does not check that the passage supports the answer. | run outputs |
| Citation support | Whether the cited passages actually back up the answer: yes / partly / no. | second checker (Gemini), repeat 1 of C3 and C4 |

C2 (long context) is given the gold documents and skips the unanswerable questions by design, so
it has no hallucination figure. C1 (closed book) has no passages, so it has no citation figures.

## Results

### Unanswerable questions: no hallucinations on test, but too few questions to settle it

C1, C3 and C4 were judged correct on all 8 unanswerable test questions in all 3 repeats. All
three declined on every false-premise question (abstained 1.000, n = 6). On the 2 out-of-scope
questions each declined on one (abstained 0.500) and gave an answer the gold notes accept on the
other (judged correct 1.000).

Eight questions can't show a difference between conditions, though. On dev, with 12
unanswerable questions, C3 hallucinated on 2 and C4 on 3 (D23). C4's extra case (NH-052) came
from its SQL step: the queries computed a median income bracket, and the answer reported it
for a question the codebook can't answer. The report should quote the test and dev figures
together, and should not claim the problem is solved.

### Answerable questions: the errors are mostly abstentions, not invented answers

| Answerable (n = 47) | C1 closed book | C2 long context | C3 RAG | C4 RAG + SQL |
|---|---|---|---|---|
| Correct | 0.645 | 0.766 | 0.702 | 0.851 |
| Partially correct | 0.078 | 0.142 | 0.121 | 0.078 |
| Incorrect | 0.078 | 0.014 | 0.021 | 0.007 |
| Abstained | 0.199 | 0.078 | 0.156 | 0.064 |

- **Confidently wrong answers are rare once the model has any context.** "Incorrect" falls from
  0.078 closed book to 0.021 with retrieval (C3) and 0.007 with retrieval plus SQL (C4). When
  the evidence isn't there, the models mostly say so instead of guessing.
- **Retrieval alone leaves the model unsure.** C3 still abstains on 0.156 of answerable
  questions, about twice as often as C2 (0.078), which sees the whole relevant documents. The
  SQL results in C4 bring abstention down to 0.064 without raising the incorrect share. The
  data gives the model enough evidence to commit to an answer.
- **For this use, abstaining is the better failure.** An engineer who gets "the documentation
  doesn't say" goes and checks; one who gets a plausible wrong field mapping may ship it.
  Ranking conditions on the incorrect share and the abstained share separately, not only on
  accuracy, makes that visible.

The judge is the same model as the generator. In its validation against hand labels it was
stricter than the human in every one of 15 disagreements (agreement 0.50, Cohen's kappa 0.25;
D22). So the partially correct and incorrect shares above are more likely overstated than
understated.

### Citations: no invented sources; gold-section citation is a weak proxy

| Answered with passages | C2 | C3 | C4 |
|---|---|---|---|
| n (per repeat) | 43-44 | 39-40 | 44 |
| Cites the gold section | 1.000 | 0.756 | 0.727 |
| Cites only other passages | 0.000 | 0.143 | 0.273 |
| Cites nothing | 0.000 | 0.101 | 0.000 |
| Any invalid citation id | 0.000 | 0.000 | 0.000 |
| Cites a `sql:N` result | n/a | n/a | 0.985 |
| Cites only `sql:N` results | n/a | n/a | 0.083 |

- **No condition ever cited a passage it wasn't given** (0.000 invalid in every repeat). The
  models don't invent sources.
- **C2 always cites the gold section,** as expected: it is handed the gold documents.
- **C3 answers about 1 in 10 questions without citing anything.** Some of these are honest
  fallbacks. For example, on CR-006 (repeat 1) the answer begins "The passages don't cover the
  OMOP mapping ... so the rest of this answer comes from general knowledge", and the judge
  rated it correct. That is transparent but not grounded: the answer is right because the
  model already knew it, not because retrieval found it.
- **C4 cites the gold section slightly less often than C3** (0.727 vs 0.756), but almost every
  C4 answer cites at least one SQL result (0.985). A `sql:N` citation never counts as a gold
  hit (D23), and 0.083 of C4 answers cite only SQL results. C4 leans on the data as its
  evidence, which is the point of the condition, but it also means its document citations
  look worse on this proxy.
- **What the proxy misses.** An answer can cite the gold section and still claim something the
  section doesn't say. It can also cite a different section that does state the fact, which
  happens often in this corpus, where the same variable is described in several documents.
  The gold-section figures are therefore neither an upper nor a lower bound on faithfulness.
  The support check below measures it directly, and finds that gold-section citation barely
  predicts support.

### Failure cases from dev: faithful to the wrong evidence (C4)

Two of C4's three dev losses against C3 were faithfulness failures towards the data, not the
documents (D23). On NH-026 the answer quoted the codebook correctly but drew its conclusion
from the query results. On NH-035 a storage artifact (zeros stored as about 5.4e-79, D10) made
`WTMEC2YR = 0` match no rows, so the answer said there were none. Adding data as evidence
creates a new failure mode: the answer follows the evidence it was given, but the evidence is
misleading.

## Citation support check

A second checker rated whether the cited passages back up each answer.
- **Sample:** every answerable question that C3 or C4 answered with at least one valid citation
  in repeat 1. That is 80 items: 36 from C3 and 44 from C4. All of them were rated, so there is
  no sampling choice.
- **Blind:** the checker saw the question, the answer and the full text of the cited passages.
  SQL passages were rebuilt by re-running the same read-only query on the frozen snapshot. The
  checker did not see the condition, the gold answer, the judge's verdict or whether the
  citation hit the gold section. Those were in a separate key file, and the items were shuffled
  (seed 0).
- **Checker:** Gemini (recorded as Gemini 4 Hydrogen from memory; the check did not log a version),
  with the instructions in the appendix. It is a different model family from the generator and the
  judge (both Claude), so its ratings are independent of them, but they are still a model's
  ratings.
- **Scoring:** the ratings were refused unless they kept every item and left the question,
  answer and passages unchanged (they did).

| Rated by the checker | n | Supported (yes) | Partly | Not supported (no) |
|---|---|---|---|---|
| C3 RAG | 36 | 31 (0.861) | 5 (0.139) | 0 |
| C4 RAG + SQL | 44 | 30 (0.682) | 14 (0.318) | 0 |
| C3, cites the gold section | 30 | 26 (0.867) | 4 (0.133) | 0 |
| C3, cites only other passages | 6 | 5 (0.833) | 1 (0.167) | 0 |
| C4, cites the gold section | 32 | 22 (0.688) | 10 (0.312) | 0 |
| C4, cites only other passages | 12 | 8 (0.667) | 4 (0.333) | 0 |

- **No answer was rated unsupported.** In none of the 80 items was the main claim missing from
  the cited passages or contradicted by them. Every shortfall was a detail.
- **The partly ratings are added details.** The typical case is a correct answer that adds a
  specific detail the passages don't state, most likely from the model's own knowledge. For
  example: that `icd_version` 9 means ICD-9 (MI-013, MI-021), or what a code's label is
  (NH-010, NH-044).
- **C4 is less fully supported than C3** (0.682 vs 0.861 rated yes). Many of C4's partly
  notes share one pattern: a SQL result shows which values or variables occur in the data,
  but not what they mean, and the answer supplies the meaning without citing a codebook
  passage. Examples: NH-002 (what SMD630 is) and NH-023 (what MCQ151 and RHD018 are). The
  data check makes answers more often correct (0.851 vs 0.702 answerable accuracy) but less
  fully traceable to what they cite.
- **Gold-section citation barely predicts support.** Within each condition the share rated yes
  is about the same whether the answer cited the gold section or not: C3 0.867 vs 0.833, and
  C4 0.688 vs 0.667. The groups that cite only other passages are small (6 and 12 items).
  So the gold-section rate from the citation table should not be read as a faithfulness
  score.
- **Support and correctness are different things.** Among C4 answers the judge rated correct,
  0.300 were only partly supported (12 of 40; C3: 4 of 30). An answer can be right and still
  rest partly on knowledge the passages don't show.

## Limitations

- 55 test questions, only 8 of them unanswerable. One model generates the answers, and the same
  model judges them.
- Gold-section citation is a proxy for faithfulness. The support check covers one repeat of
  C3 and C4 (80 answers) and was rated by one model, not a person. Its strictness wasn't
  checked against human labels, unlike the judge's (D22). Some partly ratings are arguably
  strict (e.g. `icd_version` 9 = ICD-9).
- Three repeats at one commit measure sampling noise only, not sensitivity to the prompt or the
  retriever.

## Appendix: instructions for the citation-support checker

> You are checking whether an answer is supported by the passages it cites. Each row of
> `hand_check_items.csv` has a question, an answer and `cited_passages`: the full text of every
> passage the answer cited, each headed by its id (`[doc#section]`, or `[sql:N]` for the result
> of a read-only SQL query on the dataset).
>
> Rate only support, not whether the answer is correct. Use only the cited passages, not your
> own knowledge. Fill in `supports` with one of:
> - `yes`: every substantive claim in the answer (names, codes, counts, table or field
>   mappings, conclusions) is stated in the cited passages or follows directly from them.
> - `partly`: the main claim is supported, but at least one specific detail is not in the
>   passages.
> - `no`: the main claim is not in the passages, or the passages contradict it.
>
> Claims the answer itself labels as general knowledge or as not covered by the passages are
> not counted against it. Say so in `note`. For `partly` and `no`, name the unsupported claim
> in `note` (one sentence). Don't change any other column.
