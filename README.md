# AquaViz Model 3 — Groundwater Status Classification

> **Leakage-controlled H12 (12-month-ahead) research pipeline for predicting official Indian groundwater stress categories from multi-source hydrological time series. Pilot stage: data collected and curated; no model trained yet (see §7).**

AquaViz Model 3 forecasts the official Central Ground Water Board (CGWB) / Ground Water Estimation Committee (GEC) groundwater stress category of Indian administrative assessment units **one year ahead** ($T$ predicted at cutoff $C(T) = \text{31 March } T-1$) using strictly causal environmental observations—without using official extraction-stage values as predictors.

---

## 1. Problem Formulation & Prediction Contract ([ADR-0017](docs/decisions/ADR-0017-step1-approved-pilot-prediction-contract.md))

Model 3 is a **supervised four-class status classifier** (not a groundwater-depth regression or same-year screening model):

| Target Class | Official GEC Stage of Extraction | Operational Meaning |
|---|---|---|
| **Safe** | $\le 70\%$ | Sustainable extraction |
| **Semi-Critical** | $> 70\%$ to $90\%$ | Moderate stress; monitoring required |
| **Critical** | $> 90\%$ to $100\%$ | High stress; near full recharge utilization |
| **Over-Exploited** | $> 100\%$ | Extraction exceeds annual extractable recharge |

### Initial Approved Pilot Scope (`Contract A`)
- **Forecast Horizon:** **H12** (12-month-ahead forecast)
- **Target Years:** `2022, 2023, 2024, 2025` (reference date `31 March T`; `2020` excluded due to `2020-01-01` data start; `2021` absent in CGWB national series)
- **Pilot Geography (Tier A):** Certified `BLOCK` assessment units in **Madhya Pradesh**, **Odisha**, and **Rajasthan** (`2,183` conditionally verified unit-year label/geography candidates; Bharat Maps `2017` polygon-vintage caveat tracked explicitly)
- **Tier Separation:** **Tier A** (exact polygon-matched unit features) and **Tier B** (`DISTRICT_ONLY` approximation) are **never pooled** in training or evaluation
- **Primary Environmental Inputs:** Groundwater Level (**GWL**) + Rainfall (**RF**); Evapotranspiration (**ET**) remains optional/disabled until endpoint unit & quantity semantics are verified

---

## 2. End-to-End System Architecture

```mermaid
flowchart TD
    subgraph S1["1. Data Acquisition & Bulk Ingestion (Resumable, Checkpointed)"]
        API["India-WRIS API<br/>(Shared Limiter: 0.5 req/s GWL | 0.5 req/s RF+ET)"]
        L1["level1_groundwater/<br/>m3_collect.py, collect_nationwide.py<br/>-> groundwater.sqlite + R01/R02"]
        L2["level2_rainfall/<br/>collect_rainfall.py (RAINF)<br/>-> rainfall.sqlite + .jsonl.gz"]
        L3["level3_evapotranspiration/<br/>collect_et.py (NRSC VIC MODEL)<br/>-> evapotranspiration.sqlite"]
        NWDP["level_nwdp_bulk/<br/>CKAN Bulk CSVs + MD5 Check"]
        API --> L1
        API --> L2
        API --> L3
    end

    subgraph S2["2. Official Labels & Geographic Grounding (M6 / M7 / Step 2)"]
        PDF["CGWB / State GWRA PDFs<br/>(2020–2025)"]
        M6["level4_labels/<br/>list_parser.py, merge.py<br/>Stage-Category Conflict Audit"]
        M7["level4_geography/<br/>LGD Crosswalks + BM_BLOCK_2017<br/>geometry_check.py"]
        ST2["offline_followup/step2_build.py<br/>-> step2_label_candidates.csv<br/>-> step2_crosswalk_candidates.csv"]
        PDF --> M6 --> ST2
        M7 --> ST2
    end

    subgraph S3["3. Environmental QA & Causal H12 Assembly (Step 3 / Step 4)"]
        GWL_EXP["Reconciled GWL Export<br/>(28.21M rows, 35 partitions)"]
        ST3["offline_followup/step3_env_qa_v2.py<br/>Datum/Sign QA, MPS Conflict Quarantine,<br/>Atomic Gzip + SHA-256 Manifests"]
        ST4["offline_followup/step4_h12_dataset.py<br/>Coord-only Polygon Join, Abstention Gates,<br/>Approval-Gated H12 Feature Table"]
        L1 --> GWL_EXP --> ST3
        L2 --> ST3
        L3 -.->|"Optional / Unverified"| ST3
        NWDP -.->|"Manual Supp. Only"| ST3
        ST2 --> ST4
        ST3 --> ST4
    end

    subgraph S4["4. Modeling & Scientific Evaluation (M9–M12)"]
        MOD["model3_classification/<br/>District-Grouped Spatial CV +<br/>Chronological Holdouts"]
        EVAL["Metrics: Macro-F1, Balanced Acc,<br/>Critical & OE Recall, Confusion Matrix"]
        ST4 --> MOD --> EVAL
    end
```

---

## 3. Temporal Causality & Leakage Prevention (`H12`)

A model predicting year $T$ (`31 March T`) must **never** see observations after $C(T) = \text{31 March } T-1$, nor training labels that had not yet been published at a simulated chronological backtest cutoff $C(T^*)$.

```mermaid
flowchart LR
    W["Look-Back Window<br/>1 Apr T-2 .. 31 Mar T-1<br/>(365 days; 366 in T=2025)"] --> C["Prediction Cutoff C(T)<br/>31 March T-1<br/>(No obs_time > C(T))"]
    C --> G["12-Month Forecast Gap<br/>(Zero environmental features<br/>from Apr T-1 .. Mar T)"]
    G --> TGT["Target Reference Date<br/>31 March T<br/>Official GEC Category y(u,T)"]
```

### H12 Target Years & Publication-Date Rules
| Target Year $T$ | Cutoff $C(T)$ | Look-Back Window | Expected Days | Earliest CGWB Posting (`MP/OD/RJ`) | Strict Chronological Training Rule |
|---|---|---|---:|---|---|
| **2022** | `2021-03-31` | `2020-04-01 .. 2021-03-31` | 365 | `2023-06-07` | No prior H12 labeled year exists at `2021-03-31` |
| **2023** | `2022-03-31` | `2021-04-01 .. 2022-03-31` | 365 | `2024-02-20` | `2022` posted `2023-06-07` (`> 2022-03-31`), so excluded at $C(2023)$ |
| **2024** | `2023-03-31` | `2022-04-01 .. 2023-03-31` | 365 | `2025-01-10` | `2022` posted `2023-06-07` (`> 2023-03-31`), excluded at $C(2024)$ |
| **2025** | `2024-03-31` | `2023-04-01 .. 2024-03-31` | **366** *(leap)* | `2026-01-02` | `2022` (`2023-06-07`) & `2023` (`2024-02-20`) are published $\le C(2025)$ |

---

## 4. Core Engineering Invariants (Read Before Editing Code)

1. **Zero Target Leakage (`FORBIDDEN_PREDICTOR_PREFIXES`):** Never include `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, or `future_*` in feature tables. Persistence baselines (`persistence_prior_label`) are evaluated separately and strictly require `label_posted <= C(T)`.
2. **Groundwater Datum & Mode Separation:**
   - **Depth below ground** (`GGZ`, `HGZ` in `m`) and **Elevation AMSL** (`MS4`, `MSL` in `m`) are physically incompatible and **never pooled** (`step3_v3_corrections.check_feature_codes()`).
   - **Never apply depth cutoffs (`abs(v) > 500`) to AMSL elevations** (valid plateaus exceed 500 m; AMSL bounds are `[-10, 6000]` m).
   - **Never apply blind `abs()` to `GGZ`/`HGZ`:** verify sign convention per agency/code (`GGZ < 0` normalized; positive `GGZ` and negative `HGZ` flagged `SIGN_AMBIGUOUS`).
   - **Manual** and **Telemetric** readings are kept in separate feature groups (`0` proven physical well-overlap across code namespaces).
   - `627` Rajasthan `CONFLICT_FLAGGED` rows remain quarantined.
3. **Rainfall Measurement & Zero-Day Contract:**
   - Only `MPS` (`MANUAL-Rainfall - SRG`, explicit `0.0 mm` dry days) is approved as the primary daily series. **A missing day is `NaN`, never `0.0 mm`.**
   - NWDP Rainfall (`zeros absent`) and `data/processed/manual/` (misnamed telemetric duplicates of NWDP) are **excluded**.
   - Running/accumulated counters (`GPC`, `IPC`) and unverified-interval telemetry (`GPR`, `MPM`) are excluded from daily sums.
   - Deduplicate `MPS` on the qualified key `(state, agency, acquisition_mode, stationCode, dataTime, datatypeCode)` and quarantine differing values rather than averaging.
4. **Coordinate-Only Geographic Matching (`step4_h12_dataset.py`):**
   - Stations are assigned to `BLOCK` polygons strictly by validated `(latitude, longitude)` coordinates (rejecting `(0,0)`, `lat == lon`, swapped, out-of-range, or out-of-state points). **Never** use the API query's partition state name as location evidence.
   - Missing/insufficient unit coverage triggers `ABSTAIN_INSUFFICIENT_DATA` rather than silent zero-filling.
5. **Atomic Compressed Exports:** All `.jsonl.gz` / `.csv.gz` exports must write to `.part`, flush/close, pass `verify_gzip_file()` (stream-read to EOF), and atomically swap via `os.replace()`.
6. **Approval-Gated Builds:** `offline_followup/step4_h12_dataset.py qa` runs dry-run feasibility; `build` refuses to emit final training datasets unless `config/step4_h12_operator_decisions.json` records explicit `APPROVED` decisions.

---

## 5. Repository Layout

```text
E:\classification
├── config/                     # Reproducible JSON configs (queues, parallel pacing, authorizations, project.json)
├── collection_parallel/        # Shared India-WRIS rate limiter, process locks & RAM/disk safety guards
├── level1_groundwater/         # M2/M3 GWL collector (m3_collect.py, collect_nationwide.py) & R01/R02 reconciliation
├── level2_rainfall/            # M4 Rainfall collector (collect_rainfall.py) & atomic partition exporter
├── level3_evapotranspiration/  # M5 ET collector (collect_et.py) & district coverage audits
├── level_nwdp_bulk/            # NWDP CKAN bulk downloader, MD5 verifier & overlap auditor
├── level4_labels/              # M6 CGWB/state PDF parsers (list_parser.py), conflict audit & label merger
├── level4_geography/           # M7 LGD crosswalks, Bharat Maps polygons & geometry_check.py
├── level4_features/            # M8 feature schemas, alignment & builder modules
├── offline_followup/           # Step 2–4 curation, QA, H12 dataset pipeline & regression tests
├── model3_classification/      # M9–M12 classification models, baselines & evaluation
├── tools/                      # Foundation & audit verifiers (verify_m0.py, verify_m1.py, run_m1_audit.py)
├── docs/
│   ├── decisions/              # ADRs (ADR-0001 .. ADR-0017)
│   ├── handoffs/               # Implementation handoffs & Step 1–3 technical reports
│   └── milestone_reports/      # Independent verification reports (ADR-0013)
├── data/                       # Git-ignored (raw, interim, processed, checkpoints, audits); schemas/READMEs tracked
├── logs/                       # Git-ignored execution logs & locks
└── models/                     # Git-ignored trained model artifacts
```

---

## 6. Developer Onboarding & Verification Commands

### Environments
- **Primary runtime (`.venv`):** Python `3.13.14` (64-bit) backed by workspace-local `.python313/` ([ADR-0002](docs/decisions/ADR-0002-workspace-local-python.md)).
- **Geometry runtime (`.venv_geo`):** Isolated environment with `shapely` and `pyproj` for polygon validation.
- **ML runtime (`.venv_ml`):** Isolated environment for training and serving Model 3 (scikit-learn, pandas, NumPy, matplotlib, joblib, FastAPI, uvicorn); pinned in [`config/requirements_ml.txt`](config/requirements_ml.txt).

### Verification Playbook
```powershell
# 1. Activate workspace virtual environment
.venv\Scripts\Activate.ps1

# 2. Foundation & audit checks
python tools\verify_m0.py
python tools\verify_m1.py

# 3. Run all unit & regression test suites
python -m unittest discover -s tools/tests -t . -v
python -m unittest discover -s level4_labels/tests -t . -v
python -m unittest discover -s level4_geography/tests -t . -v
python -m unittest discover -s level4_features/tests -t . -v
python -m unittest discover -s offline_followup/tests -t . -v

# 4. Run Step 4 station QA & feasibility dry-run (read-only on all inputs)
python -B -m offline_followup.step4_h12_dataset qa

# 5. Level 1: re-validate a checkpoint backup, and re-verify the Rajasthan rainfall export (both read-only)
python -B tools\level1_backup_checkpoints.py --verify data_backup\<timestamp>
python -B tools\level1_verify_rainfall_export.py --state Rajasthan
```

---

## 7. Project Status & Multi-Agent Governance

### Where the project stands (2026-12-10, after Level 1)
- **Data has been collected.** India-WRIS, 1 January 2020 to late 2026, five states (Madhya Pradesh, Odisha,
  Rajasthan, Tamil Nadu, Kerala): **29,209,952 groundwater readings**, **57,565,887 rainfall records** and 319,173
  evapotranspiration records (about 87 million in all), from about 186,000 API requests. Collection is finished;
  documented gaps remain (551 groundwater windows, 55 rainfall windows outside the pilot).
- **Collection is closed.** The interrupted groundwater gap retry (run 477) is recorded ABANDONED by operator
  decision; no further collection is authorized, and all 42 M3 authorization records are CLOSED (ADR-0018).
- **Backed up.** Every SQLite checkpoint has a validated online backup in `data_backup/<timestamp>/`
  (git-ignored). A verified copy of that backup is in the user's local OneDrive folder (`AquaViz_backup/`; cloud sync to be confirmed); `data\raw\`
  (about 41 GB) still has no copy off this physical disk.
- **Labels and geography** (Step 2) and **environmental QA** (Step 3) passed independent review with conditions.
- **H12 dataset** (Step 4): builder implemented; operator approvals recorded on 2026-12-10; the feature table
  has not been built yet, and Step 4 still needs independent verification.
- **Models:** trained and evaluated in Levels 3–5 (2026-12-11); see *Model 3 classifier* below.
- Details: [`docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md`](docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md) and
  [`docs/handoffs/AQUAVIZ_PROJECT_STATUS_REPORT_20261210.md`](docs/handoffs/AQUAVIZ_PROJECT_STATUS_REPORT_20261210.md).

### Model 3 package (Levels 2–7E, 2026-12-11)
- **Deployed package:** [`models/model3_h12_v2/`](models/model3_h12_v2/MODEL_CARD.md),
  `classification-h12-v2-persistence-changerisk`. **It returns the last published official category
  (persistence) plus a change-risk score.** No learned model beat persistence: the Level 7D selected model
  (`random_forest|two_stage|none`, with the published prior as an input under ADR-0019) tied persistence in
  development (macro-F1 0.847 vs 0.845) and lost the 2024 rolling backtest (0.001 vs 0.920, see the model card).
  Scope: Madhya Pradesh / Odisha / Rajasthan BLOCKs; refit on 802 BLOCK-years 2022–2024. Without a published prior
  it abstains. **It is not an official CGWB/GEC assessment.** Read the [model card](models/model3_h12_v2/MODEL_CARD.md).
- **Superseded:** [`models/model3_h12_v1/`](models/model3_h12_v1/MODEL_CARD.md) (`classification-h12-v1`, environmental
  features only; 2025 macro-F1 0.558 vs persistence 0.861). Kept unchanged for audit and still loadable.
- **Numbers:** [`reports/FINAL_MODEL_REPORT.md`](reports/FINAL_MODEL_REPORT.md) (accuracy next to macro-F1 and
  persistence in every table), [`reports/sih_slide_numbers.md`](reports/sih_slide_numbers.md),
  [`reports/level7_results.md`](reports/level7_results.md).
- **Inference:** `model3_classification/src/predict.py` (`load_classifier`; default v2), or the HTTP API:
  ```powershell
  .venv_ml\Scripts\python.exe -m uvicorn model3_classification.api.app:app --host 127.0.0.1 --port 8000
  # POST /classify {"geography": {...}, "target_year": 2026,
  #                 "prior": {"category": "Safe", "assessment_year": 2024, "available_date": "2025-01-15"} | null,
  #                 "features": {...26 numeric v2 names...}}; GET /health
  ```
  A prior published after the cutoff C(T) = 31 March T-1 is refused (HTTP 422); no prior returns
  `ABSTAIN_NO_PUBLISHED_PRIOR`; states outside the pilot return `ABSTAIN_OUT_OF_SCOPE`. Set `AQUAVIZ_MODEL3_DIR`
  to `models/model3_h12_v1` to serve v1.
- **Rebuild / test:** v2 `.venv_ml\Scripts\python.exe -m model3_classification.src.h12_level7e_package train|card|report`
  (v1: `h12_level5_package`); `.venv_ml\Scripts\python.exe -m unittest discover -s model3_classification/tests -t . -v`.
- Handoffs: [`LEVEL2_DATASET`](docs/handoffs/LEVEL2_DATASET.md), [`LEVEL3_BASELINES`](docs/handoffs/LEVEL3_BASELINES.md),
  [`LEVEL4_IMPROVE_VALIDATE`](docs/handoffs/LEVEL4_IMPROVE_VALIDATE.md), [`LEVEL5_PACKAGING`](docs/handoffs/LEVEL5_PACKAGING.md),
  [`LEVEL7C_FEATURES_V2`](docs/handoffs/LEVEL7C_FEATURES_V2.md), [`LEVEL7D_MODEL_V2`](docs/handoffs/LEVEL7D_MODEL_V2.md),
  [`LEVEL7E_PACKAGE_V2`](docs/handoffs/LEVEL7E_PACKAGE_V2.md).

### Milestone Register (`MILESTONES.md`)
| Milestone | Status | Notes |
|---|---|---|
| **M0** — Project Foundation | `REVIEW PENDING` | Workspace, `.venv`, `AGENTS.md`/`CLAUDE.md`, `verify_m0.py` |
| **M1** — Existing Code & Data Reuse | `COMPLETED` | Read-only audit of legacy holdings (`verify_m1.py` PASS) |
| **M2** — Groundwater Collector Development | `COMPLETED` | Resumable checkpointed collector |
| **M3** — Nationwide Groundwater Collection | `IN PROGRESS` | Queues finished; `28,207,703`-row reconciled 5-state export; run 477 ABANDONED; 4,154 windows still pending |
| **M4** — Nationwide Rainfall Collection | `REVIEW PENDING` | Finished 2026-12-10; offline re-export verified against the checkpoint |
| **M5** — Nationwide Evapotranspiration Collection | `REVIEW PENDING` | Finished; ET meaning unverified, disabled for the pilot |
| **M6** — Official GEC Label Collection | `REVIEW PENDING` | Step 2 v2 labels; independent review CONDITIONAL PASS |
| **M7** — Geographic & Assessment-Unit Matching | `REVIEW PENDING` | 2017 BLOCK polygons, strict point-in-polygon (S4-D2) |
| **M8** — Cleaning & Feature Engineering | `IN PROGRESS` | Step 3 QA done; Step 4 H12 builder approved, not yet built |
| **M9–M12** — Training, Improvement, Validation, Packaging | `REVIEW PENDING` | Levels 3–5 verified CONDITIONAL PASS (Level 6 demo not yet verified); Levels 7C–7E (v2 features, v2 models, v2 package = persistence + change-risk) not yet verified; M11 independence criterion not met |

REVIEW PENDING means implemented and awaiting independent verification plus the user's authorization.

### Governance Rules ([AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md) / [DATA_POLICY.md](DATA_POLICY.md))
- **Independent Verification ([ADR-0013](docs/decisions/ADR-0013-claude-code-verification-workflow.md)):** Every implementation session hands off to a separate, fresh read-only verification session before operator approval.
- **Immutability:** `data/raw/` and `data/checkpoints/*.sqlite` are never manually edited or overwritten. The one
  recorded exception is the operator-authorized Level 1 change of `runs.run_id = 477` to `ABANDONED` in
  `groundwater.sqlite` (one row; backed up first; see `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md`).
- **Read-Only Legacy Paths:** `E:\Aqua`, `E:\MODEL`, `E:\classification model`, `D:\AquaViz_*`, and `D:\ML_data` are strictly read-only.
- **No Secrets in Git:** `.env`, credentials, tokens, `*.sqlite`, and large data/model binaries are excluded by [.gitignore](.gitignore).
