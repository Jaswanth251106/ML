# AquaViz Model 3 — Groundwater Status Classification

[![Python 3.13](https://img.shields.io/badge/Python-3.13.14-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI%20%2F%20uvicorn-009688?logo=fastapi&logoColor=white)](model3_classification/api/app.py)
[![Horizon H12](https://img.shields.io/badge/Forecast%20Horizon-H12%20(12--Month)-1f6feb)](docs/decisions/ADR-0017-step1-approved-pilot-prediction-contract.md)
[![Pilot Scope](https://img.shields.io/badge/Pilot%20Scope-MP%20%7C%20Odisha%20%7C%20Rajasthan-2ea44f)](models/model3_h12_v2/MODEL_CARD.md)
[![Governance](https://img.shields.io/badge/Status-Pilot%20%7C%20Review%20Pending-d97706)](MILESTONES.md)

**Leakage-controlled, checkpointed 12-month-ahead (`H12`) research and screening pipeline for forecasting official Indian Central Ground Water Board (CGWB) / Ground Water Estimation Committee (GEC) groundwater stress categories.**

> [!IMPORTANT]
> **Not an Official Assessment:** Outputs from this repository are screening aids only and **must not** be used in place of official CGWB / GEC Dynamic Ground Water Resources assessments.
>
> **Key Scientific Outcome:** Across environmental-only (`v1`) and prior-augmented (`v2`) experiments, **no learned model outperformed simply repeating the last published official category (persistence)** on held-out years. Accordingly, the default packaged classifier ([`classification-h12-v2-persistence-changerisk`](models/model3_h12_v2/MODEL_CARD.md)) returns the publication-gated **persistence** category alongside an unvalidated **change-risk** screening score, and abstains (`ABSTAIN_NO_PUBLISHED_PRIOR` / `ABSTAIN_OUT_OF_SCOPE`) when prerequisites are unmet.

---

## Table of Contents

- [1. Problem Formulation & H12 Prediction Contract](#1-problem-formulation--h12-prediction-contract)
- [2. End-to-End System Architecture](#2-end-to-end-system-architecture)
- [3. Data Inventory & Collection Summary](#3-data-inventory--collection-summary)
- [4. Packaged Models, Benchmarks & Key Findings](#4-packaged-models-benchmarks--key-findings)
- [5. Inference, HTTP API & Colab Demo](#5-inference-http-api--colab-demo)
- [6. Core Engineering & Scientific Invariants](#6-core-engineering--scientific-invariants)
- [7. Repository Structure](#7-repository-structure)
- [8. Environments, Setup & Verification](#8-environments-setup--verification)
- [9. Governance, Milestones & Documentation Index](#9-governance-milestones--documentation-index)

---

## 1. Problem Formulation & H12 Prediction Contract

AquaViz Model 3 formulates groundwater stress screening as a **supervised four-class classification problem** over official administrative assessment units ([`PROJECT_SCOPE.md`](PROJECT_SCOPE.md), [`ADR-0017`](docs/decisions/ADR-0017-step1-approved-pilot-prediction-contract.md))—never a depth regression or threshold-derived label proxy:

| Target Class | Official GEC Stage of Extraction | Operational Meaning |
|---|---|---|
| **Safe** | $\le 70\%$ | Sustainable extraction |
| **Semi-Critical** | $> 70\%$ to $90\%$ | Moderate stress; monitoring required |
| **Critical** | $> 90\%$ to $100\%$ | High stress; near full recharge utilization |
| **Over-Exploited** | $> 100\%$ | Extraction exceeds annual extractable recharge |

### Temporal Causality (`H12` Horizon)

For a target assessment year $T$ (reference date `31 March T`), the prediction cutoff is **$C(T) = \text{31 March } T-1$**. Features may use only environmental observations and officially published priors available on or before $C(T)$:

```mermaid
flowchart LR
    W["Look-Back Window<br/>1 Apr T-2 .. 31 Mar T-1<br/>(365 days; 366 in T=2025)"] --> C["Prediction Cutoff C(T)<br/>31 March T-1<br/>(No obs_time > C(T))"]
    C --> G["12-Month Forecast Gap<br/>(Zero environmental features<br/>from Apr T-1 .. Mar T)"]
    G --> TGT["Target Reference Date<br/>31 March T<br/>Official GEC Category y(u, T)"]
```

### Approved Pilot Scope & Availability Rules ([`ADR-0017`](docs/decisions/ADR-0017-step1-approved-pilot-prediction-contract.md), [`ADR-0019`](docs/decisions/ADR-0019-prior-category-and-v2-features.md))

- **Forecast Horizon:** **H12** (12-month-ahead forecast).
- **Target Years:** `2022, 2023, 2024, 2025` (`2020` excluded due to `2020-01-01` collection start; `2021` absent in CGWB national series).
- **Pilot Geography (H12 pilot, Levels 1–7E; not the ALL-INDIA tiers of ADR-0020, which cover all 36 states/UTs as A 25 / B 2 / C 9; see the v3 package below). Pilot Tier A:** Certified `BLOCK` assessment units in **Madhya Pradesh**, **Odisha**, and **Rajasthan** grounded to Bharat Maps `BM_BLOCK_2017` polygons (`2017` polygon-vintage caveat tracked explicitly).
  - **Tier Separation:** **Tier A** (strict point-in-polygon unit matches) and **Tier B** (`DISTRICT_ONLY` approximations) are **never pooled** in training or evaluation.
  - **Extended Audits (Unapproved for Main Modeling):** **Kerala** (`416` certified `BLOCK` rows audited in [`LEVEL8A_KERALA_REVIEW.md`](docs/handoffs/LEVEL8A_KERALA_REVIEW.md)) is reported separately; **Tamil Nadu** (`4,509` Firka/Taluk rows) is **BLOCKED** at Requirement 1 because no legally downloadable official village/firka polygon layer is available ([`LEVEL8B_TAMIL_NADU_FIRKAS.md`](docs/handoffs/LEVEL8B_TAMIL_NADU_FIRKAS.md)).
- **Publication-Gated Priors (`ADR-0019`):** `prior_published_category` is permitted in `v2` only when its approved public availability date satisfies $\text{availability}(u, A^*) \le C(T)$ ([`config/label_availability_approved.json`](config/label_availability_approved.json)):
  - `2017`: `UNKNOWN` (stays `MISSING` and never enters priors)
  - `2020`: `2022-01-31` (Economic Survey 2021–22 citation; `PRIOR-ONLY` role, never target)
  - `2022`: `2022-11-09` (PIB PRID 1874808; revised from `2023-06-07` in Level 7A)
  - `2023–2025`: Step 2 v2 verified CGWB catalogue posting dates (`2024-02-20`, `2025-01-10`, `2026-01-02` for pilot states)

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
        COV["Static & Gridded Covariates<br/>level7c_features/static_download.py (WorldPop, WorldCover)<br/>level7b_more_data/ (IMD 0.25 deg, local working tree)"]
        API --> L1
        API --> L2
        API --> L3
    end

    subgraph S2["2. Official Labels & Geographic Grounding (M6 / M7 / Step 2 / Level 8)"]
        PDF["CGWB & State GWRA PDFs<br/>(2017, 2020, 2022–2025)"]
        M6["level4_labels/<br/>list_parser.py, correct_labels.py<br/>Stage-Category Conflict Audit"]
        M7["level4_geography/<br/>LGD Crosswalks + BM_BLOCK_2017<br/>validate_geometry.py"]
        ST2["offline_followup/step2_build.py<br/>& step2_v2_publication.py"]
        L8["level8a_kerala_review/ (Kerala Audit)<br/>level8b_tn_firkas/ (TN Blocked Gate)"]
        PDF --> M6 --> ST2
        M7 --> ST2
        ST2 --> L8
    end

    subgraph S3["3. Environmental QA & Causal H12 Feature Engineering (Step 3–4 / Level 7C)"]
        GWL_EXP["Reconciled GWL Export<br/>(28,207,703 rows, 5 states)"]
        ST3["offline_followup/step3_env_qa_v2.py<br/>& step3_v3_corrections.py<br/>Datum/Sign QA, MPS Quarantine, SHA-256"]
        ST4["offline_followup/step4_h12_dataset.py<br/>Strict Point-in-Polygon, Abstention Gates,<br/>Approval-Gated v1 Tables (16 features)"]
        L7C["level7c_features/build_v2.py<br/>Sen's Slopes, State-Year Z-Scores,<br/>WorldCover, WorldPop, Prior (26 v2 inputs)"]
        L1 --> GWL_EXP --> ST3
        L2 --> ST3
        L3 -.->|"Disabled (Unverified Units)"| ST3
        NWDP -.->|"Excluded (Zero-Day Gap)"| ST3
        ST2 --> ST4
        ST3 --> ST4
        COV --> L7C
        ST4 --> L7C
    end

    subgraph S4["4. Modeling, Evaluation, Packaging & Serving (M9–M12 / Levels 3–7E)"]
        L34["model3_classification/src/<br/>h12_level3.py, h12_level4.py<br/>(v1 Environmental Models)"]
        L7D["level7d_model/model_v2.py<br/>Hash-Pinned Rule, Nested District CV,<br/>Rolling Test vs Persistence"]
        PKG["models/model3_h12_v2/ (Default)<br/>models/model3_h12_v1/ (Superseded)"]
        SERVE["model3_classification/src/predict.py<br/>FastAPI (/classify, /health) &<br/>notebooks/aquaviz_model3_demo.ipynb (v1)"]
        ST4 --> L34 --> PKG
        L7C --> L7D --> PKG
        PKG --> SERVE
    end
```

---

## 3. Data Inventory & Collection Summary

Live India-WRIS collection closed on **2026-12-10**: all 42 M3 authorization records are `CLOSED`, interrupted groundwater run 477 is recorded `ABANDONED` ([`LEVEL1_RUN_477_ABANDONED.md`](docs/handoffs/LEVEL1_RUN_477_ABANDONED.md)), and every SQLite checkpoint has a validated online backup in `data_backup/` (git-ignored).

| Source / Dataset | Scope & Volume | Status & Key Caveats |
|---|---|---|
| **India-WRIS Groundwater (`M3`)** | **29,209,952** verified readings across 5 states (`MP, OD, RJ, TN, KL`); **28,207,703**-row reconciled export | `IN PROGRESS` (collection closed; `627` RJ `CONFLICT_FLAGGED` rows quarantined; `551` gap windows documented, `498` in pilot states; `3,598` `PENDING` / `556` `RETRY_PENDING` windows remain unclosed) |
| **India-WRIS Rainfall (`M4`)** | **57,565,887** records across 5 states (`17,258,005` in Rajasthan) | `REVIEW PENDING` (only `MPS` manual daily totals approved as primary series; `55` non-pilot `REVIEW_REQUIRED` windows not retried) |
| **India-WRIS ET (`M5`)** | **319,173** records (`~165` districts, ending `2025-06-30`) | `REVIEW PENDING` (**disabled** for pilot—units and actual-vs-reference ET semantics unverified) |
| **Official GEC Labels (`M6`)** | **8,870** official rows (`2022–2025`, 5 states); **2,183** certified pilot `BLOCK` rows (`MP 994, OD 836, RJ 353`); plus `2017`/`2020` priors | `REVIEW PENDING` (Step 2 v2 `CONDITIONAL PASS`; RJ 2023 & MP 2025 source conflicts excluded; Kerala `416` rows audited separately in Level 8A) |
| **H12 v1 Feature Tables (`Step 4 / Level 2`)** | `GWL_ONLY`: `1,165` rows (`803` dev + `362` test); `PRIMARY`: `233` rows (`181` dev + `52` test); `MANUAL_GE2`: `367` rows (`303` dev + `64` test) | `BUILT_PENDING_INDEPENDENT_VERIFICATION` (16 predictors in `MANUAL_GE2`/`PRIMARY`, 12 in `GWL_ONLY`; Level 2 verified `CONDITIONAL PASS`) |
| **H12 v2 Feature Tables (`Level 7C`)** | `1,462` rows across `MP, OD, RJ, KL` (`1,165` MP/OD/RJ without Kerala; `802` fit-eligible `2022–2024` as of `C(2026)`), `28` predictors (`26` numeric in v2 package) | `REVIEW PENDING` (adds Sen's slopes, state-year z-scores, `prior_published_category`, WorldPop 2020, ESA WorldCover 2020/2021; IMD 0.25° rainfall in `GWL_IMD_PRIMARY` flagged `FEATURE_PENDING_AVAILABILITY` per `ADR-0019` D3) |

> [!NOTE]
> **Git-Tracked vs. Local Git-Ignored Data:** Raw archives (`data/raw/`, ~41 GB across 387k+ files), SQLite checkpoints (`data/checkpoints/`), processed feature tables (`data/processed/`), logs (`logs/`), and backups (`data_backup/`) are excluded by [`.gitignore`](.gitignore). The Git repository tracks all source code, configs, ADRs, handoffs, evaluation reports/figures, the Colab bundle ([`demo_bundle.zip`](demo_bundle.zip)), and both packaged models ([`models/model3_h12_v1/`](models/model3_h12_v1/) and [`models/model3_h12_v2/`](models/model3_h12_v2/)).

---

## 4. Packaged Models, Benchmarks & Key Findings

All evaluation tables follow the scientific evaluation policy ([`AGENTS.md`](AGENTS.md)): reporting **Macro-F1**, **Balanced Accuracy**, **Accuracy**, **Critical-class Recall** (only where support $\ge 10$), and **district-grouped spatial / chronological generalization** alongside **persistence** (never regression $R^2$).

### Packaged Artifacts

> **Use v3.0.1; v3.0 (fb722ba) predates the persistence decision.**

| Package | Version ID | Role & Decision | Scope & Inputs | Status |
|---|---|---|---|---|
| **v3 (Default)** | [`classification-allindia-v3`](models/model3_allindia_v3/MODEL_CARD.md) | Returns the **last published official category (persistence) in every tier**. **Tier A** adds the change-risk score of `rf\|none`; that model lost to persistence on the one-shot (not blind) 2025 test: macro-F1 0.630 vs 0.798. Its change PR-AUC is 0.376 vs 0.071 in development and 0.173 vs 0.080 on 2025. This was an operator decision of 2026-12-12, taken **post hoc**. **Tier B**: persistence, no gridded model beat it. **Tier C**: official history only, no evaluated model ([`FINAL_MODEL_REPORT.md`](reports/FINAL_MODEL_REPORT.md)) | Every official unit of every state's latest assessment ([`units.csv`](models/model3_allindia_v3/units.csv)); fit on labels published by `2025-03-31`; frozen 2026 predictions in [`reports/prospective_2026/`](reports/prospective_2026/) | Active Default (`REVIEW PENDING`) |
| **v2 (Audit)** | [`classification-h12-v2-persistence-changerisk`](models/model3_h12_v2/MODEL_CARD.md) | Returns **last published official category (persistence)** + unvalidated **change-risk** score (`stage 1` of `random_forest\|two_stage\|none`) | MP, OD, RJ `BLOCK` units; refit on `802` rows (`2022–2024` as of `2025-03-31`); requires `prior` + `26` v2 numeric features | **SUPERSEDED** by v3 (kept byte-identical) |
| **v1 (Audit)** | [`classification-h12-v1`](models/model3_h12_v1/MODEL_CARD.md) | Ordinal (`Frank & Hall`) `HistGradientBoostingClassifier` trained on `MANUAL_GE2` environmental features only (`367` rows, `2022–2025`) | MP, OD, RJ `BLOCK` units; `16` v1 environmental features (no prior) | **SUPERSEDED** (kept byte-identical for audit) |

### Quantitative Results vs. Baselines ([`FINAL_MODEL_REPORT.md`](reports/FINAL_MODEL_REPORT.md), [`sih_slide_numbers.md`](reports/sih_slide_numbers.md))

| Evaluation Split | Rows | Method | Accuracy | Macro-F1 | Balanced Acc. | Critical Recall (Support) |
|---|---:|---|---:|---:|---:|---|
| **Level 7D Dev (Nested 5-fold District CV, 2022–2024)** | `803` | `random_forest \| two_stage \| none` (selected) | `0.961` | `0.853` *(mean fold `0.847`)* | `0.835` | `0.571` *(14)* |
| **Level 7D Dev (Nested 5-fold District CV, 2022–2024)** | `803` | `persistence` | `0.948` | `0.844` *(mean fold `0.845`)* | `0.801` | `0.571` *(14)* |
| **Level 7D Dev (Nested 5-fold District CV, 2022–2024)** | `803` | `state_majority` / `majority` | `0.877` / `0.750` | `0.441` / `0.214` *(fold `0.410` / `0.213`)* | — | — |
| **2024 Rolling Backtest** (`BACKTEST_2024_ONE_SHOT`, fit on `146` 2022 rows) | `477` | `persistence` | **`0.981`** | **`0.920`** | **`0.900`** | **`0.700`** *(10)* |
| **2024 Rolling Backtest** (`BACKTEST_2024_ONE_SHOT`, fit on `146` 2022 rows) | `477` | `selected model` *(fallback defect)* | `0.002` | `0.001` | `0.001` | `0.000` *(10)* |
| **2025 (`PREVIOUSLY_SEEN_ONCE_2025`, fit on `326` 2022–23 rows)** | `362` | `selected model` == `persistence` | `0.970` | `0.867` | `0.857` | `n<10` *(8)* |
| **Level 4 One-Shot 2025 (`MANUAL_GE2`, v1 environmental only)** | `64` | `v1 model` vs `persistence` | `0.781` vs **`0.953`** | `0.558` vs **`0.861`** | `0.567` vs **`0.854`** | `0.250` vs **`0.750`** *(4)* |

### Why Persistence Dominates & Documented Limitations

1. **Structural Hydrogeological Inertia & Rare Transitions:** Across `651` MP/OD/RJ development rows with an eligible prior, only **13** changed category (`8` in 2024, `11` in 2025). In Level 7D development, the selected two-stage model predicted 3 changes, `0` correct, and detected `0` of `13` true transitions.
2. **2024 Backtest & Two-Stage Fallback Defect:** Under approved label dates, the only rows published by $C(2024)$ are `2022` rows (`146`), none of which has a prior (`2017` is `UNKNOWN`; `2020` posted `2022-01-31` > $C(2022)$). `TwoStageClassifier.fit` fell back to predicting `CHANGE` (`1.0`) when zero fit rows had a prior, a defect exposed in the 2024 backtest. Fixed in ALL-INDIA Level 1 (stage 2 alone; regression test); the Level 7D results were not rerun ([`LEVEL7D_MODEL_V2.md`](docs/handoffs/LEVEL7D_MODEL_V2.md)).
3. **Environmental-Only Confounding (`v1`):** In Level 4 (`MANUAL_GE2`), environmental features alone predicted the **state** with balanced accuracy `0.745`, agreed with `state_majority` on `82.2%` of development rows, and ranked `gwl_manual_n_stations` (monitoring density, not hydrology) as top feature—which drove the Level 7C removal of station counts from predictors.
4. **Small Critical Support & Post-Hoc Choices:** Official `Critical` rows are scarce (`14` dev, `10` in 2024, `8` in 2025; `0` in Odisha). All post-hoc protocol adjustments across Levels 5–7E (choosing `MANUAL_GE2` for v1, proposing `ADR-0019`, revising the 2022 posting date, switching Level 7D to nested CV, and packaging `persistence + change-risk`) are explicitly logged in [`FINAL_MODEL_REPORT.md`](reports/FINAL_MODEL_REPORT.md) and [`models/model3_h12_v2/MODEL_CARD.md`](models/model3_h12_v2/MODEL_CARD.md).

---

## 5. Inference, HTTP API & Colab Demo

### FastAPI Service (`model3_classification/api/app.py`)

Launch the local inference server using the isolated `.venv_ml` environment (default package: `models/model3_allindia_v3`). Every `200` response follows the shared contract [`docs/contracts/aquaviz_model_response_v1.json`](docs/contracts/aquaviz_model_response_v1.json) (also used by the forecasting and recharge models):

```powershell
.venv_ml\Scripts\python.exe -m uvicorn model3_classification.api.app:app --host 127.0.0.1 --port 8000
```

- **v3 request** (`POST /classify`): `{"unit": {"unit_id": "LGD_BLOCK:1234", "state": "Bihar"}, "target_year": 2026, "features": {<30 environmental inputs: number | null>} | null}`. Tier A needs `features` (send `null` for each unknown value) and answers with persistence plus `change_risk`. Tier B answers with persistence. Tier C returns `OFFICIAL_HISTORY_ONLY` with the reason. Tiers A/B make no prediction without a four-class prior by C(T). They return `ABSTAIN_SALINE_PRIOR`, with the reason, when the last published assessment is Saline, and `ABSTAIN_NO_PUBLISHED_PRIOR` when none was published. The published prior is looked up by the server at C(T); any input named like a target-year SoE, stage, category, extraction, recharge or prior figure is refused with `422`. Legacy v1/v2 bodies (below) still work with `AQUAVIZ_MODEL3_DIR` and are wrapped into the same contract.
- **`GET /health`** — returns active `model_version`, `model_sha256`, `features` count (`26` for v2; `16` for v1), `classes`, and pilot `states` (`503` if model loading fails).
- **`POST /classify`** — strictly validates JSON payloads without Pydantic type coercion (string numbers like `"1.5"`, booleans, `NaN`/`Inf`, unknown keys, or a prior with `available_date > C(T)` are rejected with **HTTP `422`** `INVALID_INPUT`):

```json
{
  "geography": {
    "state": "Rajasthan",
    "block_lgd": "12345",
    "district_lgd_code": "101",
    "block_name": "Example Block",
    "district_name": "Example District"
  },
  "target_year": 2026,
  "prior": {
    "category": "Over-Exploited",
    "assessment_year": 2024,
    "available_date": "2025-01-10"
  },
  "features": {
    "gwl_manual_pre_monsoon_depth_m": 18.4,
    "gwl_manual_post_monsoon_depth_m": 15.2,
    "...": "all 26 Level 7C numeric v2 feature names (number or null)"
  }
}
```

- **Abstention Codes (HTTP `200`):**
  - `ABSTAIN_OUT_OF_SCOPE`: state is outside `Madhya Pradesh`, `Odisha`, or `Rajasthan` (including `Kerala`, pending Level 8A approval).
  - `ABSTAIN_NO_PUBLISHED_PRIOR`: `prior` is `null` in `v2` (never guesses without an eligible published prior).
  - `ABSTAIN_INSUFFICIENT_DATA`: minimum GWL/rainfall coverage gate unmet in `v1`.
- **Serving Legacy v1:** Set `AQUAVIZ_MODEL3_DIR=models/model3_h12_v1` before starting `uvicorn` (or pass `model_dir` to [`load_classifier`](model3_classification/src/predict.py)).

### Container: Render or Hugging Face Spaces (not deployed by the project)

[`Dockerfile`](Dockerfile) builds the API image from [`requirements-api.txt`](requirements-api.txt) (pinned to the versions in `models/model3_allindia_v3/metadata.json`); [`.dockerignore`](.dockerignore) is an allowlist, so no data folder enters the image.

```powershell
docker build -t aquaviz-model3:v3 .
docker run -p 7860:7860 aquaviz-model3:v3        # then GET http://127.0.0.1:7860/health
```

- **Render:** New → Web Service → connect the repository → Runtime *Docker* (Render reads the `Dockerfile`, sets `$PORT`; the image listens on it). Health check path `/health`.
- **Hugging Face Spaces:** create a Space with SDK *Docker*, push this repository's `Dockerfile`, `.dockerignore`, `requirements-api.txt`, `model3_classification/`, `models/model3_allindia_v3/` and `docs/contracts/`; Spaces serves port `7860` (the image default).
- Both are public endpoints: keep the disclaimer in every response (the contract requires it) and do not add any data folder to the image.

### Python Inference & Rebuild Commands

```powershell
# ALL-INDIA v3 (default): prospective freeze, package, map, demo, reports (ALL-INDIA Level 5)
.venv_ml\Scripts\python.exe -B -m allindia_l5.prospective features   # 2026 inputs; T=2025 rebuilt and checked vs Level 2
.venv_ml\Scripts\python.exe -B -m allindia_l5.prospective predict    # frozen reports/prospective_2026/ (never overwritten)
.venv_ml\Scripts\python.exe -B -m allindia_l5.prospective score --labels <2026 labels CSV> --published <date>   # once
.venv_ml\Scripts\python.exe -B -m allindia_l5.package build    # refuses if the package exists
.venv_ml\Scripts\python.exe -B -m allindia_l5.package amend    # done once: records the 2026-12-12 persistence decision
.venv_geo\Scripts\python.exe -B -m allindia_l5.export_geojson
.venv_ml\Scripts\python.exe -B -m allindia_l5.report
.venv_ml\Scripts\python.exe -B -m allindia_l5.demo bundle; .venv_ml\Scripts\python.exe -B -m allindia_l5.demo notebook; .venv_ml\Scripts\python.exe -B -m allindia_l5.demo check

# Python API (loads models/model3_allindia_v3 by default; verifies SHA-256 on load)
.venv_ml\Scripts\python.exe -c "from model3_classification.src.predict import load_classifier; clf = load_classifier(); print(clf.version, len(clf.features))"

# Rebuild v2 package, model card, and final reports from saved results
.venv_ml\Scripts\python.exe -m model3_classification.src.h12_level7e_package train
.venv_ml\Scripts\python.exe -m model3_classification.src.h12_level7e_package card
.venv_ml\Scripts\python.exe -m model3_classification.src.h12_level7e_package report
```

### Interactive Colab Demo (ALL-INDIA Level 5 — demonstrates `v3`)

[`notebooks/aquaviz_model3_demo.ipynb`](notebooks/aquaviz_model3_demo.ipynb) (pre-executed copy: [`aquaviz_model3_demo.executed.ipynb`](notebooks/aquaviz_model3_demo.executed.ipynb)) runs offline or in Google Colab against [`demo_bundle.zip`](demo_bundle.zip): the v3 package (SHA-256 verified), `predict.py`, the response contract and the metric table. It contains no raw data. For 40 golden units it shows the served category (persistence) and reproduces the frozen 2026 change risk. It shows one contract response per tier. `allindia_l5.demo check` executes it and requires its printed metrics to equal `reports/FINAL_MODEL_REPORT.md`.

---

## 6. Core Engineering & Scientific Invariants

1. **Zero Target Leakage (`FORBIDDEN_PREDICTOR_PREFIXES`):** Feature tables and inference payloads strictly forbid `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, and `future_*` (`prior_published_category` is the sole `ADR-0019` D1 allowlisted exception, gated by `available_date <= C(T)`).
2. **Groundwater Datum & Mode Separation:**
   - Depth below ground (`GGZ`, `HGZ`) and elevation AMSL (`MS4`, `MSL`) are physically incompatible and **never pooled** (`step3_v3_corrections.check_feature_codes()`).
   - Depth bounds (`abs(v) > 500`) are **never** applied to AMSL elevations (AMSL bounds `[-10, 6000]` m).
   - Sign conventions are verified per agency/code (`GGZ < 0` normalized; ambiguous signs flagged `SIGN_AMBIGUOUS`); `627` Rajasthan `CONFLICT_FLAGGED` rows remain quarantined.
   - **Manual** and **Telemetric** readings stay in separate feature groups (`0` proven well-overlap across code namespaces).
3. **Rainfall Measurement & Zero-Day Contract:** Only `MPS` (`MANUAL-Rainfall - SRG`, explicit `0.0 mm` dry days) is approved as the primary daily series. **A missing day is `NaN`, never `0.0 mm`.** NWDP rainfall (zeros absent), `GPC`/`IPC` counters, and unverified-interval telemetry (`GPR`, `MPM`) are excluded from daily sums.
4. **Coordinate-Only Geographic Matching:** Stations are assigned to `BM_BLOCK_2017` polygons strictly via validated `(latitude, longitude)` coordinates (rejecting `(0,0)`, `lat == lon`, swapped, or out-of-state points). API query state names are never used as location evidence.
5. **Immutable Raw Data & Atomic Checksummed Exports:** `data/raw/` and `data/checkpoints/*.sqlite` are never modified after ingestion (with the single documented exception of marking `runs.run_id = 477` `ABANDONED`). All compressed exports write to `.part`, verify gzip EOF (`verify_gzip_file()`), and atomically swap via `os.replace()`.
6. **Hash-Pinned, Approval-Gated Execution:** `step4_h12_dataset.py build` refuses without explicit `APPROVED` entries in [`config/step4_h12_operator_decisions.json`](config/step4_h12_operator_decisions.json); `level7d_model/model_v2.py` refuses unless [`reports/level7_selection_rule.md`](reports/level7_selection_rule.md) is committed in `HEAD` and matches pinned code/data SHA-256 digests.

---

## 7. Repository Structure

```text
E:\classification
├── config/                     # Reproducible JSON configs, queues, authorizations, requirements_ml.txt, project.json
├── collection_parallel/        # Shared India-WRIS cross-process pacer, OS file locks & source-safety gate
├── collection_pipeline.py      # Sequential / parallel collection coordinator (GWL -> RF -> ET)
├── level1_groundwater/         # M2/M3 GWL collector (m3_collect.py, collect_nationwide.py) & R01/R02 reconciliation
├── level2_rainfall/            # M4 Rainfall collector (collect_rainfall.py) & atomic partition exporter
├── level3_evapotranspiration/  # M5 ET collector (collect_et.py) & district coverage audits
├── level_nwdp_bulk/            # NWDP CKAN bulk downloader, MD5 verifier & overlap auditor
├── level4_labels/              # M6 CGWB/state PDF parsers (list_parser.py, correct_labels.py) & label merger
├── level4_geography/           # M7 LGD crosswalks, Bharat Maps polygons & geometry validation
├── level4_features/            # M8 feature schemas, alignment & builder modules
├── offline_preparation/        # Shared modeling gates, metrics & grouped CV split helpers
├── offline_followup/           # Steps 2–4 curation, datum/sign QA, H12 builder (step4_h12_dataset.py) & OCR tools
├── level7b_more_data/          # [Local working tree, pending commit] IMD 0.25 deg rainfall & H12 extension
├── level7c_features/           # Level 7C v2 feature builder, WorldPop/WorldCover zonal stats & EDA
├── level7d_model/              # Level 7D hash-pinned nested CV, rolling backtests & v2 model evaluation
├── level8a_kerala_review/      # Level 8A Kerala label/urban-unit/1-to-1 polygon audit & MAIN datasets
├── level8b_tn_firkas/          # Level 8B Tamil Nadu boundary source-search gate & TNGIS/G.O. table audit
├── model3_classification/      # M9–M12 v1/v2 training, packaging, strict predict.py, FastAPI app & Level 6 bundle builder
├── models/
│   ├── model3_h12_v2/          # Tracked default package (model.joblib, metadata.json, MODEL_CARD.md)
│   └── model3_h12_v1/          # Tracked superseded v1 package (kept byte-identical for audit)
├── notebooks/                  # Level 6 Colab demo notebook (raw & executed)
├── demo_bundle.zip             # Self-contained Level 6 demo bundle (v1)
├── reports/                    # Generated model reports, selection rules, EDA summaries & confusion/importance PNGs
├── tools/                      # Foundation & audit verifiers (verify_m0.py, verify_m1.py, backup & QA scripts)
├── docs/
│   ├── decisions/              # Architecture Decision Records (ADR-0001 .. ADR-0019)
│   ├── handoffs/               # Implementation handoffs & Step 1–4 / Level 1–8B reports
│   └── milestone_reports/      # Independent verification reports (ADR-0013)
├── data/                       # Git-ignored (raw, interim, processed, checkpoints, audits); schemas/READMEs tracked
├── data_backup/                # Git-ignored validated online SQLite checkpoint backups
├── logs/                       # Git-ignored execution logs & process locks
└── Manual/                     # Git-ignored manually downloaded portal files
```

---

## 8. Environments, Setup & Verification

### Isolated Virtual Environments

| Environment | Base / Packages | Purpose |
|---|---|---|
| **`.venv`** | Workspace-local `.python313/` (`Python 3.13.14` 64-bit, [`ADR-0002`](docs/decisions/ADR-0002-workspace-local-python.md)), stdlib only | Collectors, M0/M1 verifiers, label/geography prep, pipeline tests |
| **`.venv_geo`** | `shapely>=2.0`, `pyproj>=3.6`, `pyarrow` | Polygon geometry validation, Step 4 / Level 7C / Level 8A spatial joins |
| **`.venv_ml`** | Pinned in [`config/requirements_ml.txt`](config/requirements_ml.txt) (`scikit-learn==1.10.0`, `pandas==3.1.2`, `numpy==2.5.5`, `fastapi==0.165.0`, `uvicorn==0.55.0`, `nbconvert==7.18.0`, `joblib==1.6.0`, `matplotlib==3.11.2`) | Model training, evaluation, packaging, FastAPI serving & notebook execution |

### Verification & Test Playbook

Run all commands from the repository root (`E:\classification`):

```powershell
# 1. Foundation & legacy-asset audit verifiers (read-only)
.venv\Scripts\python.exe tools\verify_m0.py
.venv\Scripts\python.exe tools\verify_m1.py

# 2. Core, collector, label, geography & curation test suites (.venv)
.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s level2_rainfall/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s level3_evapotranspiration/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s level4_labels/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s level4_geography/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s offline_followup/tests -t . -v
.venv\Scripts\python.exe -m unittest discover -s level8b_tn_firkas/tests -t . -v

# 3. Spatial & feature engineering test suites (.venv_geo)
.venv_geo\Scripts\python.exe -m unittest discover -s level4_features/tests -t . -v
.venv_geo\Scripts\python.exe -m unittest discover -s level7c_features/tests -t . -v
.venv_geo\Scripts\python.exe -m unittest discover -s level8a_kerala_review/tests -t . -v

# 4. ML, modeling, packaging & FastAPI test suites (.venv_ml)
.venv_ml\Scripts\python.exe -m unittest discover -s model3_classification/tests -t . -v
.venv_ml\Scripts\python.exe -m unittest discover -s level7d_model/tests -t . -v

# 5. Read-only QA & integrity checks
.venv\Scripts\python.exe -B -m offline_followup.step4_h12_dataset qa
.venv\Scripts\python.exe -B tools\level1_backup_checkpoints.py --verify data_backup\<timestamp>
.venv\Scripts\python.exe -B tools\level1_verify_rainfall_export.py --state Rajasthan
```

---

## 9. Governance, Milestones & Documentation Index

### Milestone Register ([`MILESTONES.md`](MILESTONES.md) / [`config/project.json`](config/project.json))

| ID | Milestone | Status | Notes |
|---|---|---|---|
| **M0** | Project Foundation | `REVIEW PENDING` | Workspace, `.venv`, `AGENTS.md`/`CLAUDE.md`, `verify_m0.py` (`PASS`) |
| **M1** | Existing Code and Data Reuse | `COMPLETED` | Read-only audit of legacy holdings (`verify_m1.py` `PASS`) |
| **M2** | Groundwater Collector Development | `COMPLETED` | Operational completion; comprehensive final review open |
| **M3** | Nationwide Groundwater Collection | `IN PROGRESS` | `28,207,703`-row reconciled 5-state export; Run 477 `ABANDONED`; `4,154` pending/retry windows |
| **M4** | Nationwide Rainfall Collection | `REVIEW PENDING` | Finished `2026-12-10` (`57,565,887` rows); Rajasthan export verified against checkpoint |
| **M5** | Nationwide Evapotranspiration Collection | `REVIEW PENDING` | Finished (`319,173` rows); ET semantics unverified, disabled for pilot |
| **M6** | Official GEC Label Collection | `REVIEW PENDING` | Step 2 v2 labels (`8,870` rows); independent review `CONDITIONAL PASS` |
| **M7** | Geographic and Assessment-Unit Matching | `REVIEW PENDING` | `BM_BLOCK_2017` polygons, strict point-in-polygon (`S4-D2`); TN Firka boundaries `BLOCKED` |
| **M8** | Cleaning and Feature Engineering | `IN PROGRESS` | Step 3 QA `CONDITIONAL PASS`; Step 4 & Level 7C tables built (`REVIEW PENDING`) |
| **M9** | Baseline Classification Training | `REVIEW PENDING` | Level 3 (`7399280`) verified `CONDITIONAL PASS` |
| **M10** | Model Improvement | `REVIEW PENDING` | Level 4 verified `CONDITIONAL PASS`; Level 7D v2 evaluation pending verification |
| **M11** | Independent Model Validation | `REVIEW PENDING` | Level 4 2025 one-shot scored; **M11 independence criterion not met** (same session as M9/M10) |
| **M12** | Model Packaging and Integration | `REVIEW PENDING` | Level 5 (`v1`) verified `CONDITIONAL PASS`; Level 6 (Colab) & Level 7E (`v2`) pending verification |

> `REVIEW PENDING` means implemented and awaiting independent verification ([`ADR-0013`](docs/decisions/ADR-0013-claude-code-verification-workflow.md)) plus operator authorization before transitioning to `COMPLETED`.

### Multi-Agent & Data Policy Summary

- **Independent Verification ([`ADR-0013`](docs/decisions/ADR-0013-claude-code-verification-workflow.md)):** Every implementation session hands off to a fresh, read-only verification session before operator approval.
- **Read-Only Legacy Boundaries ([`AGENTS.md`](AGENTS.md), [`CLAUDE.md`](CLAUDE.md)):** Older AquaViz holdings (`E:\Aqua`, `E:\MODEL`, `E:\classification model`, `D:\AquaViz_*`, `D:\ML_data`) are strictly read-only.
- **No Secrets in Git ([`DATA_POLICY.md`](DATA_POLICY.md)):** Credentials, `.env` files, `*.sqlite` checkpoints, raw archives, and large binaries stay excluded via [`.gitignore`](.gitignore).

### Key Technical Documents

- **Governance & Policy:** [`AGENTS.md`](AGENTS.md) · [`CLAUDE.md`](CLAUDE.md) · [`DATA_POLICY.md`](DATA_POLICY.md) · [`PROJECT_SCOPE.md`](PROJECT_SCOPE.md) · [`MILESTONES.md`](MILESTONES.md)
- **Key Architecture Decisions:** [`ADR-0017` (H12 Contract)](docs/decisions/ADR-0017-step1-approved-pilot-prediction-contract.md) · [`ADR-0018` (Post-Collection Rules)](docs/decisions/ADR-0018-level1-remediation-and-post-collection-foundation-rules.md) · [`ADR-0019` (Prior & v2 Covariates)](docs/decisions/ADR-0019-prior-category-and-v2-features.md)
- **Model & Evaluation Reports:** [`FINAL_MODEL_REPORT.md`](reports/FINAL_MODEL_REPORT.md) · [`v2 MODEL_CARD`](models/model3_h12_v2/MODEL_CARD.md) · [`v1 MODEL_CARD`](models/model3_h12_v1/MODEL_CARD.md) · [`level7_results.md`](reports/level7_results.md) · [`level4_results.md`](reports/level4_results.md) · [`level3_results.md`](reports/level3_results.md)
- **Recent Handoffs:** [`LEVEL1_SECURE_AND_UNBLOCK.md`](docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md) · [`LEVEL5_PACKAGING.md`](docs/handoffs/LEVEL5_PACKAGING.md) · [`LEVEL6_COLAB_DEMO.md`](docs/handoffs/LEVEL6_COLAB_DEMO.md) · [`LEVEL7C_FEATURES_V2.md`](docs/handoffs/LEVEL7C_FEATURES_V2.md) · [`LEVEL7D_MODEL_V2.md`](docs/handoffs/LEVEL7D_MODEL_V2.md) · [`LEVEL7E_PACKAGE_V2.md`](docs/handoffs/LEVEL7E_PACKAGE_V2.md) · [`LEVEL8A_KERALA_REVIEW.md`](docs/handoffs/LEVEL8A_KERALA_REVIEW.md) · [`LEVEL8B_TAMIL_NADU_FIRKAS.md`](docs/handoffs/LEVEL8B_TAMIL_NADU_FIRKAS.md)
