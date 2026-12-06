# ADSP 32018 - RAG and agents for a medallion architecture

Team: Ryan, Jack, Skylar, Nikhil. Due December 6, 2026.

Can retrieval over documentation, combined with verification against the actual data, help build
Bronze/Silver/Gold layers on top of a messy system of record? Background in
`docs/PROJECT_CONTEXT.md`; decisions in `docs/DECISIONS.md`.

## Layout
```
CLAUDE.md                 shared Claude Code instructions (+ nested ones in src/, eval/)
CLAUDE.local.example.md   template for your personal CLAUDE.local.md (gitignored, one per person)
pyproject.toml            installable package `medrag` (pip install -e .)
configs/                  base.yaml + one YAML per experimental condition (no hardcoded params)
docs/                     context, P1 plan, architecture, decisions, contracts.md, sources.md
scripts/ingest_data.py    builds data/ from public sources (snapshot owner only)
scripts/make_snapshot.py  freezes data/ into a versioned zip + checksum; verifies downloads
scripts/build_corpus.py   builds corpus/corpus_v1.jsonl from data/docs (see RAG corpus)
scripts/profile_tables.py column profile of every Bronze table (EDA, tracker #7)
scripts/sync_drive.py     copies results/ and eval/ to Google Drive (see Syncing)
scripts/legacy/           the unpinned ingest script that built snapshot v1 (provenance only)
src/medrag/               project code: corpus, retrieval, verify, generation, evaluation
src/medrag_p2/            Problem 2 code: schema-mapping agents, prompts, decision cards (Skylar)
src/medrag_p3/            Bronze column profiler only (Problem 3 was scoped out, D28)
src/medrag_demo/          demo front end (Streamlit): your data + manuals -> RAG -> mapping -> Silver preview
eval/                     evaluation question set (questions_template.csv shows the schema)
tests/                    pytest; no API key or network needed
notebooks/                exploration only, never imported by src/
results/                  one folder per experiment run
corpus/                   built RAG corpus - gitignored, rebuilt or downloaded from Drive
data/                     frozen snapshot - gitignored, never edited
```

## Setup
1. Clone the repo and install: `pip install -e ".[dev,dense]"` (`dense` adds
   sentence-transformers for the embedding model; tests and CI only need `[dev]`)
2. Download `data_snapshot_v1_<date>.zip` and its `.sha256` from the team Google Drive folder
   into the repo root (not a synced Drive folder).
3. Verify: `python scripts/make_snapshot.py --verify data_snapshot_v1_<date>.zip`
4. Unzip at the repo root so you have `./data/project.duckdb`.
5. Get the RAG corpus (gitignored): download `corpus_v1.jsonl` and `corpus_v1.manifest.json` from
   Drive `02_corpus/v1/` into `corpus/`, or build it with `python scripts/build_corpus.py` and
   check with `python scripts/build_corpus.py --check` (see "RAG corpus"). Every P1 and P2
   dry run below needs it.
6. Copy `.env.example` to `.env`. P1 model runs need no API key: they use headless Claude Code
   (`claude -p`) on your own Claude seat, so install Claude Code and log in once (see "Running
   Problem 1").

Optional, for `notebooks/text_eda.ipynb`: `pip install -e ".[eda]"` and
`python -m spacy download en_core_web_md`.

Quick check: `pytest` (the snapshot test confirms all expected schemas open read-only), or
```python
from medrag import db
con = db.connect()          # read-only; honors MEDRAG_DATA_DIR in .env
print(sorted(db.schemas(con)))
```

## Working together
One branch per tracker task (`<name>/<task#>-<slug>`), a PR to `main`, and a review from the
owner of any shared file it touches. CI (`.github/workflows/tests.yml`) runs `pytest` and the
style check on every PR. Run them locally first:
```
pytest
python -m pycodestyle --max-line-length=99 --exclude=legacy src scripts tests
```
Per-problem layout (code, prompts, eval, results, Drive): `docs/contracts.md` section 1.
Details and decision numbering: `CLAUDE.md` "Working together (git)".

## Running Problem 1
Model, effort and backend are fixed in `configs/base.yaml` (`generation`); each condition has a
small file (`configs/c1_closed_book.yaml`, `c2_long_context.yaml`, `c3_rag.yaml`,
`c4_rag_verify.yaml`).
```
python scripts/run_p1.py --condition c1_closed_book --backend fake   # dry run, no model calls
python scripts/run_p1.py --condition c1_closed_book --limit 5        # smoke test on 5 dev rows
python scripts/run_p1.py --condition c3_rag                          # full dev split
python scripts/run_p1.py --condition c4_rag_verify                   # RAG + read-only SQL checks
python scripts/judge_p1.py results/<run folder>                      # accuracy -> metrics.json
```
- The `claude_cli` backend runs `claude -p` with built-in tools, CLAUDE.md, skills, hooks and
  MCP switched off, from a scratch folder outside the repo, and drops `ANTHROPIC_API_KEY` from
  its environment so your seat login is used. It counts against your seat's usage limits.
- A run writes each answer as it finishes and stops after 3 errors in a row (usage limit,
  network). Re-run the same command with `--resume` to finish it.
- The test split is refused unless `--confirm-test` is given (final runs only).
- `c3_rag` and `c4_rag_verify` use dense retrieval, so their dry runs need
  `pip install -e ".[dense]"`; `c1_closed_book`, `c2_long_context` and the Problem 2 dry runs
  do not.

**Report numbers.** After the 3 test repeats of each condition (judged with `judge_p1.py`):
```
python scripts/p1_results_table.py # results/<date>_p1_test_summary/: mean (min-max) per condition
python scripts/p1_faithfulness.py  # results/<date>_p1_test_faithfulness/: hallucination, citations
python scripts/p1_paired_tests.py  # results/<date>_p1_paired_tests/: paired intervals between conditions
python scripts/p1_failure_table.py # results/<date>_p1_failure_table/: questions each condition gets wrong
python scripts/p1_accuracy_figure.py --summary results/<date>_p1_test_summary/summary.json \
    --out docs/report_drafts/figures/p1_answerable_accuracy.png   # report figure; needs [eda]
```
All read the run folders and refuse mixed commits, dirty trees or incomplete runs; every
reported number comes from their `table.md`. The repeats measure run-to-run noise on the same
questions; `p1_paired_tests.py` measures how far a gap could move with different questions.

## Running Problem 2
One config for both architectures, `configs/p2.yaml`. Real runs need the frozen ground truth
(`eval/p2/p2_ground_truth.csv`, D16), a clean tree, a logged-in Claude Code seat (as for Problem
1), and `--confirm-test` for the test split. Run folders are written to
`results/<date>_p2_<arch>_<split>_r<repeat>/`.
```
python -m medrag_p2.run --arch multi --split dev --backend fake   # dry run, no model calls
python -m medrag_p2.run --arch single --split dev --repeat 1      # dev run (real)
python -m medrag_p2.run --arch single --split test --repeat 1 --confirm-test   # final run
python -m medrag_p2.run --arch multi --split test --repeat 1 --confirm-test    # repeat 1..3, both archs
python -m medrag_p2.run --arch multi --split test --repeat 2 --confirm-test --resume   # finish a stopped run
python scripts/p2_results_table.py --split test        # -> results/<date>_p2_test_summary/
python scripts/p2_verdict.py results/<date>_p2_test_summary   # the D29 win rule -> verdict.json
python scripts/p2_failure_table.py --split test       # -> results/<date>_p2_failure_table/
python -m medrag_p2.decision_card --run results/<multi run folder>   # card for a needs_human spec
python -m medrag_p2.decision_card --mock                          # labelled mock, no run needed
python -m medrag_p2.decision_card --mock --decide approve --reviewer <name>   # same, no prompt
```
The table and the verdict come only from the run folders, so they can be regenerated from a copy
of Drive `04_results/p2/`. The win rule (strict F1) is D29 and the base prompt is D30; the agent
design and step budgets are D25 and D26 (`docs/DECISIONS.md`). More: `src/medrag_p2/CLAUDE.md`.

**Comparison across problems** (report section 3.4 and Figure 9; the figure needs `[eda]`):
```
python scripts/comparison_tables.py --p1-summary results/<date>_p1_test_summary/summary.json \
    --p2-summary results/<date>_p2_test_summary/summary.json   # -> results/<date>_p1_p2_comparison/
```

## Demo front end
A small Streamlit prototype of the pipeline for your own data: Bronze tables and manuals in, a
RAG answer checked against the data, OMOP mapping specs, and a reviewed Silver preview out. It
is future work, not part of the evaluated results. Code and module map: `src/medrag_demo/README.md`.
```
pip install -e ".[demo,dense]"
streamlit run src/medrag_demo/app.py
```
Four screens: (1) Connect: the MIMIC sample or uploaded CSV/Parquet files plus manuals, with a
column profile; (2) RAG + ask: build the index over the manuals and ask a question, answered the
way condition 4 does it (passages, SQL checks, citations); (3) Map columns: the single mapping
agent proposes OMOP specs for one table; (4) Review: approve or reject each spec as a decision
card and preview the Silver rows (Gold is shown only as a proposal).

Model modes (sidebar): **Offline** replays the saved test runs for the sample and uses scripted
stand-ins for uploads (no model is called; mapping gives one unmapped placeholder spec per
column, to try the review step); **Claude Code** uses the same `claude_cli` seat backend
as the experiments (it sends data to Anthropic, so the app shows a notice); **Ollama** uses a
local open-source model, which is not evaluated. The replay needs the run folders
`results/2026-11-27_p1_c4_rag_verify_test_r1/` and `results/2026-12-05_p2_single_test_r1/`
(gitignored; copy them from Drive `04_results/`). Workspaces are written to `demo-workspace/`
next to the data dir (set `MEDRAG_DATA_DIR` outside OneDrive, D3).

Limits: uploaded manuals use source `custom`, which is outside the corpus contract; Gold is not
built; the experiments used claude-opus-5-5 on MIMIC/OMOP.

## Exploration (EDA)
`python scripts/profile_tables.py` writes a column profile of every Bronze table to
`results/<date>_p3_profile/`; `notebooks/tabular_eda.ipynb` reads it. `notebooks/text_eda.ipynb`
(corpus text and eval set) needs the `eda` extra above. Run both from the repo root.

**Adding a backend.** A backend is one function `complete(system, user, schema, settings)` in
`src/medrag/generation/llm.py`, registered in `BACKENDS`. It returns `{"data", "usage",
"model", "cost_usd", "error"}`, where `data` is the JSON object matching `schema`, and must
never raise on a model failure (return `error` instead). Only Claude backends are in scope for
this project; other providers are future work (docs/DECISIONS.md, D20).

## Team Google Drive (NLP_Project Shared Drive)
Data, eval sets, results and Colab model outputs live on the NLP_Project Shared Drive; code lives
here. Its root `README.md` explains the layout: `00_admin/`, `01_data_snapshots/vN/`,
`02_corpus/`, `03_eval/pN/`, `04_results/pN/`, `05_models/pN/`, `06_colab/`, `07_report/`.
- **Colab:** as a member of the Shared Drive, run
  `06_colab/00_colab_setup.ipynb` (source: `notebooks/00_colab_setup.ipynb`). It copies the
  snapshot to the Colab disk, verifies its checksum, and creates a run folder under `05_models/`.
- **New snapshot version:** after `make_snapshot.py --version vN`, upload with
  `rclone copy snapshots/ gdrive:01_data_snapshots/vN --checksum`.

## RAG corpus
`python scripts/build_corpus.py` turns `data/docs` (NHANES codebooks, MIMIC docs, OMOP CDM
spec) into `corpus/corpus_v1.jsonl`: one section-level record per NHANES variable or narrative
section, MIMIC heading, and OMOP table or field (format: `docs/contracts.md` section 2;
decisions: `docs/DECISIONS.md` D13). It also writes `corpus_v1.manifest.json` with counts and
the sha256. The build needs no network and is byte-identical for the same snapshot on every
operating system (files are ordered by lower-cased name); `--check` confirms that. If you'd
rather not rebuild, download both files from Drive `02_corpus/v1/`. Snapshot owner, after a
build:
`rclone copy corpus/ gdrive:02_corpus/v1/ --checksum`.

## Syncing results/ and eval/ to Google Drive
`scripts/sync_drive.py` sends **only your own problem's files** (`MEDRAG_PROBLEM` in `.env`)
to `MEDRAG_DRIVE_REMOTE`: your run folders `results/<date>_<pN>_*/` -> `04_results/<pN>/`, and
your eval files -> `03_eval/<pN>/` (p1: the top level of `eval/`; p2/p3: `eval/p2/`,
`eval/p3/`). It uses `rclone copy --checksum`: only changed files upload and nothing on Drive
is deleted.
`data/` is never synced (new snapshot versions go up as above).
1. One-time: install rclone (`winget install Rclone.Rclone` on Windows,
   `brew install rclone` on macOS), then `rclone config` (Google Drive remote named
   `gdrive`; answer yes to Shared Drive and pick NLP_Project), then set
   `MEDRAG_DRIVE_REMOTE=gdrive:` and `MEDRAG_PROBLEM` to your problem (`p1`, `p2` or `p3`)
   in `.env`.
2. Check: `python scripts/sync_drive.py --dry-run`
3. Automatic (optional, personal): a Claude Code `SessionEnd` hook in
   `.claude/settings.local.json` and a daily Windows scheduled task both run
   `python scripts/sync_drive.py --quiet`. Each run is logged to `logs/sync.log`.

## Rebuilding the data (snapshot owner only)
```
python scripts/ingest_data.py            # downloads everything, checks checksums, builds DuckDB
python scripts/make_snapshot.py --version v2
```
Record the reason for a new version in `docs/DECISIONS.md` first.

## Data sources and licenses
MIMIC-IV Clinical Database Demo v1.0 and v2.2 and MIMIC-IV Demo in OMOP CDM v0.9 (PhysioNet,
ODbL v1.0); NHANES 2017-2018 (CDC/NCHS, public domain); OHDSI/MIMIC ETL and OHDSI/CommonDataModel
(open source); MIMIC-IV documentation (MIT-LCP). Licenses and full citations per source:
`docs/sources.md`; confirm each PhysioNet page's required citation before submitting.
