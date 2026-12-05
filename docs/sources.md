# Data sources, licenses and citations

Every source in data snapshot v1 (`data_snapshot_v1_2026-11-01`, built by
`scripts/ingest_data.py`). The URL, size, sha256 and fetch time of each file are in
`data/manifest.json` (1035 files: 1003 from physionet.org, 28 from wwwn.cdc.gov, 4 from GitHub).
The PhysioNet citations below are the required text from each project page (checked
2026-12-01).

| Source | Version / pin | Where in data/ | Role | License |
|---|---|---|---|---|
| MIMIC-IV Clinical Database Demo | v1.0 | `raw/physionet/mimic_demo_v1_0`, schemas `mimic_demo_v1_0_*` | Messy source system; the version the OMOP ETL used | ODbL v1.0 (`LICENSE.txt` in folder) |
| MIMIC-IV Clinical Database Demo | v2.2 | `raw/physionet/mimic_demo_v2_2`, schemas `mimic_demo_v2_2_*` | Matches current MIMIC docs (v2.x) | ODbL v1.0 (`LICENSE.txt` in folder) |
| MIMIC-IV demo in the OMOP CDM | v0.9 (CDM 5.3.1) | `raw/physionet/omop_demo_v0_9`, schema `omop_demo_v0_9` | P2 mapping ground truth | ODbL v1.0 (`LICENSE.txt` in folder) |
| OHDSI/MIMIC ETL repo | commit `d209ed37` | `raw/github/omop_etl` | ETL SQL + `gcpt_*` concept mappings (finer-grained ground truth) | Apache 2.0 (`LICENSE` in folder) |
| NHANES 2017-2018 (CDC NCHS) | cycle suffix `_J`, 14 components | `raw/nhanes/2017-2018`, `docs/nhanes`, schema `nhanes_2017_2018` | Documentation-heavy source; P1 Q&A | Public domain (US government work) |
| MIMIC-IV documentation (MIT-LCP/mimic-website) | commit `81822278` | `docs/mimic` | RAG corpus (describes v2.x) | Not in snapshot; check the repo before citing |
| OMOP CDM v5.3 table/field specs (OHDSI/CommonDataModel) | commit `b90ae944` | `docs/omop` | RAG corpus | Not in snapshot; check the repo before citing |

NHANES components: DEMO, BMX, BPX, BPXO, GHB, GLU, TCHOL, HDL, TRIGLY, DIQ, BPQ, SMQ, MCQ,
RXQ_RX (data `.xpt` + codebook `.htm`). The full commit SHAs are in `scripts/ingest_data.py`.

ODbL allows redistribution with attribution, which is why the snapshot can be shared on the
team Drive (see `docs/DECISIONS.md`). The data stays out of git regardless.

## Citations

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
- Google. Gemini 4 Hydrogen (version recorded from memory; the citation-support check did not
  log it), used as the blind citation-support checker in Problem 1 (section 3.1).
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
