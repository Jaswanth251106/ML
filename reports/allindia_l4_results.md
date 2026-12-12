# ALL-INDIA Level 4: improve, validate and test once

Rule: `reports/allindia_l4_selection_rule.md` (code `d7efde21dec9`). Selection: `reports/allindia_l4_selection.json`. Nested CV: outer 5 / inner 3 folds grouped by district, target years 2022–2024, tiers separate. Metrics are the mean ± sd over outer folds.

## TIER_A

### Nested CV (development, 2022–2024)

| model | macro-F1 | bal. acc | accuracy | Critical rec. | O-E rec. | change P | change R | change PR-AUC | Brier raw | Brier cal. |
|---|---|---|---|---|---|---|---|---|---|---|
| majority | 0.210 ± 0.005 | 0.250 ± 0.000 | 0.726 ± 0.027 | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.179 ± 0.044 | 0.744 ± 0.076 | 0.151 ± 0.035 |  |  |
| state_majority | 0.386 ± 0.031 | 0.411 ± 0.036 | 0.784 ± 0.035 | 0.000 ± 0.000 | 0.672 ± 0.149 | 0.223 ± 0.055 | 0.724 ± 0.090 | 0.180 ± 0.038 |  |  |
| persistence | 0.685 ± 0.045 | 0.620 ± 0.040 | 0.853 ± 0.027 | 0.419 ± 0.099 | 0.599 ± 0.017 | n/a ± n/a | 0.000 ± 0.000 | 0.071 ± 0.027 |  |  |
| soe_trend_rule | 0.685 ± 0.045 | 0.620 ± 0.040 | 0.853 ± 0.027 | 0.419 ± 0.099 | 0.599 ± 0.017 | n/a ± n/a | 0.000 ± 0.000 | 0.071 ± 0.027 |  |  |
| rf|balanced | 0.647 ± 0.021 | 0.698 ± 0.053 | 0.819 ± 0.015 | 0.470 ± 0.093 | 0.828 ± 0.067 | 0.522 ± 0.474 | 0.013 ± 0.008 | 0.224 ± 0.115 | 0.082 ± 0.008 | 0.062 ± 0.019 |
| rf|none | 0.713 ± 0.047 | 0.667 ± 0.046 | 0.872 ± 0.027 | 0.406 ± 0.097 | 0.805 ± 0.059 | 0.690 ± 0.394 | 0.091 ± 0.073 | 0.376 ± 0.119 | 0.055 ± 0.018 | 0.055 ± 0.019 |
| rf|oversample | 0.662 ± 0.026 | 0.684 ± 0.062 | 0.838 ± 0.023 | 0.391 ± 0.150 | 0.841 ± 0.055 | 0.431 ± 0.262 | 0.117 ± 0.116 | 0.277 ± 0.126 | 0.069 ± 0.012 | 0.059 ± 0.018 |
| hgb|balanced | 0.656 ± 0.023 | 0.645 ± 0.030 | 0.844 ± 0.021 | 0.308 ± 0.048 | 0.806 ± 0.054 | 0.443 ± 0.228 | 0.202 ± 0.113 | 0.304 ± 0.127 | 0.063 ± 0.019 | 0.059 ± 0.018 |
| hgb|none | 0.703 ± 0.043 | 0.656 ± 0.036 | 0.870 ± 0.026 | 0.357 ± 0.053 | 0.811 ± 0.054 | 0.576 ± 0.170 | 0.109 ± 0.022 | 0.310 ± 0.058 | 0.058 ± 0.018 | 0.057 ± 0.020 |
| hgb|oversample | 0.654 ± 0.035 | 0.644 ± 0.040 | 0.844 ± 0.025 | 0.292 ± 0.078 | 0.805 ± 0.051 | 0.462 ± 0.221 | 0.213 ± 0.078 | 0.311 ± 0.134 | 0.064 ± 0.019 | 0.058 ± 0.019 |

Ranking: rf|none, hgb|none, rf|oversample, hgb|balanced, hgb|oversample, rf|balanced. Best candidate **rf|none** (0.713) vs persistence 0.685 and SoE-trend rule 0.685 → selected **rf|none**.

### Explainability (rf|none, development rows)

![importance](figures/allindia_l4/tier_a_permutation_importance.png)

![reliability](figures/allindia_l4/tier_a_reliability.png)

State-prediction check: balanced accuracy 0.630 predicting the state from the predictors without `state_categorical` (14 states; chance 0.071).

Confusion matrix, tier (rows = true, columns = predicted; Safe, Semi-Critical, Critical, Over-Exploited):

| true \ pred | Safe | Semi-Critical | Critical | Over-Exploited |
|---|---|---|---|---|
| Safe | 4705 | 89 | 3 | 44 |
| Semi-Critical | 379 | 408 | 34 | 21 |
| Critical | 79 | 17 | 83 | 35 |
| Over-Exploited | 133 | 4 | 13 | 618 |

Per-state confusion matrices: `reports/allindia_l4_confusion.csv`.

20 worst out-of-fold errors (largest class distance, then highest confidence):

| row_id | state | T | true | predicted | prior | confidence |
|---|---|---|---|---|---|---|
| CGWB-BLOCK-2023:p37:l41 | Haryana | 2023 | Over-Exploited | Safe | Safe | 0.9794 |
| CGWB-BLOCK-2023:p37:l39 | Haryana | 2023 | Over-Exploited | Safe | Safe | 0.9777 |
| CGWB-BLOCK-2023:p24:l17 | Bihar | 2023 | Over-Exploited | Safe | Safe | 0.9737 |
| CGWB-BLOCK-2023:p66:l75 | Punjab | 2023 | Safe | Over-Exploited | Over-Exploited | 0.9724 |
| CGWB-BLOCK-2023:p25:l111 | Bihar | 2023 | Over-Exploited | Safe | Safe | 0.9721 |
| CGWB-BLOCK-2023:p21:l41 | Bihar | 2023 | Safe | Over-Exploited | Over-Exploited | 0.9675 |
| CGWB-BLOCK-2024:p64:l9 | Punjab | 2024 | Safe | Over-Exploited | Over-Exploited | 0.9327 |
| CGWB-BLOCK-2023:p66:l71 | Punjab | 2023 | Safe | Over-Exploited | Over-Exploited | 0.9319 |
| CGWB-BLOCK-2023:p21:l47 | Bihar | 2023 | Safe | Over-Exploited | Over-Exploited | 0.9156 |
| CGWB-BLOCK-2022:p30:l21 | Bihar | 2022 | Over-Exploited | Safe | MISSING | 0.9012 |
| CGWB-BLOCK-2022:p34:l89 | Bihar | 2022 | Over-Exploited | Safe | MISSING | 0.886 |
| CGWB-BLOCK-2022:p75:l21 | Madhya Pradesh | 2022 | Over-Exploited | Safe | MISSING | 0.8678 |
| CGWB-BLOCK-2022:p69:l25 | Madhya Pradesh | 2022 | Over-Exploited | Safe | MISSING | 0.8498 |
| CGWB-BLOCK-2022:p73:l87 | Madhya Pradesh | 2022 | Over-Exploited | Safe | MISSING | 0.8476 |
| CGWB-BLOCK-2022:p34:l77 | Bihar | 2022 | Over-Exploited | Safe | MISSING | 0.8466 |
| CGWB-BLOCK-2022:p73:l89 | Madhya Pradesh | 2022 | Over-Exploited | Safe | MISSING | 0.8462 |
| CGWB-BLOCK-2022:p27:l27 | Bihar | 2022 | Over-Exploited | Safe | MISSING | 0.8435 |
| CGWB-BLOCK-2022:p71:l63 | Madhya Pradesh | 2022 | Over-Exploited | Safe | MISSING | 0.8426 |
| CGWB-BLOCK-2022:p70:l81 | Madhya Pradesh | 2022 | Over-Exploited | Safe | MISSING | 0.8398 |
| CGWB-BLOCK-2022:p27:l21 | Bihar | 2022 | Over-Exploited | Safe | MISSING | 0.8388 |

### One-shot 2025 test (selected: rf|none; fit rows 2775 by year {'2022': 2231, '2023': 544})

**SEALED 2025 (the test)** — 1694 rows, classes {'Safe': 1241, 'Semi-Critical': 235, 'Critical': 61, 'Over-Exploited': 157}

| model | n | accuracy | macro-F1 | bal. acc | Critical rec. | O-E rec. | change P | change R | change PR-AUC |
|---|---|---|---|---|---|---|---|---|---|
| majority | 1694 | 0.733 | 0.211 | 0.250 | 0.000 | 0.000 | 0.222 | 0.761 | 0.188 |
| state_majority | 1694 | 0.771 | 0.375 | 0.405 | 0.000 | 0.650 | 0.255 | 0.754 | 0.212 |
| persistence | 1694 | 0.919 | 0.798 | 0.809 | 0.590 | 0.936 | n/a | 0.000 | 0.080 |
| soe_trend_rule | 1694 | 0.919 | 0.798 | 0.809 | 0.590 | 0.936 | n/a | 0.000 | 0.080 |
| selected:rf|none | 1694 | 0.845 | 0.630 | 0.639 | 0.164 | 0.904 | 0.222 | 0.284 | 0.173 |

Per-state and per-class test metrics: `reports/allindia_l4_metrics.csv` (stage = test).

**MP/OD/RJ 2025 — seen once** — 546 rows, classes {'Safe': 383, 'Over-Exploited': 90, 'Semi-Critical': 61, 'Critical': 12}

| model | n | accuracy | macro-F1 | bal. acc | Critical rec. | O-E rec. | change P | change R | change PR-AUC |
|---|---|---|---|---|---|---|---|---|---|
| majority | 546 | 0.701 | 0.206 | 0.250 | n < 30 | 0.000 | n < 50 | n < 50 | n < 50 |
| state_majority | 546 | 0.821 | 0.417 | 0.437 | n < 30 | 0.756 | n < 50 | n < 50 | n < 50 |
| persistence | 546 | 0.974 | 0.904 | 0.896 | n < 30 | 1.000 | n < 50 | n < 50 | n < 50 |
| soe_trend_rule | 546 | 0.974 | 0.904 | 0.896 | n < 30 | 1.000 | n < 50 | n < 50 | n < 50 |
| selected:rf|none | 546 | 0.962 | 0.845 | 0.802 | n < 30 | 0.989 | n < 50 | n < 50 | n < 50 |

Per-state and per-class test metrics: `reports/allindia_l4_metrics.csv` (stage = test).

## TIER_B

### Nested CV (development, 2022–2024)

| model | macro-F1 | bal. acc | accuracy | Critical rec. | O-E rec. | change P | change R | change PR-AUC | Brier raw | Brier cal. |
|---|---|---|---|---|---|---|---|---|---|---|
| majority | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 |  |  |
| state_majority | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 |  |  |
| persistence | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 |  |  |
| soe_trend_rule | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 |  |  |
| rf|balanced | 0.888 ± 0.221 | 0.879 ± 0.217 | 0.975 ± 0.047 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 | 0.027 ± 0.046 | n/a ± n/a |
| rf|none | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 | 0.000 ± 0.001 | n/a ± n/a |
| rf|oversample | 0.897 ± 0.225 | 0.896 ± 0.222 | 0.993 ± 0.010 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 | 0.008 ± 0.017 | n/a ± n/a |
| hgb|balanced | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 | 0.000 ± 0.000 | n/a ± n/a |
| hgb|none | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 | 0.000 ± 0.000 | n/a ± n/a |
| hgb|oversample | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a ± n/a | n/a ± n/a | n < 50 | n < 50 | n < 50 | 0.000 ± 0.000 | n/a ± n/a |

Ranking: rf|none, hgb|balanced, hgb|none, hgb|oversample, rf|oversample, rf|balanced. Best candidate **rf|none** (0.899) vs persistence 0.899 and SoE-trend rule 0.899 → selected **persistence**.

### Explainability (rf|none, development rows)

![importance](figures/allindia_l4/tier_b_permutation_importance.png)

![reliability](figures/allindia_l4/tier_b_reliability.png)

State-prediction check: balanced accuracy 0.486 predicting the state from the predictors without `state_categorical` (11 states; chance 0.091).

Confusion matrix, tier (rows = true, columns = predicted; Safe, Semi-Critical, Critical, Over-Exploited):

| true \ pred | Safe | Semi-Critical | Critical | Over-Exploited |
|---|---|---|---|---|
| Safe | 557 | 0 | 0 | 0 |
| Semi-Critical | 2 | 0 | 0 | 0 |
| Critical | 0 | 0 | 0 | 0 |
| Over-Exploited | 0 | 0 | 0 | 0 |

Per-state confusion matrices: `reports/allindia_l4_confusion.csv`.

20 worst out-of-fold errors (largest class distance, then highest confidence):

| row_id | state | T | true | predicted | prior | confidence |
|---|---|---|---|---|---|---|
| CGWB-BLOCK-2023:p45:l69 | Lakshadweep | 2023 | Semi-Critical | Safe | MISSING | 1.0 |
| CGWB-BLOCK-2024:p46:l19 | Lakshadweep | 2024 | Semi-Critical | Safe | MISSING | 1.0 |

### One-shot 2025 test (selected: persistence; fit rows 79 by year {'2022': 69, '2023': 10})

**SEALED 2025 (the test)** — 271 rows, classes {'Safe': 270, 'Semi-Critical': 1}

| model | n | accuracy | macro-F1 | bal. acc | Critical rec. | O-E rec. | change P | change R | change PR-AUC |
|---|---|---|---|---|---|---|---|---|---|
| majority | 271 | 0.996 | 0.499 | 0.500 | n < 30 | n/a | n < 50 | n < 50 | n < 50 |
| state_majority | 271 | 0.996 | 0.499 | 0.500 | n < 30 | n/a | n < 50 | n < 50 | n < 50 |
| persistence | 271 | 1.000 | 1.000 | 1.000 | n < 30 | n/a | n < 50 | n < 50 | n < 50 |
| soe_trend_rule | 271 | 1.000 | 1.000 | 1.000 | n < 30 | n/a | n < 50 | n < 50 | n < 50 |

Per-state and per-class test metrics: `reports/allindia_l4_metrics.csv` (stage = test).


## Conclusion

Added by the implementation session after the one-shot test; it is not regenerated by `report`. All numbers are from the
tables above and `reports/allindia_l4_metrics.csv`.

- **Tier A selection (by code):** `rf|none`, a tuned random forest without class weights. Mean outer macro-F1
  0.713 ± 0.047, against 0.685 ± 0.045 for both persistence and the SoE-trend rule. It is the only tier where a model
  passed the rule.
  - **The development gain came almost entirely from 2022**, whose rows have no available prior. Pooled out-of-fold
    macro-F1 by year:

    | Year | rf\|none | Persistence |
    |---|---|---|
    | 2022 | 0.379 | 0.210 |
    | 2023 | 0.756 | 0.751 |
    | 2024 | 0.868 | 0.871 |
- **Tier A one-shot 2025 test (SEALED, 1,694 rows):** the selected model **lost to persistence**.

  | Model | Macro-F1 | Accuracy | Critical recall (61 rows) |
  |---|---|---|---|
  | rf\|none | 0.630 | 0.845 | 0.164 |
  | Persistence | 0.798 | 0.919 | 0.590 |
  | SoE-trend rule | 0.798 | 0.919 | 0.590 |

  The model's change precision was 0.222, recall 0.284, PR-AUC 0.173 (persistence 0.080, i.e. the change prevalence).
- **Why:** the protocol refits on rows whose labels were published by C(2025) = 31 March 2024. That leaves the 2022
  rows (no prior) and 544 of the 2023 rows, so only 509 of the 2,775 fit rows carry a four-class prior. Every 2025 test
  row has one. The model learned mostly without the prior, which is the dominant signal (permutation importance 0.42
  macro-F1, against ≤ 0.035 for every other input). This is a shift between the development folds and the 2025
  deployment setting, not a leak.
- **MP/OD/RJ 2025, seen once (546 rows):** persistence 0.904, rf|none 0.845. The same picture.
- **Tier B:** every method ties in CV (0.899), so persistence is kept. On the test (270 Safe + 1 Semi-Critical),
  persistence scores 1.000, but that tells us nothing about a four-class model.
- **SoE-trend rule = persistence**, again on the test. No unit has two published SoE values before 2025.
- **Calibration:** isotonic calibration of the change risk did not improve the Brier score (0.055 raw, 0.055
  calibrated). Above a risk of 0.6 the reliability bins hold ≤ 3 rows each.
- **State signal:** the predictors identify the state with balanced accuracy 0.63 (chance 0.07). Geographic signal is
  strong, and that is one reason leave-one-state-out is weaker.

**Bottom line:** no learned model is better than repeating the last published category for 2025. For deployment the
evidence supports persistence, with a learned model only where no prior exists. That hybrid was not part of this rule,
and **it has not been tested on 2025**; the test cannot be repeated.
