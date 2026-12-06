<!-- Tracker task 24 (Jack). DRAFT of the P1 report section, written 2026-12-01 from main at 6e4454d.
     Every number is copied from one of these sources, not typed from memory:
       - Final test results: results/2026-11-27_p1_test_summary/table.md (Drive: 04_results/p1/),
         also in D27, and the needs_data rows on answerable questions only from
         results/2026-12-01_p1_test_summary/table.md (PR #30). Cells are mean over 3 repeats.
       - Dev results and ablations: D20, D21, D23 in docs/DECISIONS.md.
       - Judge validation: D22.
       - Faithfulness and citation support: docs/report_drafts/24_p1_faithfulness_hallucination.md
         (Ryan; built from results/2026-11-27_p1_test_faithfulness/).
     Number check done 2026-12-01 (Jack, PR #25 comment): p1_results_table.py,
     p1_faithfulness.py and --score-hand-check re-run from the Drive run folders reproduce the
     tables above exactly.
     2026-12-05: D24-D27 are all DECIDED in docs/DECISIONS.md (D27 by Ryan on 2026-12-05,
     merged with admin rights for the deadline without Nikhil's review). -->

# Problem 1: Does retrieval help documentation Q&A?

## Question and hypothesis

A data engineer building Bronze/Silver/Gold layers over MIMIC-IV, the OMOP demo and NHANES needs
quick, correct answers about what a column or code means. We ask whether retrieval over the
documentation improves answer quality over a model answering from memory, and whether adding a
read-only data check (SQL on the snapshot) improves it further on questions where the
documentation and the data disagree, at what cost in tokens and latency.

## Evaluation set

132 questions in `eval/questions.csv`, written before any retrieval code and split once into
**77 dev** and **55 test** (the test split was used only for the final runs). Types: lookup (38
dev / 27 test), multihop (13 / 11), conflict (14 / 9) and unanswerable (12 / 8). Sources:
NHANES 52, MIMIC 44, OMOP 19, cross-source 17. Every gold answer cites its document and
section, and data-verifiable ones carry a SQL check. Of the test questions, 47 are answerable
and 8 are not (6 false-premise, 2 out-of-scope). Conflict questions are the novelty claim: the
documentation alone is misleading, most often because current MIMIC docs describe v2.x while
the data is v1.0.

## Approach: four conditions, one model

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

## Results (test split, 3 repeats)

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

## Faithfulness and hallucination

(Condensed from `24_p1_faithfulness_hallucination.md`; use the full text where space allows.)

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

## Pros and cons

| | Pros | Cons |
|---|---|---|
| C1 closed book | cheapest and fastest; strong on conventions | no citations; wrong on version-specific facts and data-dependent questions; 0.199 abstained |
| C2 long context | high doc-only accuracy; always cites the gold section | needs the right document known in advance (oracle-like); about 8x tokens; cannot handle unanswerable questions as run |
| C3 RAG | cheap, cited, scales to the whole corpus | top-5 misses context; weakest on conflict (0.333) and data questions |
| C4 RAG + SQL | best accuracy, fewest wrong or abstained answers; uses real data | 2 model calls; answers less traceable to cited docs; can trust misleading data; needs a read-only data connection |

## Limitations

55 test questions (8 unanswerable); one generator model that is also the judge; a judge
validated on 30 dev items by one annotator; the model runs inside Claude Code's harness
through one seat, not a bare API call (D20); C4's SQL planner has no retry; gold answers
reflect the team's reading of the docs (an acceptable-alternative judgment applies).

## Open items before this section is final

- Numbers reproduced from the run folders by re-running the scripts (Jack, PR #25); this does
  not re-judge any answer.
- D24-D27 are DECIDED (2026-12-05; D27 decided by Ryan without Nikhil's review, see its
  status line in docs/DECISIONS.md).
- Word budget and figures to be set when #27 compiles the report.
