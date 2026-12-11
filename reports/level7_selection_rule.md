# Level 7 (7D): v2 model selection rule and one-shot held-out protocol

- **Status:** FIXED. Written by the Level 7D implementation session on 2026-12-11.
  - Written and committed **before any Level 7D model was trained** and before any v2 result was seen.
  - Nothing in this file may change after training starts. A change means a new rule file and a new code hash, and every result produced under this one is then labelled post hoc.
- **Authority:** the operator's Level 7D brief (2026-12-11).
  - The brief states the evaluation design. It replaces the "rolling-origin backtest on 2023 and 2024" in ADR-0019 decision 4, because a 2023 backtest has 0 fit rows (Level 7B §2.6).
  - The ADR text itself still needs that amendment from its owner.
- **Code pinned:** `level7d_model/model_v2.py` together with the modelling code it reuses (`h12_level4.py`, `h12_level3.py`, `offline_preparation/modeling/metrics.py`, `splits.py`). The code hash (CRLF normalised, see `model_v2.code_sha`) is `81ccf0eda7d3d82a95691969979ec0b8861d3a7630e039089c45de7bb54bb5b3`.
- **Data pinned:** Level 7C release `level7c_features_v2_20261211`, table `GWL_IMD_PRIMARY/h12_v2_feature_table_gwl_imd_primary.csv.gz`, sha256 `ec566ff2df01bd738b66a43850595d4544d2df2d2c2d831350b0c256822c508b`.
- **Amendment (before any training):** the first commit of this file (f163fb3) pinned code `7fb0dcdf…`. Its guard decoded `git show` output as cp1252, so it could never match this UTF-8 file. Only the guard's decoding changed (`encoding="utf-8"`). The code hash was re-pinned. No model had been trained.
- **Enforcement:** the `cv`, `select` and `backtest` commands refuse to run unless all of these hold:
  - this file is committed in `HEAD`;
  - the working copy is identical to `HEAD`;
  - this file contains the current code hash and the table hash.
- **`backtest` is one-shot.** It writes a start marker first. It refuses if the marker or its results already exist.

## 1. Rows and predictors
- **Main rows:** Madhya Pradesh, Odisha and Rajasthan rows of the Level 7C table. Development uses target years 2022–2024.
  - Kerala is **not** in the main rows. Level 8A (Kerala review) is REVIEW PENDING, not approved.
  - Kerala is reported separately (§5).
- **Predictors:** the `predictors` list in the Level 7C `GWL_IMD_PRIMARY` manifest. Each passed the Level 7C dictionary checks.
  - The list contains `prior_published_category` (one-hot, with MISSING as its own level) and `state_categorical` (one-hot).
  - It contains the v1 depth features and their state-year z-scores, the Sen's-slope trends, WorldCover cropland share and WorldPop density.
  - Station counts are QUALITY columns, not predictors.
- **IMD rainfall columns are not predictors** in the main candidates. Their publication dates are UNKNOWN under ADR-0019 D3, and no operator ruling exists.
  - The two Level 7C tables therefore have the same predictor set. One main analysis covers both: GWL+IMD primary and GWL-only sensitivity.
  - Rainfall enters only the required sensitivity (§5). Its results are labelled "availability not evidenced".

## 2. Candidates (12; listed in the tie-break order)
`model_v2.candidates()`: family × framing × class weights.
- **Families:** HistGradientBoosting, then RandomForest.
- **Framings:**
  - **nominal:** a 4-class sklearn Pipeline (ColumnTransformer → classifier).
  - **ordinal:** cumulative binary decomposition, Safe < Semi-Critical < Critical < Over-Exploited (Level 4 `OrdinalClassifier`).
  - **two_stage:** stage 1 predicts CHANGE vs NO CHANGE relative to the prior, fitted on rows that have a prior. Stage 2 is the 4-class model.
    - With a prior and predicted NO CHANGE, the prediction is the prior.
    - With a prior and predicted CHANGE, the prediction is stage 2's most probable class other than the prior.
    - Without a prior, the prediction is stage 2.
- **Class weights:** `balanced`, then none.

Each candidate is tuned by grouped-by-district inner CV:
- 3 folds (`splits.grouped_folds`, seed 20261204);
- `RandomizedSearchCV`, at most 30 settings, scoring `f1_macro`, `random_state` 20261204;
- every preprocessing step is fitted on the training rows only.

## 3. Development evidence and the selection rule
- **Main selection:** nested CV on target years 2022–2024.
  - Outer CV: 5 folds grouped by `district_lgd_code` (seed 20261204). Every row of a district, in every year, falls in the same fold.
  - Inner CV as in §2.
- **Baselines on the same folds:**
  - majority (of the training fold);
  - state-majority;
  - persistence: `prior_published_category` where it is not MISSING, otherwise the training-fold majority.
- **Primary metric:** mean outer-fold macro-F1 (M), averaged over the classes present in the fold's truth (`metrics.summary`).
- **Rule (applied by code, `model_v2.apply_rule`; result in `reports/level7_selection.json`):**
  1. A candidate is eligible if its M is **strictly greater** than persistence's M on the same folds.
  2. Choose the eligible candidate with the highest M. Break ties by higher mean outer balanced accuracy, then by the fixed order in §2.
  3. If no candidate is eligible, the result is `NO_MODEL_SELECTED`. No candidate is substituted.
     - The best-ranked candidate is then used only as the "focus" for the supplements in §5 and is labelled not selected.
- **Also reported in development:** macro-F1, balanced accuracy, accuracy and per-class recall, all per state and per year (pooled out-of-fold); and change-detection precision and recall.
  - Change detection is defined on rows with a prior: true change = official ≠ prior; predicted change = prediction ≠ prior.

## 4. Held-out years (the one-shot `backtest` command, run after `select`)
- **Temporal check, 2024 backtest:**
  - Fit rows: target year < 2024 **and** the row's own label available ≤ C(2024) = 2023-03-31. This is the Level 7C flag `fit_eligible_heldout_2024`, set from `config/label_availability_approved.json`.
  - Test rows: every 2024 main row. Scored once.
- **2025, "previously seen once":**
  - Fit rows: `fit_eligible_heldout_2025`. Test rows: every 2025 main row.
  - 2025 was the Level 4 one-shot test, so it is not an untouched test year. It is reported only under that label and is never used to choose anything.
- **Who is scored:** every candidate (tuned on the fit rows by the §2 inner CV) and the three baselines, all in the same run.
  - Results are shown next to persistence, per year, per state and per class.
  - The selected candidate is marked. The other candidates are context, not alternatives.
- **2024 is not independent of development.** 2024 rows are also in the development folds. This is a temporal check, not an untouched test. The next untouched test is the next official assessment.
- **Critical recall** is reported only for an evaluation set with **≥ 10 official Critical rows**. Otherwise the report gives the support and "n<10".

## 5. Required supplements (focus candidate only; never used for selection)
- **Rainfall sensitivity:** the focus candidate plus IMD rainfall features.
  - **(a) full window:** the Level 7C IMD columns.
  - **(b) ending three months before the cutoff:** JJAS total and anomaly, and the Apr–Dec T-2 total and anomaly. Data end 31 Dec T-2, three months before C(T).
  - Both are run in development (nested CV) and in the held-out years.
  - Both are labelled "IMD publication dates not evidenced (ADR-0019 D3)".
- **Kerala, reported separately:** the focus candidate trained on all four states, in development and in the held-out years. Kerala rows are reported in their own per-state rows.

## 6. Not allowed
- Training on any 2025 row.
- Reading 2025 outside `backtest`.
- Changing this file, the code or the features after results are seen.
- Using `years_since_prior` (ADR-0019 D1) or any column whose availability is pending.
- Any claim of nationwide accuracy.
