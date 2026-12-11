# Level 4 — final-model selection rule and one-shot 2025 test protocol

- **Status:** FIXED. Written by the Level 4 implementation session on 2026-12-11.
  - It was written **before any Level 4 tuning was run** and before any 2025 row was read.
  - It is committed before the sealed test is opened.
  - Nothing in this file may change after the 2025 score is seen.
- **Authority:** the operator's Level 4 brief (2026-12-11), steps 6–7. The thresholds are the operator's example, applied literally.
- **Enforcement:** `model3_classification/src/h12_level4.py test` refuses to read any 2025 row unless three conditions hold:
  1. this file is committed in `HEAD` and the working copy is identical;
  2. `reports/level4_selection.json` (the machine-applied result of this rule) is committed in `HEAD` and identical;
  3. no earlier 2025 scoring is recorded in `logs/level4/test_scored.json`.

## 1. Candidates (per dataset: GWL_ONLY, PRIMARY, MANUAL_GE2; each decided separately, never pooled)
- **Model families:** the two best Level 3 models by mean macro-F1 over the three datasets, random forest (0.377) and gradient boosting (0.364). Logistic regression (0.342) is not a candidate.
- **Imbalance strategy** (three per family):
  - `class_weight='balanced'`;
  - no weights;
  - random oversampling of the training rows only, inside each fit, with no class weights.
- **Framing** (two per family and strategy): nominal 4-class, and ordinal 4-class (cumulative binary classifiers P(y > k) for Safe < Semi-Critical < Critical < Over-Exploited).
  - The binary Safe-vs-Stressed framing is reported but is **not** a candidate. Its target differs from the 4-class official category.
- **Total:** 2 × 3 × 2 = **12 candidates** per dataset. Each is tuned by nested CV (§2).
- **Features:** the dataset manifest's `design_predictors` (dictionary v1). Feature set v2 is not approved (§5), so it is not used.

## 2. Development evidence (2022–2024 only)
- **Outer CV:** the 5 district-grouped folds of Level 3 (`make_folds`, seed 20261204).
- **Inner CV:** 3 district-grouped folds (`grouped_folds`, seed 20261204) on each outer training set.
- **Search:** `RandomizedSearchCV`, at most 30 settings, scoring `f1_macro`, `random_state` 20261204.
- **Fitting:** all preprocessing and resampling is fitted on the inner or outer training rows only.
- **Outer-fold metrics:** computed with `offline_preparation.modeling.metrics.summary`.

## 3. Selection rule (applied by code to the outer-fold results; written into `reports/level4_selection.json`)
For each dataset:
1. **Ranking metric:** mean outer macro-F1 over the 5 folds (M).
2. **Eligibility.** A candidate is eligible only if both conditions hold:
   - a. M ≥ M(persistence) + 0.05, where M(persistence) is the persistence baseline's mean outer macro-F1 on the same 5 folds.
     - In 2022–2024 no row has a publication-gated prior, so persistence equals the majority baseline there (Level 3).
   - b. **Critical recall > 0**, pooled over the 5 outer folds: at least one official Critical row is predicted Critical in the summed outer confusion matrix.
3. **Choice:** the eligible candidate with the highest M.
   - Ties within 1e-9 are broken by higher mean outer balanced accuracy.
   - Then by the fixed order: gradient boosting before random forest; balanced, then none, then oversampling; nominal before ordinal.
4. **If no candidate is eligible**, the dataset has **no final model** (`NO_MODEL_SELECTED`).
   - Its 2025 rows are then scored only for the three baselines, once.
   - No candidate is substituted.
5. **State-majority is reported beside every result but is not part of the rule.** This is the operator's rule as written. Level 3 found that no model beat state-majority.

## 4. Final training and the one 2025 score
- **Fit rows:** rows with `fit_eligible_when_heldout_2025 = True`. That means target year < 2025 and `earliest_verified_availability` ≤ C(2025) = 2024-03-31 (ADR-0017 §7).
- **Hyperparameters:** the selected candidate's `RandomizedSearchCV` (same grid, same seed, same strategy and framing, at most 30 settings), run with 3 district-grouped inner folds on the fit rows only. The best setting is then refit on all fit rows.
- **Test rows:** every 2025 row of the dataset.
  - They are read once, after §§1–3 are committed.
  - The model, the three baselines (majority and state-majority fitted on the fit rows; persistence = the publication-gated prior, else the fit-row majority) are scored in that **single** run.
- **Reported** (2025, per dataset):
  - macro-F1, balanced accuracy, per-class precision/recall/support, Critical and Over-Exploited recall, and the confusion matrix;
  - per state;
  - the same metrics for majority, state-majority and persistence.
- **No change after the score is seen:** not to the model, the rule, the features or the reports' metric definitions.
  - Any later experiment on 2025 is post hoc and must be labelled so.
  - The 2025 rows can no longer be called an untouched test set.

## 5. Protocol notes
- **Who may compute what on 2025:** only the `test` command, once, after this file and `level4_selection.json` are committed.
  - No 2025 label is read before that, by any Level 4 step.
  - 2025 class counts appear in the Level 2 EDA. The MANUAL_GE2 counts were disclosed there first (Level 2 verification E3-1).
- **Feature set v2:** `config/step4_h12_operator_decisions.json` has no approved entry for a feature set v2. Only S4-D3 (dictionary v1) is approved, so v2 is skipped.
- **Small test sets:** the PRIMARY 2025 test has 52 rows (Critical 2, Semi-Critical 5, Odisha 0). Its per-class results are reported with their supports and are not claimed to be reliable.
