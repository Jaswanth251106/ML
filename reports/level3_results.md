# Level 3 — baselines and first models (H12 BLOCK pilot)

- **Evaluation:** 5-fold cross-validation grouped by `district_lgd_code` (no district in both train and test, checked per fold), target years **2022–2024 only**, each dataset separately (never pooled). Seed 20261204. scikit-learn 1.10.0 in the isolated `.venv_ml`.
- **Sealed test:** target year 2025 rows are discarded at load time and never reach training or evaluation (`load_dataset`, `assert_unsealed`; tested).
- **This is spatial (district-held-out) evaluation, not chronological.** Training folds mix target years and use labels that were posted after the other years' cutoffs; it is retrospective research, not an operational H12 forecast test. Chronological generalization is not evaluated in Level 3 (2025 is sealed; 2023 and 2024 have no fit rows).
- **Cells:** mean ± sample std across the 5 folds. A bracketed number is the number of folds in which the metric is defined (the class or state occurs in the test fold, or the model predicted it for precision). Macro metrics average only the classes present in each test fold.
- **Persistence:** no 2022–2024 row has a publication-gated prior, so the persistence baseline predicts the training-fold majority for every row (counts below). It is identical to the majority baseline here.

## GWL_ONLY

- `data\processed\h12\step4_h12_20261210\GWL_ONLY\h12_feature_table_gwl_only_sensitivity.csv.gz` (SHA-256 `73de7f08a60ce661…`): **803** development rows (2022–2024); 362 sealed 2025 rows discarded before any field other than target_year was accessed.
- Classes (2022–2024): Safe 602, Semi-Critical 59, Critical 14, Over-Exploited 128; districts 97; predictors 12 (`design_predictors`).
- Persistence rows without a prior (given the majority class): 803 of 803. State-majority fallback rows (state absent from the training fold): 0.

### Folds

| Fold | Train rows / districts | Test rows / districts | Test S / SC / C / OE | Train classes < 30 |
|---:|---|---|---|---|
| 0 | 642 / 78 | 161 / 19 | 102 / 5 / 4 / 50 | classes below 30: {'Critical': 10} |
| 1 | 642 / 78 | 161 / 19 | 138 / 11 / 3 / 9 | classes below 30: {'Critical': 11} |
| 2 | 643 / 78 | 160 / 19 | 128 / 16 / 1 / 15 | classes below 30: {'Critical': 13} |
| 3 | 642 / 77 | 161 / 20 | 130 / 16 / 4 / 11 | classes below 30: {'Critical': 10} |
| 4 | 643 / 77 | 160 / 20 | 104 / 11 / 2 / 43 | classes below 30: {'Critical': 12} |

### Overall comparison (mean ± std across folds)

| Model | Macro-F1 | Balanced acc. | Critical recall | Over-Exploited recall | Safe recall | Semi-Critical recall |
|---|---|---|---|---|---|---|
| majority | 0.213 ± 0.017 | 0.250 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 |
| state_majority | 0.410 ± 0.077 | 0.436 ± 0.085 | 0.000 ± 0.000 | 0.748 ± 0.344 | 0.997 ± 0.007 | 0.000 ± 0.000 |
| persistence | 0.213 ± 0.017 | 0.250 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 1.000 ± 0.000 | 0.000 ± 0.000 |
| logistic_regression | 0.308 ± 0.041 | 0.396 ± 0.112 | 0.317 ± 0.410 | 0.346 ± 0.173 | 0.547 ± 0.113 | 0.374 ± 0.262 |
| random_forest | 0.372 ± 0.037 | 0.399 ± 0.061 | 0.000 ± 0.000 | 0.525 ± 0.204 | 0.770 ± 0.086 | 0.301 ± 0.187 |
| hist_gradient_boosting | 0.348 ± 0.025 | 0.357 ± 0.028 | 0.000 ± 0.000 | 0.428 ± 0.155 | 0.895 ± 0.062 | 0.105 ± 0.067 |

### Per-class precision (mean ± std across folds; support = test rows per fold)

| Model | P Safe | P Semi-Critical | P Critical | P Over-Exploited |
|---|---|---|---|---|
| majority | 0.750 ± 0.101 | — | — | — |
| state_majority | 0.886 ± 0.040 | — | — | 0.720 ± 0.195 |
| persistence | 0.750 ± 0.101 | — | — | — |
| logistic_regression | 0.906 ± 0.059 | 0.132 ± 0.078 | 0.021 ± 0.019 | 0.369 ± 0.322 |
| random_forest | 0.900 ± 0.039 | 0.150 ± 0.088 | 0.000 ± 0.000 | 0.464 ± 0.264 |
| hist_gradient_boosting | 0.839 ± 0.059 | 0.159 ± 0.119 | 0.000 ± 0.000 (4) | 0.476 ± 0.282 |
| support | 120.4 ± 16.3 | 11.8 ± 4.5 | 2.8 ± 1.3 | 25.6 ± 19.4 |

### Per state (mean ± std across folds in which the state is in the test fold)

| Model | Madhya Pradesh macro-F1 | Madhya Pradesh bal. acc. | Odisha macro-F1 | Odisha bal. acc. | Rajasthan macro-F1 | Rajasthan bal. acc. |
|---|---|---|---|---|---|---|
| majority | 0.221 ± 0.028 | 0.267 ± 0.037 | 0.493 ± 0.003 | 0.500 ± 0.000 | 0.011 ± 0.024 | 0.050 ± 0.112 |
| state_majority | 0.221 ± 0.028 | 0.267 ± 0.037 | 0.493 ± 0.003 | 0.500 ± 0.000 | 0.317 ± 0.108 | 0.383 ± 0.112 |
| persistence | 0.221 ± 0.028 | 0.267 ± 0.037 | 0.493 ± 0.003 | 0.500 ± 0.000 | 0.011 ± 0.024 | 0.050 ± 0.112 |
| logistic_regression | 0.195 ± 0.048 | 0.274 ± 0.116 | 0.420 ± 0.037 | 0.373 ± 0.057 | 0.334 ± 0.209 | 0.279 ± 0.146 |
| random_forest | 0.309 ± 0.096 | 0.321 ± 0.122 | 0.451 ± 0.040 | 0.424 ± 0.060 | 0.255 ± 0.105 | 0.223 ± 0.086 |
| hist_gradient_boosting | 0.304 ± 0.056 | 0.302 ± 0.068 | 0.476 ± 0.018 | 0.467 ± 0.030 | 0.240 ± 0.091 | 0.198 ± 0.058 |

### Confusion matrices (summed over the 5 test folds; rows = official, columns = predicted; S / SC / C / OE)

- **majority:** Safe: 602 / 0 / 0 / 0; Semi-Critical: 59 / 0 / 0 / 0; Critical: 14 / 0 / 0 / 0; Over-Exploited: 128 / 0 / 0 / 0 — [figure](figures/level3/gwl_only_majority_confusion.png)
- **state_majority:** Safe: 600 / 0 / 0 / 2; Semi-Critical: 51 / 0 / 0 / 8; Critical: 4 / 0 / 0 / 10; Over-Exploited: 24 / 0 / 0 / 104 — [figure](figures/level3/gwl_only_state_majority_confusion.png)
- **persistence:** Safe: 602 / 0 / 0 / 0; Semi-Critical: 59 / 0 / 0 / 0; Critical: 14 / 0 / 0 / 0; Over-Exploited: 128 / 0 / 0 / 0 — [figure](figures/level3/gwl_only_persistence_confusion.png)
- **logistic_regression:** Safe: 327 / 123 / 85 / 67; Semi-Critical: 14 / 24 / 15 / 6; Critical: 2 / 4 / 3 / 5; Over-Exploited: 17 / 17 / 41 / 53 — [figure](figures/level3/gwl_only_logistic_regression_confusion.png)
- **random_forest:** Safe: 463 / 80 / 11 / 48; Semi-Critical: 26 / 20 / 4 / 9; Critical: 3 / 4 / 0 / 7; Over-Exploited: 22 / 17 / 19 / 70 — [figure](figures/level3/gwl_only_random_forest_confusion.png)
- **hist_gradient_boosting:** Safe: 537 / 23 / 0 / 42; Semi-Critical: 45 / 7 / 0 / 7; Critical: 5 / 3 / 0 / 6; Over-Exploited: 53 / 11 / 5 / 59 — [figure](figures/level3/gwl_only_hist_gradient_boosting_confusion.png)

## PRIMARY

- `data\processed\h12\step4_h12_20261210\PRIMARY\h12_feature_table_gwl_rf_primary.csv.gz` (SHA-256 `b5de29869dc664a7…`): **181** development rows (2022–2024); 52 sealed 2025 rows discarded before any field other than target_year was accessed.
- Classes (2022–2024): Safe 64, Semi-Critical 12, Critical 10, Over-Exploited 95; districts 61; predictors 16 (`design_predictors`).
- Persistence rows without a prior (given the majority class): 181 of 181. State-majority fallback rows (state absent from the training fold): 0.

### Folds

| Fold | Train rows / districts | Test rows / districts | Test S / SC / C / OE | Train classes < 30 |
|---:|---|---|---|---|
| 0 | 144 / 48 | 37 / 13 | 16 / 2 / 0 / 19 | classes below 30: {'Semi-Critical': 10, 'Critical': 10} |
| 1 | 145 / 49 | 36 / 12 | 10 / 2 / 2 / 22 | classes below 30: {'Semi-Critical': 10, 'Critical': 8} |
| 2 | 145 / 49 | 36 / 12 | 12 / 1 / 3 / 20 | classes below 30: {'Semi-Critical': 11, 'Critical': 7} |
| 3 | 145 / 49 | 36 / 12 | 9 / 3 / 2 / 22 | classes below 30: {'Semi-Critical': 9, 'Critical': 8} |
| 4 | 145 / 49 | 36 / 12 | 17 / 4 / 3 / 12 | classes below 30: {'Semi-Critical': 8, 'Critical': 7} |

### Overall comparison (mean ± std across folds)

| Model | Macro-F1 | Balanced acc. | Critical recall | Over-Exploited recall | Safe recall | Semi-Critical recall |
|---|---|---|---|---|---|---|
| majority | 0.182 ± 0.037 | 0.267 ± 0.037 | 0.000 ± 0.000 (4) | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| state_majority | 0.494 ± 0.066 | 0.525 ± 0.056 | 0.000 ± 0.000 (4) | 1.000 ± 0.000 | 0.975 ± 0.056 | 0.000 ± 0.000 |
| persistence | 0.182 ± 0.037 | 0.267 ± 0.037 | 0.000 ± 0.000 (4) | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| logistic_regression | 0.373 ± 0.075 | 0.371 ± 0.076 | 0.208 ± 0.250 (4) | 0.514 ± 0.275 | 0.578 ± 0.018 | 0.150 ± 0.224 |
| random_forest | 0.340 ± 0.043 | 0.343 ± 0.066 | 0.000 ± 0.000 (4) | 0.526 ± 0.218 | 0.655 ± 0.143 | 0.100 ± 0.224 |
| hist_gradient_boosting | 0.324 ± 0.027 | 0.329 ± 0.053 | 0.000 ± 0.000 (4) | 0.647 ± 0.168 | 0.618 ± 0.197 | 0.000 ± 0.000 |

### Per-class precision (mean ± std across folds; support = test rows per fold)

| Model | P Safe | P Semi-Critical | P Critical | P Over-Exploited |
|---|---|---|---|---|
| majority | — | — | — | 0.525 ± 0.115 |
| state_majority | 0.940 ± 0.037 | — | — | 0.818 ± 0.085 |
| persistence | — | — | — | 0.525 ± 0.115 |
| logistic_regression | 0.802 ± 0.080 | 0.085 ± 0.144 | 0.087 ± 0.145 | 0.663 ± 0.211 |
| random_forest | 0.685 ± 0.106 | 0.033 ± 0.075 | 0.000 ± 0.000 | 0.630 ± 0.206 |
| hist_gradient_boosting | 0.594 ± 0.081 | 0.000 ± 0.000 | 0.000 ± 0.000 (4) | 0.661 ± 0.151 |
| support | 12.8 ± 3.6 | 2.4 ± 1.1 | 2.0 ± 1.2 | 19.0 ± 4.1 |

### Per state (mean ± std across folds in which the state is in the test fold)

| Model | Madhya Pradesh macro-F1 | Madhya Pradesh bal. acc. | Odisha macro-F1 | Odisha bal. acc. | Rajasthan macro-F1 | Rajasthan bal. acc. |
|---|---|---|---|---|---|---|
| majority | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.330 ± 0.077 | 0.367 ± 0.075 |
| state_majority | 0.581 ± 0.234 | 0.600 ± 0.224 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.330 ± 0.077 | 0.367 ± 0.075 |
| persistence | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.330 ± 0.077 | 0.367 ± 0.075 |
| logistic_regression | 0.288 ± 0.202 | 0.295 ± 0.296 | 0.918 ± 0.144 | 0.871 ± 0.217 | 0.315 ± 0.129 | 0.307 ± 0.121 |
| random_forest | 0.470 ± 0.274 | 0.389 ± 0.281 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.232 ± 0.111 | 0.199 ± 0.107 |
| hist_gradient_boosting | 0.397 ± 0.228 | 0.315 ± 0.204 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.266 ± 0.100 | 0.242 ± 0.100 |

### Confusion matrices (summed over the 5 test folds; rows = official, columns = predicted; S / SC / C / OE)

- **majority:** Safe: 0 / 0 / 0 / 64; Semi-Critical: 0 / 0 / 0 / 12; Critical: 0 / 0 / 0 / 10; Over-Exploited: 0 / 0 / 0 / 95 — [figure](figures/level3/primary_majority_confusion.png)
- **state_majority:** Safe: 62 / 0 / 0 / 2; Semi-Critical: 4 / 0 / 0 / 8; Critical: 0 / 0 / 0 / 10; Over-Exploited: 0 / 0 / 0 / 95 — [figure](figures/level3/primary_state_majority_confusion.png)
- **persistence:** Safe: 0 / 0 / 0 / 64; Semi-Critical: 0 / 0 / 0 / 12; Critical: 0 / 0 / 0 / 10; Over-Exploited: 0 / 0 / 0 / 95 — [figure](figures/level3/primary_persistence_confusion.png)
- **logistic_regression:** Safe: 37 / 12 / 6 / 9; Semi-Critical: 3 / 2 / 3 / 4; Critical: 0 / 4 / 2 / 4; Over-Exploited: 6 / 16 / 24 / 49 — [figure](figures/level3/primary_logistic_regression_confusion.png)
- **random_forest:** Safe: 42 / 2 / 4 / 16; Semi-Critical: 3 / 1 / 4 / 4; Critical: 1 / 4 / 0 / 5; Over-Exploited: 14 / 14 / 16 / 51 — [figure](figures/level3/primary_random_forest_confusion.png)
- **hist_gradient_boosting:** Safe: 38 / 5 / 2 / 19; Semi-Critical: 4 / 0 / 2 / 6; Critical: 3 / 2 / 0 / 5; Over-Exploited: 18 / 9 / 7 / 61 — [figure](figures/level3/primary_hist_gradient_boosting_confusion.png)

## MANUAL_GE2

- `data\processed\h12\step4_h12_20261210\MANUAL_GE2\h12_feature_table_manual_ge2_variant.csv.gz` (SHA-256 `2209fc56d2640abd…`): **303** development rows (2022–2024); 64 sealed 2025 rows discarded before any field other than target_year was accessed.
- Classes (2022–2024): Safe 76, Semi-Critical 20, Critical 19, Over-Exploited 188; districts 61; predictors 16 (`design_predictors`).
- Persistence rows without a prior (given the majority class): 303 of 303. State-majority fallback rows (state absent from the training fold): 0.

### Folds

| Fold | Train rows / districts | Test rows / districts | Test S / SC / C / OE | Train classes < 30 |
|---:|---|---|---|---|
| 0 | 242 / 50 | 61 / 11 | 19 / 3 / 0 / 39 | classes below 30: {'Semi-Critical': 17, 'Critical': 19} |
| 1 | 242 / 48 | 61 / 13 | 16 / 5 / 3 / 37 | classes below 30: {'Semi-Critical': 15, 'Critical': 16} |
| 2 | 242 / 49 | 61 / 12 | 9 / 7 / 6 / 39 | classes below 30: {'Semi-Critical': 13, 'Critical': 13} |
| 3 | 243 / 49 | 60 / 12 | 21 / 3 / 8 / 28 | classes below 30: {'Semi-Critical': 17, 'Critical': 11} |
| 4 | 243 / 48 | 60 / 13 | 11 / 2 / 2 / 45 | classes below 30: {'Semi-Critical': 18, 'Critical': 17} |

### Overall comparison (mean ± std across folds)

| Model | Macro-F1 | Balanced acc. | Critical recall | Over-Exploited recall | Safe recall | Semi-Critical recall |
|---|---|---|---|---|---|---|
| majority | 0.203 ± 0.037 | 0.267 ± 0.037 | 0.000 ± 0.000 (4) | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| state_majority | 0.466 ± 0.025 | 0.491 ± 0.015 | 0.000 ± 0.000 (4) | 1.000 ± 0.000 | 0.866 ± 0.228 | 0.000 ± 0.000 |
| persistence | 0.203 ± 0.037 | 0.267 ± 0.037 | 0.000 ± 0.000 (4) | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| logistic_regression | 0.346 ± 0.083 | 0.344 ± 0.121 | 0.208 ± 0.250 (4) | 0.459 ± 0.122 | 0.674 ± 0.218 | 0.029 ± 0.064 |
| random_forest | 0.420 ± 0.090 | 0.423 ± 0.095 | 0.083 ± 0.167 (4) | 0.734 ± 0.174 | 0.766 ± 0.298 | 0.067 ± 0.149 |
| hist_gradient_boosting | 0.421 ± 0.080 | 0.436 ± 0.061 | 0.083 ± 0.167 (4) | 0.843 ± 0.088 | 0.751 ± 0.268 | 0.000 ± 0.000 |

### Per-class precision (mean ± std across folds; support = test rows per fold)

| Model | P Safe | P Semi-Critical | P Critical | P Over-Exploited |
|---|---|---|---|---|
| majority | — | — | — | 0.620 ± 0.102 |
| state_majority | 0.932 ± 0.042 | — | — | 0.795 ± 0.101 |
| persistence | — | — | — | 0.620 ± 0.102 |
| logistic_regression | 0.697 ± 0.215 | 0.029 ± 0.064 | 0.048 ± 0.069 | 0.770 ± 0.190 |
| random_forest | 0.711 ± 0.147 | 0.067 ± 0.149 | 0.200 ± 0.447 | 0.763 ± 0.156 |
| hist_gradient_boosting | 0.724 ± 0.132 | 0.000 ± 0.000 | 0.200 ± 0.447 | 0.761 ± 0.117 |
| support | 15.2 ± 5.1 | 4.0 ± 2.0 | 3.8 ± 3.2 | 37.6 ± 6.1 |

### Per state (mean ± std across folds in which the state is in the test fold)

| Model | Madhya Pradesh macro-F1 | Madhya Pradesh bal. acc. | Odisha macro-F1 | Odisha bal. acc. | Rajasthan macro-F1 | Rajasthan bal. acc. |
|---|---|---|---|---|---|---|
| majority | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.281 ± 0.047 | 0.317 ± 0.037 |
| state_majority | 0.573 ± 0.239 | 0.600 ± 0.224 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.281 ± 0.047 | 0.317 ± 0.037 |
| persistence | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.281 ± 0.047 | 0.317 ± 0.037 |
| logistic_regression | 0.492 ± 0.146 | 0.464 ± 0.091 | 0.856 ± 0.179 | 0.780 ± 0.253 | 0.222 ± 0.099 | 0.213 ± 0.138 |
| random_forest | 0.493 ± 0.116 | 0.473 ± 0.061 | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.291 ± 0.101 | 0.271 ± 0.093 |
| hist_gradient_boosting | 0.496 ± 0.113 | 0.476 ± 0.051 | 0.978 ± 0.050 | 0.960 ± 0.089 | 0.291 ± 0.102 | 0.288 ± 0.081 |

### Confusion matrices (summed over the 5 test folds; rows = official, columns = predicted; S / SC / C / OE)

- **majority:** Safe: 0 / 0 / 0 / 76; Semi-Critical: 0 / 0 / 0 / 20; Critical: 0 / 0 / 0 / 19; Over-Exploited: 0 / 0 / 0 / 188 — [figure](figures/level3/manual_ge2_majority_confusion.png)
- **state_majority:** Safe: 63 / 0 / 0 / 13; Semi-Critical: 4 / 0 / 0 / 16; Critical: 0 / 0 / 0 / 19; Over-Exploited: 0 / 0 / 0 / 188 — [figure](figures/level3/manual_ge2_state_majority_confusion.png)
- **persistence:** Safe: 0 / 0 / 0 / 76; Semi-Critical: 0 / 0 / 0 / 20; Critical: 0 / 0 / 0 / 19; Over-Exploited: 0 / 0 / 0 / 188 — [figure](figures/level3/manual_ge2_persistence_confusion.png)
- **logistic_regression:** Safe: 47 / 13 / 2 / 14; Semi-Critical: 4 / 1 / 9 / 6; Critical: 1 / 9 / 4 / 5; Over-Exploited: 21 / 35 / 45 / 87 — [figure](figures/level3/manual_ge2_logistic_regression_confusion.png)
- **random_forest:** Safe: 53 / 1 / 3 / 19; Semi-Critical: 5 / 1 / 3 / 11; Critical: 2 / 4 / 1 / 12; Over-Exploited: 16 / 15 / 20 / 137 — [figure](figures/level3/manual_ge2_random_forest_confusion.png)
- **hist_gradient_boosting:** Safe: 52 / 1 / 0 / 23; Semi-Critical: 6 / 0 / 1 / 13; Critical: 1 / 2 / 1 / 15; Over-Exploited: 14 / 7 / 10 / 157 — [figure](figures/level3/manual_ge2_hist_gradient_boosting_confusion.png)

## Conclusion (written by the Level 3 implementation session from the numbers above)

Differences are fold-paired: model minus baseline on the same 5 district-grouped folds. "Wins" is the number of folds in which the model is strictly higher. Values are not rounded up. Scope: three pilot states, target years 2022–2024, spatial (district-held-out) evaluation only.

### 1. The persistence baseline is not informative here
- No 2022–2024 row has a publication-gated prior. All 803 + 181 + 303 rows fall back to the training-fold majority, so persistence equals the majority baseline in every dataset.
- A real persistence comparison is possible only on 2025, which is sealed.

### 2. Every model beats majority and persistence
This holds in every dataset, in macro-F1, in 5 of 5 folds.

| Dataset | Model | Macro-F1 gain over majority |
|---|---|---:|
| GWL_ONLY | Logistic regression | +0.0948 |
| GWL_ONLY | Random forest | +0.1582 |
| GWL_ONLY | Gradient boosting | +0.1348 |
| PRIMARY | Logistic regression | +0.1908 |
| PRIMARY | Random forest | +0.1580 |
| PRIMARY | Gradient boosting | +0.1423 |
| MANUAL_GE2 | Logistic regression | +0.1425 |
| MANUAL_GE2 | Random forest | +0.2162 |
| MANUAL_GE2 | Gradient boosting | +0.2173 |

This is a low bar: the majority baseline scores 0.18–0.21 macro-F1.

### 3. No model beats the state-majority baseline
This holds on average in every dataset, in macro-F1 and in balanced accuracy.

| Dataset | Best model | Macro-F1 vs state-majority | Folds won | Balanced accuracy vs state-majority |
|---|---|---:|---:|---:|
| GWL_ONLY | Random forest | −0.0385 | 1/5 | −0.0370 (2/5) |
| PRIMARY | Logistic regression | −0.1215 | 0/5 | −0.1544 (0/5) |
| MANUAL_GE2 | Gradient boosting | −0.0456 | 1/5 | −0.0546 (1/5) |

- **PRIMARY:** all three models lose in every fold, by −0.1215 to −0.1700 macro-F1.
- **Why state matters so much:** the state alone (Odisha → Safe, Rajasthan → Over-Exploited, MP → Safe) explains more of the official class than the groundwater and rainfall features do, as these models use them. The models do not receive the state as a predictor.

### 4. Where the models fail
- **Critical.**
  - Majority and state-majority never predict Critical (recall 0).
  - Only logistic regression finds any Critical rows: 3 of 14 (GWL_ONLY), 2 of 10 (PRIMARY) and 4 of 19 (MANUAL_GE2). It issues 144, 35 and 60 Critical predictions to do so (precision about 0.02–0.09).
  - Random forest and gradient boosting find 0 Critical rows in GWL_ONLY and PRIMARY, and 1 of 19 each in MANUAL_GE2.
  - Every training fold has fewer than 30 Critical rows (`gates.class_representation`: BLOCKED), and each test fold has 0–8. **The Critical recall above is not a reliable estimate.**
- **Semi-Critical** (corrected 2026-12-11 after the Level 3 verification, E13-1). It is recovered only on GWL_ONLY: logistic regression 24/59 (at the cost of 123 Safe rows predicted Semi-Critical), random forest 20/59, gradient boosting 7/59. On PRIMARY it is 2/12, 1/12 and 0/12; on MANUAL_GE2 1/20, 1/20 and 0/20.
- **Over-Exploited.** State-majority reaches recall 1.000 on PRIMARY and MANUAL_GE2 and 0.748 on GWL_ONLY. The models reach 0.346–0.843, so they miss Over-Exploited blocks that the state rule catches.
- **By state** (macro-F1 against state-majority, within the state's rows):
  - **Madhya Pradesh:** the only consistent gain is on GWL_ONLY. Gradient boosting gains +0.0830 (5/5 folds) and random forest +0.0878 (3/5). On PRIMARY and MANUAL_GE2 every model loses, by −0.077 to −0.293.
  - **Rajasthan:** the models and state-majority score about 0.20–0.33 macro-F1 (corrected, E13-2: majority and persistence score 0.011 there on GWL_ONLY). The largest gains are +0.0172 (logistic regression, GWL_ONLY, 2/5) and +0.0103 (gradient boosting, MANUAL_GE2, 1/5); both are within fold noise. Within Rajasthan, the features do not separate Semi-Critical, Critical and Over-Exploited.
  - **Odisha:** almost every Odisha test row is Safe. State-majority is therefore perfect or near-perfect there, and the models can only lose or tie.

### 5. What this does and does not show
- **What it shows:** with dictionary-v1 features, these three untuned models do not yet add usable information beyond the state.
  - They carry some signal: they beat majority, and Over-Exploited blocks have deeper groundwater medians (Level 2 EDA).
  - But the signal is weaker than the state label. It does not identify Critical blocks.
- **What it does not show:**
  - chronological (operational H12) performance: 2025 is sealed, and 2023 and 2024 have no fitting rows;
  - performance outside Madhya Pradesh, Odisha and Rajasthan.
  - **No nationwide or operational accuracy claim can be made.**
- **Reasonable next questions** (not done here; each needs operator approval):
  - Do the features add anything *within* a state, for example a model with state indicators compared against state-majority?
  - Is a coarser target (e.g. Safe vs not-Safe), or Critical merged with Over-Exploited, better supported?
  - Only after that, a single pre-registered evaluation on the sealed 2025 rows.

