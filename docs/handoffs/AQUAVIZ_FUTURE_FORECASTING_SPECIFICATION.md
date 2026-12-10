# AquaViz Model 3: future groundwater-category forecasting specification

- **Date:** 2026-12-06.
- **Session:** Claude Code implementation session.
- **Status:** REVIEW PENDING. This is a proposal; nothing in it is approved.
- **No model was trained.** The training gate (`config/m9_training_approval.json` and `offline_preparation.modeling.gates`) is unchanged and stays closed.

**Code:**
- `offline_followup/forecasting.py` — row plan, cutoffs, label availability, deduplication and splits.
- `offline_followup/feature_eligibility.py` — timeline, horizon alternatives, feature gates, leakage and evaluation checks.

**Outputs, in `data/audit/offline_followup/`:**
- `forecasting_specification.json`
- `forecasting_row_plan.csv` — 12,523 planned rows, each with its eligibility and the reason when excluded.
- `followup_summary.json` → `forecast`

## 1. Prediction target

- **What is predicted:** the official GEC category (Safe, Semi-Critical, Critical, Over-Exploited), as printed, of one assessment unit for assessment year **T**, "as on 31 March T".
- **Which labels are used:**
  - PRIMARY records only;
  - four-class categories only. Saline and other exceptional categories are kept apart: 214 rows.
  - a unit type resolved with evidence (grades A/B/C);
  - no open label-review item.
- **Items still under review are excluded,** including those with an `EVIDENCE_FAVOURS` verdict (11 rows), until the operator decides.
- **One target per unit and year.** The national list and a state report often print the same unit and year. Where they print the same category, the earliest-posted record is kept and the other is marked `DUPLICATE_TARGET` (2,077 rows). Where they differ, every record is excluded (`CONFLICTING_DUPLICATE_TARGET`); the code never chooses between them.
- **Never predictors:** official extraction stage, resource, recharge and category values. This is enforced through `offline_preparation.features.leakage.FORBIDDEN_PREDICTOR_PREFIXES`.

## 2. Timing (from the data)

**Assessment years present in all four states:** 2020, 2022, 2023, 2024, 2025.
- **2021 does not exist.** Assessments are not annual, and `assessment_timeline` reports the gap.
- **2017 is a separate historical cohort.**

**Earliest documented public availability** is taken as the CGWB repository posting date printed with each label:

| Assessment year | Earliest posting (four states) | Lag after 31 March T |
|---|---|---|
| 2020 | 2023-06-07 (CGWB-BLOCK-2020) | 1,163 days |
| 2022 | 2023-06-07 (CGWB-BLOCK-2022) | 433 days |
| 2023 | 2024-02-20 (MP/OD/RJ-2023 state reports); Tamil Nadu 2025-01-10 (national list) | 326 / 651 days |
| 2024 | 2025-01-10 (CGWB-BLOCK-2024) | 285 days |
| 2025 | 2026-01-02 (CGWB-BLOCK-2025) | 277 days |

**Environmental observations** (NWDP bulk files) are normalized from 2020-01-01 onward.

**The existing M8 features** use cutoff = 31 March T with a window from April T-1 to March T. That is **same-water-year screening (H0), not forecasting**. The forecasting design needs a feature table rebuilt with the shifted windows below.

## 3. Prediction protocol

| Element | Definition |
|---|---|
| Target assessment period | GWRA-T, reference date 31 March T |
| Forecast horizon | **12 months (recommended)** |
| Prediction date and feature cutoff | C(T) = 31 March T − 12 months = **31 March T-1** |
| Historical observation period | 12 months ending at C(T): 1 April T-2 to 31 March T-1. Longer look-backs become possible as history grows |
| Label availability | A label is known at date D only if its document was posted on or before D. Unknown date = not known |
| Earlier labels | Only in a separate **persistence baseline** (the latest label known at C(T)), never as features of the environmental-input model |
| First target with a full window | T = 2022 (window April 2020 to March 2021) |

**Alternatives considered** (`horizon_alternatives`):

| Alternative | Cutoff | Usable target years | Note |
|---|---|---|---|
| H0 | 31 March T | 2022–2025 | Not forecasting. It uses the water year being assessed. This is today's M8 |
| **H12 (recommended)** | 31 March T-1 | 2022–2025 | A genuine one-year-ahead forecast, and it keeps all four targets |
| H24 | 31 March T-2 | 2023–2025 | The strictest option. Choose it if GWRA-T is shown to draw on the water year before T (to be confirmed from the methodology), because H12 would then overlap the input period |

**"Next available assessment" variant:** `next_assessment(years, prediction_date)` returns the next assessment whose reference date is after the prediction date. Because 2021 is missing, a prediction made in mid-2020 targets 2022.

## 4. Feature availability rules (implemented and tested)

**Groundwater** (`gwl_eligibility`):
- Reference type must be known; elevation above sea level is not eligible without a validated ground level.
- Unit must be metres.
- Sign convention must be declared and normalized to a positive-down depth (NWDP telemetry depths are negative, manual depths positive).
- Readings: at least 4 in the window.
- Seasonal features need both pre-monsoon (Mar–May) and post-monsoon (Oct–Dec) readings.
- Trend features need at least 2 years.
- Any observation after the cutoff raises an error.

**Rainfall** (`rainfall_features`):
- Totals are computed only from observed days, with coverage of at least 90%; otherwise the total is **left missing, not zero**.
- Monsoon (Jun–Sep) totals are computed per year inside the window.
- Variability needs at least 3 complete monsoons.
- Lagged windows must end on or before the cutoff.
- IMD normals are refused as non-observations.
- Days after the cutoff raise an error.

**ET** (`et_eligibility`): disabled until the quantity (actual, reference or potential), the unit, the source and the coverage are verified. This uses `offline_preparation.integration.schema.et_gate`.

## 5. Leakage protection (implemented and tested)

**Cutoffs and future data:**
- The feature window ends on or before the cutoff (`check_rows`).
- Observations dated after the cutoff are rejected (groundwater, rainfall and `check_rows`).

**Target-derived predictors:**
- Forbidden predictor columns are rejected (`check_rows` → `forbidden_predictors`).

**Label timing:**
- The publication-date rule applies to both training labels and the persistence baseline (`build_rows`, `temporal_split`, `temporal_separation_problems`).

**Preprocessing:**
- Statistics are fitted on training rows only (`fit_train_only`, using `MedianStandardizer`).

**Identity and duplicates:**
- One unit type per experiment (`assert_same_unit_type`).
- One join tier per experiment, and every row needs a district group (`geographic_identity_problems`).
- Duplicate targets are removed (`dedupe_targets`) and checked for (`duplicate_targets`). The result on real data is 0 in every experiment.
- Training targets must be earlier than the test year, posted by the test cutoff, and must not share a unit-year with the test set (`temporal_separation_problems`).

**Result on the real row plan:** the leakage, mixing, duplicate and geography checks report **no problems** in any experiment:
- BLOCK: UNIT and DISTRICT_ONLY
- FIRKA: DISTRICT_ONLY
- TALUK: UNIT and DISTRICT_ONLY
- MANDAL: UNIT
- URBAN_AREA: DISTRICT_ONLY

## 6. Evaluation design

**Experiments:** one per unit type and join tier (UNIT = verified unit identity; DISTRICT_ONLY = district approximation). The two tiers are never pooled. Tamil Nadu firka and taluk are separate experiments.

**Holdouts:**
- **Temporal:** test = target year T*. Train = earlier targets whose labels were posted by C(T*).
- **Geographic:** grouped folds by LGD district (`grouped_folds`); no district appears in both train and test.
- **Spatio-temporal:** held-out districts within T* (`spatio_temporal_split`).

**Metrics:** using `offline_preparation.modeling.metrics.summary`:
- macro-F1 and balanced accuracy;
- per-class precision and recall, with support;
- Critical and Over-Exploited recall;
- the confusion matrix.

**Baselines:** majority class and persistence (latest posted label) are reported beside every model. R² is not used.

**What the real row plan allows** (all tiers in a unit type counted together):

| Unit type | Test year | Train rows | Test rows | Test Critical | Critical reliable (n ≥ 30)? |
|---|---|---:|---:|---:|---|
| BLOCK | 2025 (cutoff 2024-03-31) | 1,783 (2022, 2023) | 919 | 28 | **No** |
| BLOCK | 2024 (cutoff 2023-03-31) | **0** (no label posted by the cutoff) | 895 | 30 | Borderline |
| FIRKA (Tamil Nadu) | 2025 | 1,109 (2022) | 1,005 | 60 | Yes |
| TALUK (Tamil Nadu) | 2024 / 2025 | **0** (taluk lists first posted 2025-01-10) | 290 | 19 / 21 | **No** |
| URBAN_AREA | 2025 | 10 | 4 | 1 | No (too small to train) |

**Critical shortage:**
- In the BLOCK UNIT tier, Critical has only 18–21 examples per target year; across the two training years it has 51 in total, all tiers together.
- The earlier M8 unit-level set had 25 Critical in total.
- With 28 test examples, a measured recall carries a 95% Wilson interval about ±0.18 wide (`class_support_assessment` and `wilson_interval`).
- **No reliable Critical-recall claim can be made for blocks or taluks.** Any Critical number must be reported with its support and interval, and marked `INSUFFICIENT_SUPPORT`.

## 7. Training readiness gates

`feature_eligibility.readiness()` wraps the 12 gates in `offline_preparation.modeling.gates`. It strips any supplied `operator_training_approval`, so this code can never open training on its own; the test `test_readiness_never_grants_operator_approval` checks this.

| Gate | Status | Why |
|---|---|---|
| Labels validated | Blocked | RJ-2023 items, open review items, OCR-dependent corroboration |
| Unit identity | Partly done | The urban overlay is proposed; 580 rows lack verified geography |
| Target date and horizon | Proposed (H12) | Awaits operator approval |
| Groundwater semantics | Blocked | — |
| Rainfall missing-period handling | Blocked | Rainfall collection is incomplete |
| ET units and meaning verified, or ET excluded | Blocked | — |
| Class representation | Blocked | Critical is below 30 per class in the BLOCK/TALUK test sets |
| Operator approval | Not granted | — |

## 8. Outstanding decisions for the operator

1. Choose the horizon: **H12 (recommended)** or H24. Confirm from the GWRA methodology which water year GWRA-T uses.
2. Choose the label-availability evidence:
   - Keep the conservative repository posting date, which makes 2025 the only usable BLOCK/FIRKA test year and gives TALUK no training data.
   - Or accept earlier documented releases, such as the national press release of November 2022 for GWRA-2022, which is in the legacy evidence. That would enable a 2024 test.
3. Choose how to handle Critical:
   - merge Critical with Over-Exploited as a secondary "stressed" target;
   - pool BLOCK units across the three block states, keeping the same unit type and tier;
   - or report Critical only descriptively.
4. Decide the Tamil Nadu experiment geography: firka (state reports and the 2020/2022 lists) or taluk (the 2023–2025 lists).
5. Approve rebuilding the M8 features with H12 windows. This is a full-data job, to run when collection allows; it was not run here.
