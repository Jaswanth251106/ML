# AquaViz Model 3 — Step 1 Prediction Objective Review

**Date:** 2026-12-10 (IST)  
**Status:** **PROPOSED — PENDING OPERATOR APPROVAL** (Step 1 of 5; Steps 2–5 not started; no code, config, checkpoint, or `MILESTONES.md` modified)  
**Authoritative Evidence Reviewed:** `AGENTS.md`, `MILESTONES.md`, `PROJECT_SCOPE.md`, `DATA_POLICY.md`, `config/project.json`, `ADR-0013`, `data/audit/offline_followup/forecasting_specification.json`, `data/audit/offline_followup/forecasting_row_plan.csv`, `docs/handoffs/AQUAVIZ_FUTURE_FORECASTING_SPECIFICATION.md`, `docs/handoffs/M6_M7_FINAL_INDEPENDENT_REVIEW.md`, `docs/handoffs/M8_REAL_FEATURE_READINESS.md`, `docs/handoffs/AQUAVIZ_ML_TRAINING_READINESS.md`, `docs/handoffs/AQUAVIZ_FINAL_EXPORT_VERIFICATION_REPORT.md`.

---

## Deliverable 1 — Model Prediction Objective

### Technical Problem Statement
Given historical, strictly causal environmental observations (groundwater level depth/elevation in metres kept separate by physical datum and acquisition mode, plus daily rainfall where quality-certified; optionally evapotranspiration once source semantics are verified) aggregated to an official groundwater assessment unit $u$ up to prediction cutoff $C(T) = \text{31 March } T-1$, AquaViz Model 3 predicts the official four-class GEC groundwater stress category $y_{u,T} \in \{\text{Safe}, \text{Semi-Critical}, \text{Critical}, \text{Over-Exploited}\}$ for assessment unit $u$ in target assessment year $T$ (reference date $\text{31 March } T$).

### Plain-English Problem Statement
Using only weather and groundwater-level measurements collected up to March 31 of the previous year, AquaViz Model 3 predicts whether an official groundwater assessment area (such as a block) will be classified as **Safe**, **Semi-Critical**, **Critical**, or **Over-Exploited** in the next year's official government groundwater assessment—giving water planners a one-year early-warning screening tool without using any official extraction percentages.

### Why This Is a Future Status Classifier (Not Depth Regression or Same-Year Screening)
- **Not groundwater-depth regression:** Depth (in metres) is Model 1; Model 3 predicts discrete policy stress categories (`<=70%`, `>70–90%`, `>90–100%`, `>100%` stage of extraction) defined by GEC-2015.
- **Not extraction-percentage regression:** Official extraction stage is part of the target definition and is strictly forbidden as an input (`FORBIDDEN_PREDICTOR_PREFIXES`).
- **Not H0 same-year screening:** The experimental M8 dataset (`870` Tier A / `1,735` Tier B) used `1 April Y-1 .. 31 March Y` (H0), which overlaps the assessment year itself. Step 1 adopts **H12** (12-month-ahead forecasting).
- **Success vs failure:** A prediction succeeds if it correctly identifies the future official category—especially **Critical** and **Over-Exploited** stress units—outperforming majority, state-majority, and prior-label persistence baselines on spatially and temporally held-out units. A prediction fails if it relies on post-cutoff data, mixes incompatible measurement datums/unit systems, or misses high-stress units.

---

## Deliverable 2 — Forecasting Contract (H12 Recommended Default)

### Horizon Comparison
| Horizon | Cutoff $C(T)$ | Target Period | Usable Target Years (from 2020-01-01 env start) | Leakage Risk | Recommendation |
|---|---|---|---|---|---|
| **H0** (current experimental M8) | 31 March $T$ | GWRA-$T$ (31 Mar $T$) | 2022–2025 | **High** (uses the water year being assessed) | Reject for final model; keep only as historical screening reference |
| **H12 (Recommended)** | **31 March $T-1$** | GWRA-$T$ (31 Mar $T$) | **2022–2025** | **Low** (12-month gap before target reference date; 12-mo look-back Apr $T-2$..Mar $T-1$) | **Recommended default** (pending operator approval) |
| **H24** | 31 March $T-2$ | GWRA-$T$ (31 Mar $T$) | 2023–2025 | **Lowest**, but loses 2022 and halves look-back history | Secondary sensitivity variant if GWRA-$T$ draws on $T-1$ |

### H12 Forecasting Timeline Table (Target Years 2022–2025)
| Target Year $T$ | Reference Date | Cutoff $C(T)$ | Permitted Feature Window (12-mo look-back) | Earliest Documented Label Posting (4 pilot states) | Eligible Unit-Tier Labels (`forecasting_row_plan.csv`) |
|---|---|---|---|---|---|
| **2022** | 2022-03-31 | 2021-03-31 | 2020-04-01 .. 2021-03-31 | 2023-06-07 (`CGWB-BLOCK-2022`) | 648 (`252 MP, 209 OD, 187 RJ`) |
| **2023** | 2023-03-31 | 2022-03-31 | 2021-04-01 .. 2022-03-31 | 2024-02-20 (MP/OD/RJ); 2025-01-10 (TN) | 872 (`252 MP, 209 OD, 185 RJ, 226 TN`) |
| **2024** | 2024-03-31 | 2023-03-31 | 2022-04-01 .. 2023-03-31 | 2025-01-10 (`CGWB-BLOCK-2024`) | 875 (`253 MP, 209 OD, 187 RJ, 226 TN`) |
| **2025** | 2025-03-31 | 2024-03-31 | 2023-04-01 .. 2024-03-31 | 2026-01-02 (`CGWB-BLOCK-2025`) | 898 (`276 MP, 209 OD, 187 RJ, 226 TN`) |

- **2020 & 2021:** Target `2020` is **excluded** at H12 (`ENV_WINDOW_BEFORE_DATA_START`: needs Apr 2018–Mar 2019, before the `2020-01-01` data start). **2021 does not exist** in the national assessment series (never fabricated).
- **2020 early context:** `2020-04-01 .. 2021-03-31` provides a full 12-month look-back for $T=2022$ (`2020-01-01..2020-03-31` also available for longer context where stations exist).

### Strict Temporal Leakage Rules & Target-Label Availability (Corrected)
1. **Four Distinct Availability Concepts (Never Conflated):**
   - **(a) Target label publication date (`label_posted`):** When CGWB published the target year $T$ assessment (`2020`/`2022`: `2023-06-07`; `2023`: `2024-02-20` MP/OD/RJ, `2025-01-10` TN; `2024`: `2025-01-10`; `2025`: `2026-01-02`). A future target label $y_{u,T}$ is **not** required to be published before its own prediction cutoff $C(T) = \text{31 March } T-1$—by definition, $y_{u,T}$ lies in the future relative to $C(T)$.
   - **(b) Historical label availability for prediction features (strict as-of):** Environmental predictors must satisfy `obs_timestamp <= C(T)`. Environmental-only models **never** use prior official labels. In the separate **persistence baseline**, a prior label $y_{u,T'}$ ($T' < T$) may be used as a predictor at cutoff $C(T)$ **only if** `label_posted(T') <= C(T)`.
   - **(c) Target-label availability at model-fitting time:** A row $(u, T)$ can be used to fit or evaluate a supervised model only once its official target label $y_{u,T}$ has actually been published (`label_posted(T)` exists and is verified).
   - **(d) Chronological training and backtesting cutoffs:** When backtesting or training a model to predict a held-out target year $T^*$ as of cutoff $C(T^*) = \text{31 March } T^*-1$, a historical training row $(u, T_{\text{train}})$ ($T_{\text{train}} < T^*$) may enter the training fold **only if** `label_posted(T_train) <= C(T^*)`. This prevents future-published labels from leaking into historical training folds before they were publicly known.
2. **Explicit 2022–2025 Examples (MP/OD/RJ):**
   - **Predicting $T=2022$** (cutoff $C(2022) = \text{2021-03-31}$): Environmental window `2020-04-01..2021-03-31` is valid. `CGWB-BLOCK-2020` was posted `2023-06-07` (`> 2021-03-31`), so **no prior official label** is available for a persistence feature at $C(2022)$, and no prior H12 labeled year exists for chronological training (hence 2022 is only a training target for later years or spatial CV once posted on `2023-06-07`).
   - **Predicting $T=2023$** (cutoff $C(2023) = \text{2022-03-31}$): Environmental window `2021-04-01..2022-03-31` is valid. Neither `2020` nor `2022` (`posted 2023-06-07`) was published by `2022-03-31`, so neither may enter persistence features or a chronological training fold at $C(2023)$.
   - **Predicting $T=2024$** (cutoff $C(2024) = \text{2023-03-31}$): Environmental window `2022-04-01..2023-03-31` is valid. `2020` and `2022` (`posted 2023-06-07`) and `2023` (`posted 2024-02-20`) were all posted **after** `2023-03-31`, so strict chronological training for $T^*=2024$ cannot use `2022` or `2023` labels; only spatial/retrospective CV (after `2025-01-10`) can pool them.
   - **Predicting $T=2025$** (cutoff $C(2025) = \text{2024-03-31}$): Environmental window `2023-04-01..2024-03-31` is valid. By `2024-03-31`, `2020` (`2023-06-07`), `2022` (`2023-06-07`), and `2023` MP/OD/RJ (`2024-02-20`) are all **published** (`<= 2024-03-31`) and eligible for chronological training (and `2023` is eligible for the persistence baseline), while `2024` (`posted 2025-01-10`) and `2025` (`posted 2026-01-02`) are strictly excluded from the training fold!
3. **Forbidden predictors:** `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, `future_*`.

---

## Deliverable 3 — Geographic Scope Contract

### State-by-State Geographic Feasibility Matrix (Current Evidence)
| State | Official Unit Types | Eligible `UNIT` Rows (`forecasting_row_plan.csv`) | Eligible `DISTRICT_ONLY` Rows | Certified Polygons (M7) | Environmental GWL Export (`reconciled_five_state_v1`) | Initial H12 Status |
|---|---|---:|---:|---|---|---|
| **Madhya Pradesh** | `BLOCK`, `URBAN_AREA` (`12` dist-only) | `1,033` (`BLOCK`) | `221` | Yes (`BLOCK`) | `6,967,963` rows (`7,886` stns, `52` dists) | **INCLUDE (`BLOCK`, Tier A)** |
| **Odisha** | `BLOCK` | `836` (`BLOCK`) | `354` | Yes (`BLOCK`) | `5,650,810` rows (`3,186` stns, `30` dists) | **INCLUDE (`BLOCK`, Tier A)** |
| **Rajasthan** | `BLOCK`, `MANDAL` (`1`), `URBAN_AREA` (`6`) | `745` (`BLOCK`) + `1` (`MANDAL`) | `436` | Yes (`BLOCK`) | `4,361,751` rows (`11,091` stns, `34` dists) | **INCLUDE (`BLOCK`, Tier A)** |
| **Tamil Nadu** | `TALUK` (2023–25), `FIRKA` (2020/22) | `678` (`TALUK`) | `3,311` (`3,119 FIRKA`, `192 TALUK`) | **0 certified polygons** | `9,085,533` rows (`3,407` stns, `34` dists) | **DEFER Tier A** (Tier B baseline only until taluk/firka polygons certified) |
| **Kerala** | Not yet in `forecasting_row_plan.csv` | `0` | `0` | Pending Step 2 | `2,141,646` rows (`2,773` stns, `15` dists) | **DEFER** to Step 2 M6/M7 integration |

### Geographic Tiers & Tier A / Tier B Count Reconciliation (`forecasting_row_plan.csv`)
- **`12,523` total rows** in `forecasting_row_plan.csv` = `7,615` (`eligible == 'YES'`) + `4,908` (`eligible == 'NO'`, including `2,092` `2020` rows excluded by `ENV_WINDOW_BEFORE_DATA_START`, plus `NOT_FOUR_CLASS`, `DUPLICATE_TARGET`, `NO_VERIFIED_GEOGRAPHY`, `UNIT_TYPE_QUARANTINED`, and `UNIT_TYPE_UNRESOLVED_REVIEW`).
- **`7,615` label/geography-eligible rows** (`eligible == 'YES'`) = **`3,293` `join_tier == 'UNIT'`** + **`4,322` `join_tier == 'DISTRICT_ONLY'`**:
  - **`UNIT` (`3,293`):** **`2,614`** `BLOCK` rows in MP (`1,033`), OD (`836`), and RJ (`745`) + **`678`** Tamil Nadu `TALUK` rows (2023–2025) + **`1`** Rajasthan `MANDAL` row.
  - **`DISTRICT_ONLY` (`4,322`):** `209` MP `BLOCK` + `12` MP `URBAN_AREA` + `354` OD `BLOCK` + `430` RJ `BLOCK` + `6` RJ `URBAN_AREA` + `3,119` TN `FIRKA` + `192` TN `TALUK`.
- **Important distinction:** `forecasting_row_plan.csv` assigns `join_tier = 'UNIT'` by unit-level identity (`series_key`), **not** certified polygons alone. In M7 (`M6_M7_FINAL_INDEPENDENT_REVIEW.md`), Tamil Nadu has **0 certified polygons**, whereas MP, OD, and RJ `BLOCK` units (`2,614` rows) **are** supported by independently certified `BLOCK` polygons (Bharat Maps 2017 applied to 2020–2025 labels, with boundary-change caveats noted in M7).
- **Tier A (Exact Assessment-Unit Matching, Contract A Primary):** `BLOCK` units with certified polygons in **Madhya Pradesh, Odisha, and Rajasthan** (`2,614` label/geography-eligible rows—**NOT** final H12 training rows, which remain **UNKNOWN** until Step 4).
- **Tier B (`DISTRICT_ONLY`, Separate Baseline Only):** `4,322` rows kept strictly separate; never pooled with Tier A.
- **Excluded / Deferred in Contract A:** Tamil Nadu `TALUK` (`678` `UNIT` rows without certified polygons) and `FIRKA` (`3,119`), `URBAN_AREA` (`80` rows in `urban_unit_correction_overlay.csv` are `PROPOSED_NOT_APPLIED`), `MANDAL` (`1` RJ row), and `Kerala` (`0` rows in `forecasting_row_plan.csv` yet).

---

## Deliverable 4 — Input and Output Contract

### Feature Eligibility Table
| Feature Family | Physical Meaning | Source | Geo / Temp Res | Required History | H12 Eligible? | Mandatory Restrictions / Blockers |
|---|---|---|---|---|---|---|
| **GWL Depth (`GGZ`, `HGZ`)** | Depth to water below ground (`m`) | Reconciled M3 Export (`27,021,999` rows) + NWDP Manual | Station / Irregular–6h | 12 mo ending $C(T)$ (`>=4` readings, pre+post monsoon) | **YES (Mandatory)** | Keep `Manual` & `Telemetric` separate; exclude/flag `627` `CONFLICT_FLAGGED` rows; normalize sign convention |
| **GWL Elevation (`MS4`, `MSL`)** | Water elevation AMSL (`m`) | Reconciled M3 Export (`1,185,704` rows) | Station / Irregular–6h | 12 mo ending $C(T)$ | **CONDITIONAL (Separate)** | **Never mix with `GGZ`/`HGZ` depth** without validated ground-level datum |
| **Rainfall (`RAINF`)** | Observed daily precipitation (`mm`) | `rainfall_four_state_progress.json` (`57,565,887` saved obs, `170` dists) + NWDP | District/Gauge / Daily | 12 mo ending $C(T)$ (`>=90%` observed days — **PROPOSED**) | **PENDING Step 3** | NWDP lacks `0 mm` dry-day records; India-WRIS records zeros but mixes SRG daily, accumulated, and telemetry intervals; export & Step 3 QA pending; missing != 0 |
| **Evapotranspiration (`ET`)** | Modelled district ET (`NRSC VIC MODEL`, unit & actual/ref **UNVERIFIED**) | `et_four_state_summary.json`: **`319,173` five-state rows** (`292,069` orig 4-state: MP `98,583`, OD `58,020`, RJ `63,822`, TN `71,644` + **Kerala `27,104`**), ends `2025-06-30` | District (`165` dists) / Daily | 12 mo ending $C(T)$ | **OPTIONAL / BLOCKED** | Disabled by `et_gate` until unit & actual-vs-reference ET verified; **GWL+RF variant justified** initially; five-state `319,173` total preserved |
| **Prior Official Labels** | Previous GEC category | Verified M6 labels | Unit / Assessment yr | `label_posted <= C(T)` | **Baseline Only** | Allowed **only** in persistence baseline; never in environmental model |

### Output & Abstention Contract (Inference Specification Only)
Each inference output must emit: `predicted_category`, `class_probabilities` (calibrated only after empirical validation), `target_year`, `target_reference_date`, `prediction_cutoff`, `unit_id`, `unit_type`, `model_version`, `input_data_version`, `data_quality_status`, `geographic_tier`, and `limitation_flags`.
**Mandatory Abstention (`ABSTAIN_INSUFFICIENT_DATA`):** Refuse prediction when unit identity is unverified, `<4` qualifying GWL readings exist in the look-back window, pre/post-monsoon pairs are missing, or datum/unit metadata is missing.

---

## Deliverable 5 — ML Evaluation Contract

- **Metrics (no $R^2$, no accuracy-only):** Macro-F1, Balanced Accuracy, Per-Class Precision & Recall with exact support, **Critical recall**, **Over-Exploited recall**, Confusion Matrix, plus breakdowns by **state** and **unit_type**.
- **Mandatory Baselines:** (1) Majority-class, (2) State-majority, (3) Historical persistence baseline (`label_posted <= C(T)`).
- **Splits:**
  - **Geographic holdout:** Grouped $k$-fold by `district_group` (LGD district), zero district leakage across train/test.
  - **Chronological holdout:** Train on earlier target years whose `label_posted <= C(T*)`, test on future target year $T^*$.
  - **Known limitation:** Experimental H0 Tier A had only `25` Critical rows (`0` in 2025 test). Under H12 `forecasting_row_plan.csv`, Tier A has `132` Critical rows (`859` OE, `383` SC, `1,919` Safe), improving feasibility, though actual environmental-matched support remains **UNKNOWN** until Step 4 builds the H12 feature table.

---

## Deliverable 6 — Official Label Policy & Step 1 Decision Matrix

### Label Policy Summary
- Accept `PRIMARY` four-class records (`Safe`, `Semi-Critical`, `Critical`, `Over-Exploited`) with resolved unit type (grades A/B/C) and zero open conflicts.
- Exclude `Saline` (`636` verified + `68` TN firka), `DUPLICATE_TARGET` (`2,077` kept earliest-posted), `CONFLICTING_DUPLICATE_TARGET`, `EVIDENCE_FAVOURS` (`11` rows pending operator decision), `RJ-2023` (`5` conflict units), `TN-2022 Namakkal` (`4` units), `Assam-2025 Golaghat West`, and `CGWB-BLOCK-2023` wrapped-name defects (`7` rows in AP/HP).

### Step 1 Decision Matrix
| Decision | Existing Proposal | Evidence | Recommendation | Approval Status | Consequence |
|---|---|---|---|---|---|
| Prediction target | 4-class GEC category | `PROJECT_SCOPE.md`, `forecasting_specification.json` | 4-class GEC category (no depth/stage regression) | **PENDING** | Defines supervised classification target |
| Forecast horizon | H12 (`12` mo) vs H0/H24 | `AQUAVIZ_FUTURE_FORECASTING_SPECIFICATION.md` | **H12** (12-month-ahead) | **PENDING** | Eliminates H0 same-year leakage; keeps 2022–2025 |
| Reference date | 31 March $T$ | GWRA-2023/2025 "as on 31.3" | `31 March T` | **PENDING** | Anchors target period across states |
| Feature cutoff | 31 March $T-1$ | `forecasting_specification.json` | `C(T) = 31 March T-1` | **PENDING** | Enforces causal separation |
| Look-back period | 12 months ending $C(T)$ | `1 Apr T-2 .. 31 Mar T-1` | 12 months default (longer optional where available) | **PENDING** | Enables $T=2022$ from 2020-01-01 data |
| Initial geography | 4 pilot states / Tier A+B | `M8_REAL_FEATURE_READINESS.md`, `forecasting_row_plan.csv` | **Contract A: MP, OD, RJ (`BLOCK`, Tier A)**; TN/KL deferred to Step 2 | **PENDING** | Prevents uncertified polygon/unit mixing |
| Assessment-unit types | `BLOCK`, `TALUK`, `FIRKA`, `URBAN` | `M6_M7_FINAL_INDEPENDENT_REVIEW.md` | `BLOCK` only for Contract A; separate models per type | **PENDING** | Avoids cross-system confusion |
| Training years | 2022–2025 | `forecasting_row_plan.csv` (`2020` excluded, `2021` absent) | `2022–2025` (temporal holdout on latest year) | **PENDING** | Preserves causality |
| GWL input policy | Reconciled M3 (`28.21M`) + NWDP | `AQUAVIZ_FINAL_EXPORT_VERIFICATION_REPORT.md` | Separate `GGZ`/`HGZ` vs `MS4`/`MSL`, `Manual` vs `Telemetric`, flag `627` conflicts | **PENDING** | Prevents datum/mode corruption |
| Rainfall input policy | India-WRIS (`57.57M`) + NWDP | `rainfall_four_state_progress.json`, `M8_ENVIRONMENTAL_DATA_QUALITY.md` | `>=90%` observed days (**PROPOSED**); missing != 0; finish Step 3 QA & interval rules | **PENDING** | Prevents dry-day bias |
| ET input policy | India-WRIS (`319,173` five-state; `292,069` four-state + `27,104` Kerala) | `et_four_state_summary.json` (ends 2025-06-30; unit unverified) | **Exclude from mandatory Contract A (`GWL+RF` variant)** until unit/actual-vs-ref verified; preserve `319,173` total | **PENDING** | Avoids unverified physical units |
| Official label policy | `PRIMARY`, 4-class, no open conflicts | `M6_M7_FINAL_INDEPENDENT_REVIEW.md` | Exclude conflicts/wrapped-names until Step 2 fixes | **PENDING** | Ensures clean ground truth |
| Evaluation strategy | Macro-F1, Bal-Acc, Crit/OE recall | `AGENTS.md`, `AQUAVIZ_ML_TRAINING_READINESS.md` | District-grouped + chronological holdouts + 3 baselines | **PENDING** | Prevents spatial/temporal optimism |
| Unsupported inputs | `URBAN_AREA` (`80` unapplied), `Saline`, `stage` | `urban_unit_correction_overlay.csv`, `DATA_POLICY.md` | Strictly excluded | **PENDING** | Maintains scientific validity |

---

## Deliverable 7 — Contract A vs Contract B & Practical Feasibility & Step 2 Handoff

### Contract A (Initial Pilot) vs Contract B (Final Nationwide)
- **Contract A (Initial Pilot):** **Madhya Pradesh, Odisha, Rajasthan**; `BLOCK` units only (Tier A certified polygons); target years `2022–2025`; **H12** (`C(T) = 31 March T-1`); `GWL` (datum/mode separated) + `RF` (once Step 3 QA passes; `ET` optional/excluded). Tier B (`DISTRICT_ONLY`) run strictly as a separate comparator.
- **Contract B (Final Nationwide):** All 36 states/UTs; all certified unit systems (`BLOCK`, `TALUK`, `FIRKA`, `MANDAL`, `URBAN_AREA`) with separate or harmonized models; verified `GWL + RF + ET`; nationwide certified polygons and labels.
- **Practical feasibility of `12,523` / `7,615`:** `12,523` is the raw label-plan row count; `7,615` (`3,293` Tier A + `4,322` Tier B) are label+geography eligible under H12. **They are NOT final training rows**—actual H12 training count depends on Step 3 Rainfall QA and Step 4 station/polygon matching, and therefore remains **UNKNOWN** until Step 4.

### Step 2 Handoff (M6/M7 Corrections Required Next)
1. Fix the `7` wrapped unit-name defects in `CGWB-BLOCK-2023` (`wrapped_name_defects_2023.csv`) and re-merge.
2. Operator decisions on `RJ-2023` (5 conflict units), `MP-2025` (`Shahgarh`/`Chachoda`), `EVIDENCE_FAVOURS` (11 rows), and `urban_unit_correction_overlay.csv` (`80` `PROPOSED_NOT_APPLIED` rows).
3. Add **Kerala** official labels and certified unit polygons to the M6/M7 cohort, and certify **Tamil Nadu** taluk/firka polygons if TN is to enter Tier A.
