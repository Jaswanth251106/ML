# Level 4 — tuning, imbalance, framings, explainability and the one-shot 2025 test

- **Protocol:** `reports/level4_selection_rule.md`, committed in `708a366` (11:44:47 IST) **before any Level 4 tuning ran** and before any 2025 row was read. The rule's result, `reports/level4_selection.json`, was committed before the single 2025 scoring.
- **Development evidence:** target years 2022–2024 only. Nested CV: outer = the 5 district-grouped folds of Level 3, inner = 3 district-grouped folds, `RandomizedSearchCV` with 30 settings, scoring `f1_macro`, seed 20261204. All preprocessing and oversampling are fitted inside training folds only.
- **Imbalance:** `class_weight='balanced'`, no weights, and random oversampling of the training rows inside each fit. imbalanced-learn was not installed (no network); the project's `RandomOverSampleClassifier` implements random oversampling and is tested never to touch validation rows.
- **Feature set v2: skipped.** `config/step4_h12_operator_decisions.json` has no approved entry for it (only S4-D3, dictionary v1).
- **Cells:** mean ± sample std over the 5 outer folds; a bracketed number = folds in which the metric is defined. "Pooled" = from the confusion matrix summed over the outer folds (hits / official rows).

## GWL_ONLY

### Tuning, imbalance and ordinal framing (4-class; outer folds)

| Candidate | Macro-F1 | Balanced acc. | Critical recall (pooled) | OE recall | SC recall (pooled) | Inner best F1 (mean) | Eligible |
|---|---|---|---|---|---|---|---|
| *majority* | 0.213 ± 0.017 | 0.250 ± 0.000 | 0/14 | 0.000 ± 0.000 | 0/59 | — | — |
| *state_majority* | 0.410 ± 0.077 | 0.436 ± 0.085 | 0/14 | 0.748 ± 0.344 | 0/59 | — | — |
| *persistence* | 0.213 ± 0.017 | 0.250 ± 0.000 | 0/14 | 0.000 ± 0.000 | 0/59 | — | — |
| hist_gradient_boosting|balanced|nominal | 0.366 ± 0.034 | 0.396 ± 0.058 | 0/14 | 0.508 ± 0.237 | 18/59 | 0.380 | no |
| hist_gradient_boosting|balanced|ordinal | 0.344 ± 0.033 | 0.361 ± 0.044 | 0/14 | 0.470 ± 0.213 | 6/59 | 0.390 | no |
| hist_gradient_boosting|none|nominal | 0.357 ± 0.045 | 0.367 ± 0.052 | 0/14 | 0.459 ± 0.187 | 5/59 | 0.377 | no |
| hist_gradient_boosting|none|ordinal | 0.372 ± 0.038 | 0.376 ± 0.049 | 0/14 | 0.447 ± 0.204 | 8/59 | 0.386 | no |
| hist_gradient_boosting|oversample|nominal | 0.363 ± 0.057 | 0.387 ± 0.073 | 0/14 | 0.478 ± 0.252 | 14/59 | 0.384 | no |
| hist_gradient_boosting|oversample|ordinal | 0.364 ± 0.050 | 0.374 ± 0.065 | 0/14 | 0.454 ± 0.213 | 15/59 | 0.390 | no |
| random_forest|balanced|nominal | 0.368 ± 0.032 | 0.399 ± 0.040 | 0/14 | 0.499 ± 0.164 | 21/59 | 0.372 | no |
| random_forest|balanced|ordinal | 0.337 ± 0.044 | 0.376 ± 0.046 | 0/14 | 0.608 ± 0.228 | 1/59 | 0.372 | no |
| random_forest|none|nominal | 0.352 ± 0.053 | 0.358 ± 0.042 | 0/14 | 0.414 ± 0.184 | 5/59 | 0.373 | no |
| random_forest|none|ordinal | 0.343 ± 0.046 | 0.345 ± 0.037 | 0/14 | 0.361 ± 0.158 | 5/59 | 0.390 | no |
| random_forest|oversample|nominal | 0.346 ± 0.044 | 0.371 ± 0.068 | 0/14 | 0.518 ± 0.279 | 10/59 | 0.380 | no |
| random_forest|oversample|ordinal | 0.359 ± 0.037 | 0.370 ± 0.060 | 0/14 | 0.490 ± 0.210 | 10/59 | 0.384 | no |

- Persistence mean outer macro-F1 = 0.2134 (equals majority: no 2022–2024 prior). Rule threshold = persistence + 0.05.
- **Selection: `NO_MODEL_SELECTED`.**

### Binary framing: Safe vs Stressed (SC + C + OE); balanced weights, nested CV

| Model | Macro-F1 | Balanced acc. | Stressed recall | Stressed precision | Safe recall |
|---|---|---|---|---|---|
| *majority* | 0.427 ± 0.034 | 0.500 ± 0.000 | 0.000 ± 0.000 | — | 1.000 ± 0.000 |
| *state_majority* | 0.799 ± 0.145 | 0.770 ± 0.138 | 0.542 ± 0.276 | 0.976 ± 0.053 | 0.997 ± 0.007 |
| *persistence* | 0.427 ± 0.034 | 0.500 ± 0.000 | 0.000 ± 0.000 | — | 1.000 ± 0.000 |
| hist_gradient_boosting | 0.726 ± 0.065 | 0.742 ± 0.050 | 0.635 ± 0.088 | 0.568 ± 0.197 | 0.850 ± 0.052 |
| random_forest | 0.713 ± 0.056 | 0.733 ± 0.051 | 0.623 ± 0.109 | 0.553 ± 0.190 | 0.844 ± 0.049 |

### Explainability: `hist_gradient_boosting|none|ordinal` (best-ranked; no model selected)

Permutation importance on the outer test folds (20 repeats, macro-F1). ![importance](figures/level4/gwl_only_importance.png)

| Feature | Mean drop | Std over folds | Folds > 0 |
|---|---:|---:|---:|
| `gwl_manual_pre_monsoon_depth_m` | +0.0552 | 0.0239 | 5/5 |
| `gwl_telemetric_fluctuation_m` | +0.0182 | 0.0161 | 4/5 |
| `gwl_manual_post_monsoon_depth_m` | +0.0169 | 0.0201 | 4/5 |
| `gwl_telemetric_march_recession_depth_m` | +0.0121 | 0.0171 | 4/5 |
| `gwl_manual_march_recession_depth_m` | +0.0101 | 0.0177 | 3/5 |
| `gwl_telemetric_window_median_depth_m` | +0.0083 | 0.0243 | 3/5 |
| `gwl_telemetric_post_monsoon_depth_m` | +0.0055 | 0.0188 | 4/5 |
| `gwl_telemetric_n_stations` | +0.0053 | 0.0056 | 4/5 |
| `gwl_manual_window_median_depth_m` | +0.0033 | 0.0316 | 3/5 |
| `gwl_manual_fluctuation_m` | -0.0025 | 0.0402 | 3/5 |
| `gwl_manual_n_stations` | -0.0040 | 0.0216 | 3/5 |
| `gwl_telemetric_pre_monsoon_depth_m` | -0.0071 | 0.0224 | 2/5 |

**Does the model only learn the state?**

- Out-of-fold agreement with state-majority predictions: 84.9%.
- State predictable from the features alone (gradient boosting, same outer folds): balanced accuracy 0.697 (Madhya Pradesh 0.627, Odisha 0.805, Rajasthan 0.661).
- Within-state macro-F1, model vs state-majority (folds where the state is in the test fold):

| State | Folds | Model | State-majority | Mean difference | Folds model higher |
|---|---:|---:|---:|---:|---:|
| Madhya Pradesh | 5 | 0.306 | 0.221 | +0.0849 | 4/5 |
| Odisha | 5 | 0.485 | 0.493 | -0.0079 | 1/5 |
| Rajasthan | 5 | 0.262 | 0.317 | -0.0549 | 0/5 |

Per-state confusion matrices (out-of-fold; rows = official, columns = predicted; S / SC / C / OE):

- **Madhya Pradesh** (249 rows) — model: S: 155 / 11 / 3 / 12; SC: 31 / 8 / 0 / 1; C: 2 / 1 / 0 / 1; OE: 15 / 5 / 1 / 3; state-majority: S: 181 / 0 / 0 / 0; SC: 40 / 0 / 0 / 0; C: 4 / 0 / 0 / 0; OE: 24 / 0 / 0 / 0 — [figure](figures/level4/gwl_only_cm_madhya_pradesh.png)
- **Odisha** (430 rows) — model: S: 406 / 4 / 1 / 8; SC: 10 / 0 / 0 / 1; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0; state-majority: S: 419 / 0 / 0 / 0; SC: 11 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0 — [figure](figures/level4/gwl_only_cm_odisha.png)
- **Rajasthan** (124 rows) — model: S: 1 / 0 / 0 / 1; SC: 4 / 0 / 0 / 4; C: 6 / 1 / 0 / 3; OE: 39 / 8 / 2 / 55; state-majority: S: 0 / 0 / 0 / 2; SC: 0 / 0 / 0 / 8; C: 0 / 0 / 0 / 10; OE: 0 / 0 / 0 / 104 — [figure](figures/level4/gwl_only_cm_rajasthan.png)

20 worst out-of-fold errors (of 175; ranked by ordinal distance, then by the model's probability of the true class):

| # | Block (LGD) | District | State | Year | True | Predicted | Distance | P(true) | P(pred) |
|---:|---|---|---|---|---|---|---:|---:|---:|
| 1 | 4006 | 430 | Madhya Pradesh | 2023 | Over-Exploited | Safe | 3 | 0.000 | 1.000 |
| 2 | 738 | 109 | Rajasthan | 2023 | Over-Exploited | Safe | 3 | 0.000 | 1.000 |
| 3 | 730 | 108 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.999 |
| 4 | 767 | 112 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.596 |
| 5 | 4038 | 435 | Madhya Pradesh | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.987 |
| 6 | 3950 | 423 | Madhya Pradesh | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.984 |
| 7 | 3927 | 419 | Madhya Pradesh | 2022 | Over-Exploited | Safe | 3 | 0.001 | 0.832 |
| 8 | 3948 | 423 | Madhya Pradesh | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.949 |
| 9 | 3819 | 403 | Madhya Pradesh | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.996 |
| 10 | 644 | 95 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.979 |
| 11 | 642 | 95 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.001 | 0.969 |
| 12 | 3929 | 419 | Madhya Pradesh | 2024 | Over-Exploited | Safe | 3 | 0.002 | 0.996 |
| 13 | 769 | 113 | Rajasthan | 2022 | Over-Exploited | Safe | 3 | 0.002 | 0.987 |
| 14 | 767 | 112 | Rajasthan | 2023 | Over-Exploited | Safe | 3 | 0.002 | 0.994 |
| 15 | 3946 | 422 | Madhya Pradesh | 2024 | Over-Exploited | Safe | 3 | 0.007 | 0.711 |
| 16 | 709 | 105 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.007 | 0.717 |
| 17 | 3588 | 373 | Odisha | 2022 | Safe | Over-Exploited | 3 | 0.008 | 0.828 |
| 18 | 648 | 95 | Rajasthan | 2023 | Over-Exploited | Safe | 3 | 0.013 | 0.535 |
| 19 | 3562 | 371 | Odisha | 2022 | Safe | Over-Exploited | 3 | 0.015 | 0.967 |
| 20 | 653 | 95 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.018 | 0.865 |

## PRIMARY

### Tuning, imbalance and ordinal framing (4-class; outer folds)

| Candidate | Macro-F1 | Balanced acc. | Critical recall (pooled) | OE recall | SC recall (pooled) | Inner best F1 (mean) | Eligible |
|---|---|---|---|---|---|---|---|
| *majority* | 0.182 ± 0.037 | 0.267 ± 0.037 | 0/10 | 1.000 ± 0.000 | 0/12 | — | — |
| *state_majority* | 0.494 ± 0.066 | 0.525 ± 0.056 | 0/10 | 1.000 ± 0.000 | 0/12 | — | — |
| *persistence* | 0.182 ± 0.037 | 0.267 ± 0.037 | 0/10 | 1.000 ± 0.000 | 0/12 | — | — |
| hist_gradient_boosting|balanced|nominal | 0.406 ± 0.084 | 0.421 ± 0.083 | 0/10 | 0.728 ± 0.154 | 1/12 | 0.382 | no |
| hist_gradient_boosting|balanced|ordinal | 0.397 ± 0.099 | 0.416 ± 0.159 | 1/10 | 0.648 ± 0.145 | 1/12 | 0.363 | yes |
| hist_gradient_boosting|none|nominal | 0.375 ± 0.014 | 0.390 ± 0.023 | 0/10 | 0.816 ± 0.149 | 0/12 | 0.367 | no |
| hist_gradient_boosting|none|ordinal | 0.387 ± 0.084 | 0.397 ± 0.083 | 2/10 | 0.726 ± 0.209 | 0/12 | 0.370 | yes |
| hist_gradient_boosting|oversample|nominal | 0.359 ± 0.046 | 0.363 ± 0.047 | 0/10 | 0.684 ± 0.112 | 0/12 | 0.380 | no |
| hist_gradient_boosting|oversample|ordinal | 0.384 ± 0.088 | 0.395 ± 0.145 | 1/10 | 0.558 ± 0.181 | 1/12 | 0.358 | yes |
| random_forest|balanced|nominal | 0.344 ± 0.080 | 0.337 ± 0.100 | 0/10 | 0.600 ± 0.137 | 1/12 | 0.374 | no |
| random_forest|balanced|ordinal | 0.434 ± 0.157 | 0.448 ± 0.120 | 0/10 | 0.812 ± 0.097 | 1/12 | 0.409 | no |
| random_forest|none|nominal | 0.413 ± 0.058 | 0.461 ± 0.083 | 0/10 | 0.885 ± 0.071 | 1/12 | 0.382 | no |
| random_forest|none|ordinal | 0.429 ± 0.131 | 0.447 ± 0.120 | 0/10 | 0.874 ± 0.094 | 1/12 | 0.398 | no |
| random_forest|oversample|nominal | 0.405 ± 0.072 | 0.454 ± 0.118 | 0/10 | 0.703 ± 0.132 | 3/12 | 0.358 | no |
| random_forest|oversample|ordinal | 0.405 ± 0.068 | 0.435 ± 0.110 | 1/10 | 0.565 ± 0.251 | 3/12 | 0.366 | **chosen** |

- Persistence mean outer macro-F1 = 0.1818 (equals majority: no 2022–2024 prior). Rule threshold = persistence + 0.05.
- **Selection: `random_forest|oversample|ordinal`.**

### Binary framing: Safe vs Stressed (SC + C + OE); balanced weights, nested CV

| Model | Macro-F1 | Balanced acc. | Stressed recall | Stressed precision | Safe recall |
|---|---|---|---|---|---|
| *majority* | 0.391 ± 0.036 | 0.500 ± 0.000 | 1.000 ± 0.000 | 0.647 ± 0.096 | 0.000 ± 0.000 |
| *state_majority* | 0.965 ± 0.030 | 0.970 ± 0.033 | 0.964 ± 0.021 | 0.982 ± 0.041 | 0.975 ± 0.056 |
| *persistence* | 0.391 ± 0.036 | 0.500 ± 0.000 | 1.000 ± 0.000 | 0.647 ± 0.096 | 0.000 ± 0.000 |
| hist_gradient_boosting | 0.774 ± 0.099 | 0.779 ± 0.108 | 0.890 ± 0.056 | 0.820 ± 0.127 | 0.668 ± 0.195 |
| random_forest | 0.774 ± 0.083 | 0.776 ± 0.091 | 0.881 ± 0.049 | 0.824 ± 0.106 | 0.671 ± 0.151 |

### Explainability: `random_forest|oversample|ordinal` (selected)

Permutation importance on the outer test folds (20 repeats, macro-F1). ![importance](figures/level4/primary_importance.png)

| Feature | Mean drop | Std over folds | Folds > 0 |
|---|---:|---:|---:|
| `rf_wet_day_fraction` | +0.0834 | 0.0287 | 5/5 |
| `gwl_manual_n_stations` | +0.0426 | 0.0700 | 4/5 |
| `rf_mean_daily_mm` | +0.0278 | 0.0496 | 4/5 |
| `gwl_manual_pre_monsoon_depth_m` | +0.0219 | 0.0288 | 4/5 |
| `gwl_telemetric_fluctuation_m` | +0.0165 | 0.0254 | 4/5 |
| `rf_n_stations` | +0.0146 | 0.0447 | 3/5 |
| `gwl_telemetric_n_stations` | +0.0140 | 0.0275 | 4/5 |
| `gwl_telemetric_march_recession_depth_m` | +0.0079 | 0.0553 | 1/5 |
| `gwl_telemetric_window_median_depth_m` | +0.0075 | 0.0540 | 1/5 |
| `gwl_manual_fluctuation_m` | +0.0059 | 0.0347 | 2/5 |
| `gwl_telemetric_post_monsoon_depth_m` | +0.0044 | 0.0506 | 1/5 |
| `gwl_manual_window_median_depth_m` | +0.0042 | 0.0331 | 2/5 |
| `rf_monsoon_jjas_mean_daily_mm` | +0.0032 | 0.0340 | 2/5 |
| `gwl_manual_post_monsoon_depth_m` | +0.0027 | 0.0306 | 1/5 |
| `gwl_telemetric_pre_monsoon_depth_m` | -0.0073 | 0.0113 | 1/5 |
| `gwl_manual_march_recession_depth_m` | -0.0110 | 0.0293 | 2/5 |

**Does the model only learn the state?**

- Out-of-fold agreement with state-majority predictions: 60.2%.
- State predictable from the features alone (gradient boosting, same outer folds): balanced accuracy 0.633 (Madhya Pradesh 0.500, Odisha 0.556, Rajasthan 0.843).
- Within-state macro-F1, model vs state-majority (folds where the state is in the test fold):

| State | Folds | Model | State-majority | Mean difference | Folds model higher |
|---|---:|---:|---:|---:|---:|
| Madhya Pradesh | 5 | 0.535 | 0.581 | -0.0458 | 2/5 |
| Odisha | 5 | 1.000 | 1.000 | +0.0000 | 0/5 |
| Rajasthan | 5 | 0.282 | 0.330 | -0.0483 | 1/5 |

Per-state confusion matrices (out-of-fold; rows = official, columns = predicted; S / SC / C / OE):

- **Madhya Pradesh** (48 rows) — model: S: 23 / 4 / 8 / 9; SC: 2 / 2 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0; state-majority: S: 44 / 0 / 0 / 0; SC: 4 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0 — [figure](figures/level4/primary_cm_madhya_pradesh.png)
- **Odisha** (18 rows) — model: S: 18 / 0 / 0 / 0; SC: 0 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0; state-majority: S: 18 / 0 / 0 / 0; SC: 0 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0 — [figure](figures/level4/primary_cm_odisha.png)
- **Rajasthan** (115 rows) — model: S: 0 / 0 / 0 / 2; SC: 0 / 1 / 2 / 5; C: 0 / 3 / 1 / 6; OE: 9 / 12 / 21 / 53; state-majority: S: 0 / 0 / 0 / 2; SC: 0 / 0 / 0 / 8; C: 0 / 0 / 0 / 10; OE: 0 / 0 / 0 / 95 — [figure](figures/level4/primary_cm_rajasthan.png)

20 worst out-of-fold errors (of 83; ranked by ordinal distance, then by the model's probability of the true class):

| # | Block (LGD) | District | State | Year | True | Predicted | Distance | P(true) | P(pred) |
|---:|---|---|---|---|---|---|---:|---:|---:|
| 1 | 699 | 103 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.017 | 0.857 |
| 2 | 711 | 105 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.040 | 0.680 |
| 3 | 698 | 103 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.043 | 0.957 |
| 4 | 652 | 629 | Rajasthan | 2023 | Over-Exploited | Safe | 3 | 0.083 | 0.917 |
| 5 | 640 | 629 | Rajasthan | 2023 | Over-Exploited | Safe | 3 | 0.102 | 0.898 |
| 6 | 3964 | 425 | Madhya Pradesh | 2022 | Safe | Over-Exploited | 3 | 0.168 | 0.556 |
| 7 | 3965 | 425 | Madhya Pradesh | 2022 | Safe | Over-Exploited | 3 | 0.191 | 0.454 |
| 8 | 3963 | 425 | Madhya Pradesh | 2022 | Safe | Over-Exploited | 3 | 0.211 | 0.614 |
| 9 | 681 | 101 | Rajasthan | 2024 | Safe | Over-Exploited | 3 | 0.259 | 0.741 |
| 10 | 650 | 95 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.265 | 0.509 |
| 11 | 3772 | 395 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.280 | 0.630 |
| 12 | 3922 | 418 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.309 | 0.691 |
| 13 | 3966 | 425 | Madhya Pradesh | 2022 | Safe | Over-Exploited | 3 | 0.315 | 0.428 |
| 14 | 3890 | 413 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.321 | 0.351 |
| 15 | 4019 | 638 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.346 | 0.354 |
| 16 | 3922 | 418 | Madhya Pradesh | 2023 | Safe | Over-Exploited | 3 | 0.360 | 0.640 |
| 17 | 682 | 101 | Rajasthan | 2024 | Safe | Over-Exploited | 3 | 0.418 | 0.582 |
| 18 | 738 | 109 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.440 | 0.560 |
| 19 | 783 | 115 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.440 | 0.487 |
| 20 | 709 | 105 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.450 | 0.550 |

## MANUAL_GE2

### Tuning, imbalance and ordinal framing (4-class; outer folds)

| Candidate | Macro-F1 | Balanced acc. | Critical recall (pooled) | OE recall | SC recall (pooled) | Inner best F1 (mean) | Eligible |
|---|---|---|---|---|---|---|---|
| *majority* | 0.203 ± 0.037 | 0.267 ± 0.037 | 0/19 | 1.000 ± 0.000 | 0/20 | — | — |
| *state_majority* | 0.466 ± 0.025 | 0.491 ± 0.015 | 0/19 | 1.000 ± 0.000 | 0/20 | — | — |
| *persistence* | 0.203 ± 0.037 | 0.267 ± 0.037 | 0/19 | 1.000 ± 0.000 | 0/20 | — | — |
| hist_gradient_boosting|balanced|nominal | 0.394 ± 0.041 | 0.417 ± 0.060 | 0/19 | 0.823 ± 0.126 | 0/20 | 0.419 | no |
| hist_gradient_boosting|balanced|ordinal | 0.393 ± 0.035 | 0.404 ± 0.050 | 1/19 | 0.794 ± 0.134 | 0/20 | 0.416 | yes |
| hist_gradient_boosting|none|nominal | 0.402 ± 0.041 | 0.426 ± 0.037 | 0/19 | 0.873 ± 0.080 | 0/20 | 0.422 | no |
| hist_gradient_boosting|none|ordinal | 0.403 ± 0.037 | 0.421 ± 0.053 | 1/19 | 0.824 ± 0.130 | 0/20 | 0.414 | **chosen** |
| hist_gradient_boosting|oversample|nominal | 0.401 ± 0.037 | 0.426 ± 0.049 | 0/19 | 0.866 ± 0.094 | 0/20 | 0.421 | no |
| hist_gradient_boosting|oversample|ordinal | 0.401 ± 0.052 | 0.413 ± 0.104 | 2/19 | 0.701 ± 0.160 | 1/20 | 0.412 | yes |
| random_forest|balanced|nominal | 0.375 ± 0.028 | 0.376 ± 0.056 | 0/19 | 0.631 ± 0.151 | 1/20 | 0.426 | no |
| random_forest|balanced|ordinal | 0.407 ± 0.022 | 0.445 ± 0.034 | 0/19 | 0.895 ± 0.108 | 0/20 | 0.391 | no |
| random_forest|none|nominal | 0.412 ± 0.038 | 0.447 ± 0.042 | 0/19 | 0.915 ± 0.081 | 0/20 | 0.419 | no |
| random_forest|none|ordinal | 0.425 ± 0.030 | 0.449 ± 0.041 | 0/19 | 0.949 ± 0.060 | 0/20 | 0.404 | no |
| random_forest|oversample|nominal | 0.395 ± 0.056 | 0.412 ± 0.065 | 0/19 | 0.833 ± 0.139 | 0/20 | 0.411 | no |
| random_forest|oversample|ordinal | 0.378 ± 0.086 | 0.385 ± 0.119 | 1/19 | 0.698 ± 0.246 | 0/20 | 0.417 | yes |

- Persistence mean outer macro-F1 = 0.2034 (equals majority: no 2022–2024 prior). Rule threshold = persistence + 0.05.
- **Selection: `hist_gradient_boosting|none|ordinal`.**

### Binary framing: Safe vs Stressed (SC + C + OE); balanced weights, nested CV

| Model | Macro-F1 | Balanced acc. | Stressed recall | Stressed precision | Safe recall |
|---|---|---|---|---|---|
| *majority* | 0.427 ± 0.028 | 0.500 ± 0.000 | 1.000 ± 0.000 | 0.749 ± 0.085 | 0.000 ± 0.000 |
| *state_majority* | 0.923 ± 0.097 | 0.925 ± 0.115 | 0.983 ± 0.010 | 0.946 ± 0.085 | 0.866 ± 0.228 |
| *persistence* | 0.427 ± 0.028 | 0.500 ± 0.000 | 1.000 ± 0.000 | 0.749 ± 0.085 | 0.000 ± 0.000 |
| hist_gradient_boosting | 0.826 ± 0.121 | 0.849 ± 0.141 | 0.922 ± 0.065 | 0.908 ± 0.116 | 0.776 ± 0.281 |
| random_forest | 0.829 ± 0.128 | 0.856 ± 0.138 | 0.909 ± 0.080 | 0.919 ± 0.107 | 0.804 ± 0.270 |

### Explainability: `hist_gradient_boosting|none|ordinal` (selected)

Permutation importance on the outer test folds (20 repeats, macro-F1). ![importance](figures/level4/manual_ge2_importance.png)

| Feature | Mean drop | Std over folds | Folds > 0 |
|---|---:|---:|---:|
| `gwl_manual_n_stations` | +0.0994 | 0.0499 | 5/5 |
| `rf_n_stations` | +0.0009 | 0.0042 | 2/5 |
| `gwl_manual_post_monsoon_depth_m` | +0.0006 | 0.0092 | 3/5 |
| `gwl_manual_march_recession_depth_m` | +0.0003 | 0.0020 | 1/5 |
| `gwl_telemetric_n_stations` | -0.0002 | 0.0003 | 0/5 |
| `rf_monsoon_jjas_mean_daily_mm` | -0.0004 | 0.0070 | 2/5 |
| `gwl_telemetric_window_median_depth_m` | -0.0016 | 0.0037 | 0/5 |
| `gwl_telemetric_pre_monsoon_depth_m` | -0.0022 | 0.0037 | 0/5 |
| `gwl_telemetric_fluctuation_m` | -0.0025 | 0.0036 | 0/5 |
| `gwl_telemetric_march_recession_depth_m` | -0.0025 | 0.0047 | 0/5 |
| `gwl_telemetric_post_monsoon_depth_m` | -0.0038 | 0.0052 | 0/5 |
| `gwl_manual_window_median_depth_m` | -0.0061 | 0.0339 | 3/5 |
| `rf_mean_daily_mm` | -0.0163 | 0.0216 | 1/5 |
| `rf_wet_day_fraction` | -0.0165 | 0.0147 | 0/5 |
| `gwl_manual_pre_monsoon_depth_m` | -0.0243 | 0.0442 | 0/5 |
| `gwl_manual_fluctuation_m` | -0.0270 | 0.0230 | 1/5 |

**Does the model only learn the state?**

- Out-of-fold agreement with state-majority predictions: 82.2%.
- State predictable from the features alone (gradient boosting, same outer folds): balanced accuracy 0.745 (Madhya Pradesh 0.714, Odisha 0.556, Rajasthan 0.966).
- Within-state macro-F1, model vs state-majority (folds where the state is in the test fold):

| State | Folds | Model | State-majority | Mean difference | Folds model higher |
|---|---:|---:|---:|---:|---:|
| Madhya Pradesh | 5 | 0.496 | 0.573 | -0.0774 | 0/5 |
| Odisha | 5 | 0.978 | 1.000 | -0.0222 | 0/5 |
| Rajasthan | 5 | 0.264 | 0.281 | -0.0167 | 2/5 |

Per-state confusion matrices (out-of-fold; rows = official, columns = predicted; S / SC / C / OE):

- **Madhya Pradesh** (49 rows) — model: S: 35 / 1 / 0 / 9; SC: 4 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0; state-majority: S: 45 / 0 / 0 / 0; SC: 4 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0 — [figure](figures/level4/manual_ge2_cm_madhya_pradesh.png)
- **Odisha** (18 rows) — model: S: 17 / 1 / 0 / 0; SC: 0 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0; state-majority: S: 18 / 0 / 0 / 0; SC: 0 / 0 / 0 / 0; C: 0 / 0 / 0 / 0; OE: 0 / 0 / 0 / 0 — [figure](figures/level4/manual_ge2_cm_odisha.png)
- **Rajasthan** (236 rows) — model: S: 0 / 0 / 3 / 10; SC: 1 / 0 / 3 / 12; C: 0 / 2 / 1 / 16; OE: 16 / 8 / 9 / 155; state-majority: S: 0 / 0 / 0 / 13; SC: 0 / 0 / 0 / 16; C: 0 / 0 / 0 / 19; OE: 0 / 0 / 0 / 188 — [figure](figures/level4/manual_ge2_cm_rajasthan.png)

20 worst out-of-fold errors (of 95; ranked by ordinal distance, then by the model's probability of the true class):

| # | Block (LGD) | District | State | Year | True | Predicted | Distance | P(true) | P(pred) |
|---:|---|---|---|---|---|---|---:|---:|---:|
| 1 | 3963 | 425 | Madhya Pradesh | 2022 | Safe | Over-Exploited | 3 | 0.001 | 0.973 |
| 2 | 3849 | 407 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.001 | 0.711 |
| 3 | 772 | 113 | Rajasthan | 2023 | Over-Exploited | Safe | 3 | 0.002 | 0.981 |
| 4 | 772 | 113 | Rajasthan | 2022 | Over-Exploited | Safe | 3 | 0.005 | 0.995 |
| 5 | 682 | 101 | Rajasthan | 2022 | Safe | Over-Exploited | 3 | 0.011 | 0.937 |
| 6 | 682 | 101 | Rajasthan | 2023 | Safe | Over-Exploited | 3 | 0.011 | 0.937 |
| 7 | 682 | 101 | Rajasthan | 2024 | Safe | Over-Exploited | 3 | 0.011 | 0.923 |
| 8 | 683 | 101 | Rajasthan | 2022 | Safe | Over-Exploited | 3 | 0.011 | 0.925 |
| 9 | 683 | 101 | Rajasthan | 2024 | Safe | Over-Exploited | 3 | 0.011 | 0.929 |
| 10 | 681 | 101 | Rajasthan | 2022 | Safe | Over-Exploited | 3 | 0.011 | 0.908 |
| 11 | 681 | 101 | Rajasthan | 2023 | Safe | Over-Exploited | 3 | 0.011 | 0.920 |
| 12 | 681 | 101 | Rajasthan | 2024 | Safe | Over-Exploited | 3 | 0.011 | 0.885 |
| 13 | 3998 | 429 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.014 | 0.492 |
| 14 | 683 | 101 | Rajasthan | 2023 | Safe | Over-Exploited | 3 | 0.015 | 0.929 |
| 15 | 768 | 113 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.018 | 0.982 |
| 16 | 6614 | 101 | Rajasthan | 2022 | Safe | Over-Exploited | 3 | 0.018 | 0.937 |
| 17 | 4040 | 436 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.020 | 0.877 |
| 18 | 4023 | 433 | Madhya Pradesh | 2024 | Safe | Over-Exploited | 3 | 0.023 | 0.845 |
| 19 | 3966 | 425 | Madhya Pradesh | 2022 | Safe | Over-Exploited | 3 | 0.024 | 0.787 |
| 20 | 6824 | 113 | Rajasthan | 2024 | Over-Exploited | Safe | 3 | 0.032 | 0.857 |

## One-shot 2025 test (scored once, after the rule and selection were committed)

- Commit at scoring time: `ebf96af439`. Fit rows = `fit_eligible_when_heldout_2025` (label available by 2024-03-31); test rows = all 2025 rows. Baselines fitted on the same fit rows.

### GWL_ONLY

- Fit rows 326 (S 255, SC 8, C 4, OE 59); test rows 362 (S 252, SC 41, C 8, OE 61); by state Madhya Pradesh 131, Odisha 169, Rajasthan 62.
- Model: `NO_MODEL_SELECTED`.
- Persistence: 362 of 362 test rows have a publication-gated prior; the rest get the fit-row majority (Safe).

| Method | Macro-F1 | Balanced acc. | Recall S / SC / C / OE | Precision S / SC / C / OE | Support S / SC / C / OE |
|---|---|---|---|---|---|
| majority | 0.205 | 0.250 | 1.00 / 0.00 / 0.00 / 0.00 | 0.70 / — / — / — | 252 / 41 / 8 / 61 |
| state_majority | 0.413 | 0.437 | 0.99 / 0.00 / 0.00 / 0.75 | 0.83 / — / — / 0.74 | 252 / 41 / 8 / 61 |
| persistence | 0.867 | 0.857 | 1.00 / 0.80 / 0.62 / 1.00 | 0.98 / 0.94 / 0.62 / 0.97 | 252 / 41 / 8 / 61 |

Per state (macro-F1 / balanced accuracy):

| Method | Madhya Pradesh | Odisha | Rajasthan |
|---|---|---|---|
| majority | 0.200 / 0.250 | 0.491 / 0.500 | 0.016 / 0.250 |
| state_majority | 0.200 / 0.250 | 0.491 / 0.500 | 0.213 / 0.250 |
| persistence | 0.926 / 0.888 | 0.953 / 0.917 | 0.798 / 0.789 |

Confusion matrices (rows = official, columns = predicted; S / SC / C / OE):

- **majority:** S: 252 / 0 / 0 / 0; SC: 41 / 0 / 0 / 0; C: 8 / 0 / 0 / 0; OE: 61 / 0 / 0 / 0 — [figure](figures/level4/test2025_gwl_only_majority.png)
- **state_majority:** S: 250 / 0 / 0 / 2; SC: 32 / 0 / 0 / 9; C: 3 / 0 / 0 / 5; OE: 15 / 0 / 0 / 46 — [figure](figures/level4/test2025_gwl_only_state_majority.png)
- **persistence:** S: 252 / 0 / 0 / 0; SC: 4 / 33 / 3 / 1; C: 0 / 2 / 5 / 1; OE: 0 / 0 / 0 / 61 — [figure](figures/level4/test2025_gwl_only_persistence.png)

### PRIMARY

- Fit rows 81 (S 24, SC 2, C 4, OE 51); test rows 52 (S 14, SC 5, C 2, OE 31); by state Madhya Pradesh 15, Rajasthan 37.
- Model: `random_forest|oversample|ordinal`, tuned on the fit rows (inner best F1 0.360); parameters `{"estimator__estimator__clf__n_estimators": 100, "estimator__estimator__clf__min_samples_leaf": 4, "estimator__estimator__clf__max_features": 0.5, "estimator__estimator__clf__max_depth": 12}`.
- Persistence: 52 of 52 test rows have a publication-gated prior; the rest get the fit-row majority (Over-Exploited).

| Method | Macro-F1 | Balanced acc. | Recall S / SC / C / OE | Precision S / SC / C / OE | Support S / SC / C / OE |
|---|---|---|---|---|---|
| majority | 0.187 | 0.250 | 0.00 / 0.00 / 0.00 / 1.00 | — / — / — / 0.60 | 14 / 5 / 2 / 31 |
| state_majority | 0.469 | 0.500 | 1.00 / 0.00 / 0.00 / 1.00 | 0.93 / — / — / 0.84 | 14 / 5 / 2 / 31 |
| persistence | 0.825 | 0.825 | 1.00 / 0.80 / 0.50 / 1.00 | 1.00 / 0.80 / 0.50 / 1.00 | 14 / 5 / 2 / 31 |
| model | 0.298 | 0.270 | 0.43 / 0.20 / 0.00 / 0.45 | 0.60 / 0.12 / 0.00 / 0.67 | 14 / 5 / 2 / 31 |

Per state (macro-F1 / balanced accuracy):

| Method | Madhya Pradesh | Rajasthan |
|---|---|---|
| majority | 0.000 / 0.000 | 0.304 / 0.333 |
| state_majority | 0.483 / 0.500 | 0.304 / 0.333 |
| persistence | 1.000 / 1.000 | 0.750 / 0.750 |
| model | 0.286 / 0.214 | 0.265 / 0.234 |

Confusion matrices (rows = official, columns = predicted; S / SC / C / OE):

- **majority:** S: 0 / 0 / 0 / 14; SC: 0 / 0 / 0 / 5; C: 0 / 0 / 0 / 2; OE: 0 / 0 / 0 / 31 — [figure](figures/level4/test2025_primary_majority.png)
- **state_majority:** S: 14 / 0 / 0 / 0; SC: 1 / 0 / 0 / 4; C: 0 / 0 / 0 / 2; OE: 0 / 0 / 0 / 31 — [figure](figures/level4/test2025_primary_state_majority.png)
- **persistence:** S: 14 / 0 / 0 / 0; SC: 0 / 4 / 1 / 0; C: 0 / 1 / 1 / 0; OE: 0 / 0 / 0 / 31 — [figure](figures/level4/test2025_primary_persistence.png)
- **model:** S: 6 / 2 / 1 / 5; SC: 1 / 1 / 2 / 1; C: 0 / 1 / 0 / 1; OE: 3 / 4 / 10 / 14 — [figure](figures/level4/test2025_primary_model.png)

### MANUAL_GE2

- Fit rows 181 (S 33, SC 10, C 12, OE 126); test rows 64 (S 14, SC 6, C 4, OE 40); by state Madhya Pradesh 15, Rajasthan 49.
- Model: `hist_gradient_boosting|none|ordinal`, tuned on the fit rows (inner best F1 0.440); parameters `{"estimator__clf__min_samples_leaf": 5, "estimator__clf__max_leaf_nodes": 7, "estimator__clf__max_iter": 200, "estimator__clf__max_depth": null, "estimator__clf__learning_rate": 0.1, "estimator__clf__l2_regularization": 1.0}`.
- Persistence: 64 of 64 test rows have a publication-gated prior; the rest get the fit-row majority (Over-Exploited).

| Method | Macro-F1 | Balanced acc. | Recall S / SC / C / OE | Precision S / SC / C / OE | Support S / SC / C / OE |
|---|---|---|---|---|---|
| majority | 0.192 | 0.250 | 0.00 / 0.00 / 0.00 / 1.00 | — / — / — / 0.62 | 14 / 6 / 4 / 40 |
| state_majority | 0.466 | 0.500 | 1.00 / 0.00 / 0.00 / 1.00 | 0.93 / — / — / 0.82 | 14 / 6 / 4 / 40 |
| persistence | 0.861 | 0.854 | 1.00 / 0.67 / 0.75 / 1.00 | 0.93 / 0.80 / 0.75 / 1.00 | 14 / 6 / 4 / 40 |
| model | 0.558 | 0.567 | 1.00 / 0.17 / 0.25 / 0.85 | 0.88 / 0.25 / 0.25 / 0.85 | 14 / 6 / 4 / 40 |

Per state (macro-F1 / balanced accuracy):

| Method | Madhya Pradesh | Rajasthan |
|---|---|---|
| majority | 0.000 / 0.000 | 0.300 / 0.333 |
| state_majority | 0.483 / 0.500 | 0.300 / 0.333 |
| persistence | 1.000 / 1.000 | 0.806 / 0.783 |
| model | 0.483 / 0.500 | 0.441 / 0.433 |

Confusion matrices (rows = official, columns = predicted; S / SC / C / OE):

- **majority:** S: 0 / 0 / 0 / 14; SC: 0 / 0 / 0 / 6; C: 0 / 0 / 0 / 4; OE: 0 / 0 / 0 / 40 — [figure](figures/level4/test2025_manual_ge2_majority.png)
- **state_majority:** S: 14 / 0 / 0 / 0; SC: 1 / 0 / 0 / 5; C: 0 / 0 / 0 / 4; OE: 0 / 0 / 0 / 40 — [figure](figures/level4/test2025_manual_ge2_state_majority.png)
- **persistence:** S: 14 / 0 / 0 / 0; SC: 1 / 4 / 1 / 0; C: 0 / 1 / 3 / 0; OE: 0 / 0 / 0 / 40 — [figure](figures/level4/test2025_manual_ge2_persistence.png)
- **model:** S: 14 / 0 / 0 / 0; SC: 1 / 1 / 1 / 3; C: 0 / 0 / 1 / 3; OE: 1 / 3 / 2 / 34 — [figure](figures/level4/test2025_manual_ge2_model.png)

## Conclusion (written after the single 2025 scoring; no model, rule, feature or metric was changed after it)

All numbers come from the tables above. Differences are exact, not rounded up. Scope: three pilot states and the 2025 H12 test. This is retrospective assembly, not an operational forecast.

### 1. 2025 test: the publication-gated persistence baseline beats everything, by a wide margin
Every 2025 test row has a prior, mostly the 2023 assessment. Carrying it forward gives:

| Dataset | Persistence macro-F1 | Persistence balanced accuracy |
|---|---:|---:|
| GWL_ONLY | **0.8674** | 0.8575 |
| PRIMARY | **0.8250** | 0.8250 |
| MANUAL_GE2 | **0.8607** | 0.8542 |

- It recovers Critical rows: 5/8, 1/2 and 3/4.
- Its only errors are adjacent-class moves between Semi-Critical, Critical and Over-Exploited, and a few Semi-Critical → Safe changes.
- **Categories changed little between the 2023 and 2025 assessments.** Any environmental model has to beat that, not majority or state-majority.

### 2. Selected models on 2025
- **MANUAL_GE2** (`hist_gradient_boosting|none|ordinal`):
  - **Macro-F1 0.5583.** That is +0.3660 over majority and +0.0922 over state-majority, but **−0.3024 below persistence**.
  - **Balanced accuracy 0.5667.** That is +0.0667 over state-majority and −0.2875 below persistence.
  - It recovers 1/4 Critical, 1/6 Semi-Critical and 34/40 Over-Exploited, and all 14 Safe rows.
  - Within Rajasthan its macro-F1 is 0.4407, against 0.2996 for state-majority and 0.8056 for persistence.
- **PRIMARY** (`random_forest|oversample|ordinal`):
  - **Macro-F1 0.2981.** That is +0.1114 over majority, but **−0.1712 below state-majority** and **−0.5269 below persistence**.
  - **Balanced accuracy 0.2700.** That is only +0.0200 over majority.
  - It recovers 0/2 Critical. It predicts 10 of the 31 Over-Exploited rows as Critical, and recovers 6/14 Safe.
  - It was fitted on only 81 rows, 4 of them Critical.
- **GWL_ONLY:** no candidate met the rule (0 pooled Critical hits in every candidate), so only baselines were scored.
- **Size of the evidence:** the 2025 tests are small (52 and 64 rows, with 2 and 4 Critical rows), and one test year is one draw. These numbers are not stable estimates.

### 3. The selection rule was weaker than the test
- **Persistence was unmeasurable in development.** Rule (a) compared candidates with persistence on 2022–2024, where no row has a prior, so it was really a comparison with majority. On 2025, persistence is the strongest method.
- **Rule (b) rested on single hits.** PRIMARY's choice (1 Critical hit out of 10) and MANUAL_GE2's choice (1 of 19) passed it on one row each.
- Both weaknesses were visible in the rule before the test. The rule was applied as written and has not been changed.

### 4. Development results (nested CV, 2022–2024)
- **Tuning against Level 3:** tuning plus the imbalance and ordinal options moved the best mean outer macro-F1 a little:

  | Dataset | Level 3 best | Level 4 best |
  |---|---:|---:|
  | GWL_ONLY | 0.372 | 0.3720 |
  | PRIMARY | 0.373 | 0.4336 |
  | MANUAL_GE2 | 0.421 | 0.4247 |

  The PRIMARY gain is within its fold std (± 0.157).
- **Against state-majority (dev):** no candidate beats it in any dataset (0.410, 0.494, 0.466).
- **Imbalance strategies:** none dominates.
  - Balanced weights and oversampling do not recover Critical. Pooled Critical hits are 0–2 for every candidate.
  - Ordinal framing ranks first in GWL_ONLY and MANUAL_GE2 by macro-F1, and was the only framing with Critical hits.
- **Binary Safe vs Stressed (dev):** state-majority again beats both models.

  | Dataset | State-majority macro-F1 | Gradient boosting | Random forest |
  |---|---:|---:|---:|
  | GWL_ONLY | 0.799 | 0.726 | 0.713 |
  | PRIMARY | 0.965 | 0.774 | 0.774 |
  | MANUAL_GE2 | 0.923 | 0.826 | 0.829 |

  The models have higher Stressed recall than state-majority only in GWL_ONLY: 0.635 and 0.623 against 0.542.

### 5. What the models learn
- **State is partly recoverable from the features.** From the features alone, a classifier predicts the state with balanced accuracy 0.697 (GWL_ONLY), 0.633 (PRIMARY) and 0.745 (MANUAL_GE2).
- **The models largely follow the state rule.** Out-of-fold predictions agree with state-majority on 84.9 %, 60.2 % and 82.2 % of rows.
- **Top permutation importances:**
  - **MANUAL_GE2:** the Manual station count (`gwl_manual_n_stations`, +0.0994 macro-F1). That is monitoring density, not hydrology.
  - **PRIMARY:** the wet-day fraction (a regional climate signal, +0.0834) and again the Manual station count.
  - **GWL_ONLY:** the Manual pre-monsoon depth (+0.0552, 5/5 folds). This is the most hydrologically meaningful signal found.
- **Within states, the models do not beat state-majority** in out-of-fold macro-F1, with one exception: Madhya Pradesh in GWL_ONLY (+0.0849, 4/5 folds). Rajasthan is lower in all three datasets.

### 6. Bottom line
- With dictionary-v1 features, the environmental models do not reach a usable H12 classifier for these three states.
  - On the only chronological test, they lose clearly to carrying the last official category forward.
  - In development they do not beat the state rule.
- The one positive result (MANUAL_GE2 2025 above state-majority) rests on 64 rows and one draw. It is not evidence of skill beyond persistence.
- **No nationwide, operational or Critical-recall claim can be made.**
- **The 2025 rows are now used.** Any further experiment scored on them is post hoc and must be labelled so.
- **Reasonable next directions** (each needs operator approval):
  - treat persistence as the reference model;
  - test whether environmental features predict *changes* of category relative to the prior, a much harder and more useful target;
  - increase Critical support (more states or years) before any four-class claim.

