# ALL-INDIA Level 3: baselines and first models

Target years 2022-2024 only. Rows of 2025 are never read (SEALED, and MP/OD/RJ 2025 excluded from development). Tiers are trained and evaluated separately; TRANSITIONS (labels only) is reported on its own. Metrics: mean ± sd over folds; CV = 5 district-grouped folds, LOSO = leave one state out. Change metrics use rows with a four-class prior. Saline rows are excluded. No 2025 number appears here.

Full metrics (per fold, per state, per year, pooled): `reports/allindia_l3_metrics.csv`.

## TIER_A

Rows 6665 (classes {'Safe': 4841, 'Over-Exploited': 768, 'Semi-Critical': 842, 'Critical': 214}); rows with own published SoE 2181; Saline dropped 144; non-development rows dropped at load 2289.

| model | macro-F1 CV | bal. acc CV | acc CV | Critical rec. | O-E rec. | change P | change R | change PR-AUC | macro-F1 LOSO |
|---|---|---|---|---|---|---|---|---|---|
| majority | 0.210 ± 0.005 | 0.250 ± 0.000 | 0.726 ± 0.027 | 0.000 | 0.000 | 0.179 | 0.744 | 0.151 | 0.240 ± 0.125 |
| state_majority | 0.386 ± 0.031 | 0.411 ± 0.036 | 0.784 ± 0.035 | 0.000 | 0.672 | 0.223 | 0.724 | 0.180 | 0.240 ± 0.125 |
| persistence | 0.685 ± 0.045 | 0.620 ± 0.040 | 0.853 ± 0.027 | 0.419 | 0.599 | n/a | 0.000 | 0.071 | 0.619 ± 0.195 |
| soe_trend_rule | 0.685 ± 0.045 | 0.620 ± 0.040 | 0.853 ± 0.027 | 0.419 | 0.599 | n/a | 0.000 | 0.071 | 0.619 ± 0.195 |
| hgb_direct | 0.651 ± 0.015 | 0.660 ± 0.037 | 0.834 ± 0.017 | 0.337 | 0.814 | 0.425 | 0.147 | 0.295 | 0.538 ± 0.144 |
| rf_direct | 0.661 ± 0.010 | 0.700 ± 0.038 | 0.828 ± 0.015 | 0.440 | 0.854 | 0.498 | 0.029 | 0.269 | 0.610 ± 0.150 |
| hgb_soe_regressor | 0.638 ± 0.043 | 0.580 ± 0.033 | 0.838 ± 0.027 | 0.242 | 0.598 | 0.372 | 0.108 | 0.102 | 0.568 ± 0.187 |
| change_model | 0.615 ± 0.031 | 0.618 ± 0.051 | 0.823 ± 0.022 | 0.243 | 0.800 | 0.379 | 0.390 | 0.357 | 0.504 ± 0.159 |

![TIER_A](figures/allindia_l3/tier_a_macro_f1_cv.png)

Against the baselines (CV):
- hgb_direct vs persistence: macro-F1 -0.034 (wins 0 of 5 folds)
- hgb_direct vs soe_trend_rule: macro-F1 -0.034 (wins 0 of 5 folds)
- rf_direct vs persistence: macro-F1 -0.024 (wins 1 of 5 folds)
- rf_direct vs soe_trend_rule: macro-F1 -0.024 (wins 1 of 5 folds)
- hgb_soe_regressor vs persistence: macro-F1 -0.046 (wins 0 of 5 folds)
- hgb_soe_regressor vs soe_trend_rule: macro-F1 -0.046 (wins 0 of 5 folds)
- change_model vs persistence: macro-F1 -0.070 (wins 0 of 5 folds)
- change_model vs soe_trend_rule: macro-F1 -0.070 (wins 0 of 5 folds)

Against the baselines (LOSO):
- hgb_direct vs persistence: macro-F1 -0.081 (wins 1 of 14 folds)
- hgb_direct vs soe_trend_rule: macro-F1 -0.081 (wins 1 of 14 folds)
- rf_direct vs persistence: macro-F1 -0.009 (wins 5 of 14 folds)
- rf_direct vs soe_trend_rule: macro-F1 -0.009 (wins 5 of 14 folds)
- hgb_soe_regressor vs persistence: macro-F1 -0.051 (wins 2 of 14 folds)
- hgb_soe_regressor vs soe_trend_rule: macro-F1 -0.051 (wins 2 of 14 folds)
- change_model vs persistence: macro-F1 -0.115 (wins 1 of 14 folds)
- change_model vs soe_trend_rule: macro-F1 -0.115 (wins 1 of 14 folds)

## TIER_B

Rows 559 (classes {'Safe': 557, 'Semi-Critical': 2}); rows with own published SoE 25; Saline dropped 0; non-development rows dropped at load 271.

| model | macro-F1 CV | bal. acc CV | acc CV | Critical rec. | O-E rec. | change P | change R | change PR-AUC | macro-F1 LOSO |
|---|---|---|---|---|---|---|---|---|---|
| majority | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |
| state_majority | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |
| persistence | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |
| soe_trend_rule | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |
| hgb_direct | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |
| rf_direct | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |
| hgb_soe_regressor | NOT_FITTED | | | | | | | | |
| change_model | 0.899 ± 0.226 | 0.900 ± 0.224 | 0.996 ± 0.008 | n/a | n/a | n/a | n/a | n/a | 0.948 ± 0.172 |

![TIER_B](figures/allindia_l3/tier_b_macro_f1_cv.png)

Against the baselines (CV):
- hgb_direct vs persistence: macro-F1 +0.000 (wins 0 of 5 folds)
- hgb_direct vs soe_trend_rule: macro-F1 +0.000 (wins 0 of 5 folds)
- rf_direct vs persistence: macro-F1 +0.000 (wins 0 of 5 folds)
- rf_direct vs soe_trend_rule: macro-F1 +0.000 (wins 0 of 5 folds)
- change_model vs persistence: macro-F1 +0.000 (wins 0 of 5 folds)
- change_model vs soe_trend_rule: macro-F1 +0.000 (wins 0 of 5 folds)

Against the baselines (LOSO):
- hgb_direct vs persistence: macro-F1 +0.000 (wins 0 of 11 folds)
- hgb_direct vs soe_trend_rule: macro-F1 +0.000 (wins 0 of 11 folds)
- rf_direct vs persistence: macro-F1 +0.000 (wins 0 of 11 folds)
- rf_direct vs soe_trend_rule: macro-F1 +0.000 (wins 0 of 11 folds)
- change_model vs persistence: macro-F1 +0.000 (wins 0 of 11 folds)
- change_model vs soe_trend_rule: macro-F1 +0.000 (wins 0 of 11 folds)

## TRANSITIONS

Rows 17392 (classes {'Critical': 591, 'Safe': 12520, 'Semi-Critical': 2076, 'Over-Exploited': 2205}); rows with own published SoE 0; Saline dropped 332; non-development rows dropped at load 7170.

| model | macro-F1 CV | bal. acc CV | acc CV | Critical rec. | O-E rec. | change P | change R | change PR-AUC | macro-F1 LOSO |
|---|---|---|---|---|---|---|---|---|---|
| majority | 0.209 ± 0.005 | 0.250 ± 0.000 | 0.720 ± 0.030 | 0.000 | 0.000 | 0.188 | 0.785 | 0.163 | 0.460 ± 0.361 |
| state_majority | 0.378 ± 0.014 | 0.386 ± 0.013 | 0.774 ± 0.024 | 0.018 | 0.546 | 0.226 | 0.771 | 0.190 | 0.460 ± 0.361 |
| persistence | 0.827 ± 0.019 | 0.837 ± 0.017 | 0.930 ± 0.010 | 0.634 | 0.953 | n/a | 0.000 | 0.070 | 0.862 ± 0.173 |
| soe_trend_rule | 0.827 ± 0.019 | 0.837 ± 0.017 | 0.930 ± 0.010 | 0.634 | 0.953 | n/a | 0.000 | 0.070 | 0.862 ± 0.173 |
| change_model | 0.550 ± 0.025 | 0.542 ± 0.013 | 0.800 ± 0.045 | 0.236 | 0.696 | 0.253 | 0.764 | 0.486 | 0.568 ± 0.292 |

![TRANSITIONS](figures/allindia_l3/transitions_macro_f1_cv.png)

Against the baselines (CV):
- change_model vs persistence: macro-F1 -0.276 (wins 0 of 5 folds)
- change_model vs soe_trend_rule: macro-F1 -0.276 (wins 0 of 5 folds)

Against the baselines (LOSO):
- change_model vs persistence: macro-F1 -0.294 (wins 0 of 36 folds)
- change_model vs soe_trend_rule: macro-F1 -0.294 (wins 0 of 36 folds)


## Conclusion

Added by the implementation session after the run; numbers are from the tables above and `allindia_l3_metrics.csv`.

- **No model beats persistence overall.** Tier A, district-grouped CV:
  - persistence: macro-F1 0.685 ± 0.045;
  - best model `rf_direct`: 0.661 ± 0.010 (−0.024; wins 1 of 5 folds);
  - `hgb_direct` −0.034, `hgb_soe_regressor` −0.046, `change_model` −0.070.

  Leave-one-state-out gives the same order (`rf_direct` −0.009, wins 5 of 14 states).
- **The models win only where no prior exists.** Tier A, pooled out-of-fold, by target year:

  | Target year | Persistence | rf_direct |
  |---|---|---|
  | 2022 | 0.210 | 0.451 |
  | 2023 | 0.751 | 0.719 |
  | 2024 | 0.871 | 0.873 |

  2022 has no available prior, so persistence falls back to the training majority. From 2023 on, the prior category
  carries almost all the signal.

  By state, `rf_direct` beats persistence in Rajasthan (0.630 vs 0.506), Punjab (0.464 vs 0.355), Chandigarh and
  Bihar. It loses in Uttarakhand, Uttar Pradesh, Madhya Pradesh, Karnataka and West Bengal.
- **The models score better on balanced accuracy and Over-Exploited recall** (rf_direct 0.700 and 0.854, against
  0.620 and 0.599 for persistence), but worse on macro-F1. They over-predict the minority classes.
- **The SoE-trend rule is identical to persistence in every development row.** Published SoE exists only from 2023 on:
  - Tier A, 2022–2024: no prior SoE at all.
  - TRANSITIONS: 1,529 pairs (2023→2024) have a prior SoE, the SoE cut agrees with the published category in all
    of them, and no unit has two SoE values to extrapolate from.

  The rule can only differ from persistence on 2025 targets, which are sealed here.
- **Change detection is weak.** Tier A `change_model`: change precision 0.379, recall 0.390, PR-AUC 0.357 (prevalence
  ≈ 0.07). That is better than chance, but trading the prior away costs more macro-F1 than the caught changes add.
- **TRANSITIONS (labels only):** persistence reaches macro-F1 0.827 ± 0.019; the change model reaches 0.550 ± 0.025
  (change recall 0.764 at precision 0.253, PR-AUC 0.486). With balanced class weights and threshold 0.5 it predicts far
  too many changes.
- **Tier B cannot be evaluated as a four-class problem.** Its 559 development rows are 557 Safe and 2 Semi-Critical.
  Every method scores the same, and the SoE regressor had too few rows (25) to fit.
- **Near-boundary macro-F1 is undefined for the tiers**: no development row has a prior SoE. On TRANSITIONS
  (777 near-boundary pairs): persistence 0.932, change model 0.689.

No claim of nationwide accuracy follows from these numbers: they are development-year CV only, and 2025 is sealed.
