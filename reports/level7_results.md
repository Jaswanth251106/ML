# Level 7 results: v2 models with prior_published_category (Level 7D)

- Rule: `reports/level7_selection_rule.md` (sha256 `9b344a441a2a6660dfacafcb62e6890272d16b088676233307e211a14d154953`), committed before training.
- Code sha256 (pinned): `81ccf0eda7d3d82a95691969979ec0b8861d3a7630e039089c45de7bb54bb5b3`; Level 7C table sha256 `ec566ff2df01bd738b66a43850595d4544d2df2d2c2d831350b0c256822c508b`.
- **Selected by the rule: `random_forest|two_stage|none`** (best-ranked candidate: `random_forest|two_stage|none`). Persistence mean outer macro-F1: 0.845.
- Main rows: Madhya Pradesh, Odisha, Rajasthan. Kerala is reported separately (Level 8A is not approved).
- Critical recall is printed only when the evaluation set has at least 10 official Critical rows.

## Key findings (interpretation written after the results; the numbers below are unchanged)

1. **No v2 model adds value over persistence.**
   - The rule selected `random_forest|two_stage|none`: mean outer macro-F1 0.847 against persistence's 0.845. That is a margin of 0.002, with a fold sd of about 0.09.
   - It passes the rule's "strictly greater" literally, but this is a tie.
   - Where a prior exists, the model reproduces it. In development it predicted 3 changes, none correct, and found 0 of 13 real changes.
   - Its whole development edge comes from the 2022 rows, which have no prior (macro-F1 0.43 vs 0.22).
2. **The 2024 backtest cannot evaluate a prior-based model.**
   - Its fit rows are the 146 rows of 2022, the only rows posted by C(2024). Every one of them has `prior_published_category = MISSING`.
   - So in training the prior is a constant, and all nominal and ordinal models fall to about the state-majority level.
3. **Two-stage defect, found only in the backtest.**
   - With no fit rows that have a prior, `TwoStageClassifier` falls back to "always CHANGE".
   - It therefore never predicts the prior, and all four two-stage models score about 0 on 2024.
   - This is an implementation defect. A neutral fallback, such as using stage 2 alone, would avoid it.
   - Under the rule it cannot be fixed or re-run on these results. Any corrected run must be labelled post hoc.
4. **2025 (previously seen once).** The fit rows (2022 + 2023) do have priors. The selected model's predictions are identical to persistence: macro-F1 0.867, accuracy 0.970, 0 changes predicted.
5. **Rainfall adds nothing measurable**, either with the full window or ending 31 Dec T-2: development mean outer macro-F1 0.853 (full window) and 0.856 (ending Dec T-2) vs 0.847 without rainfall and 0.845 for persistence, with fold sd about 0.09; 2025 identical. Publication dates are not evidenced (ADR-0019 D3).
6. **Kerala.** In 2025 the model and persistence are identical (87 rows). The 2024 Kerala result inherits the two-stage defect.
7. **Real class changes are rare.** Development has 13 changes among 651 MP/OD/RJ rows with a prior; 2024 has 8 among 476, and 2025 has 11 among 362. So little information exists to learn change detection from.


## 1. Development: nested CV, district-grouped, target years 2022-2024

Mean over the 5 outer folds (the rule's metric) next to persistence:

| model | mean macro-F1 | sd | mean bal. acc. | beats persistence |
|---|---:|---:|---:|---|
| majority | 0.213 | 0.017 | 0.250 | |
| state_majority | 0.410 | 0.077 | 0.436 | |
| persistence | 0.845 | 0.091 | 0.816 | |
| hist_gradient_boosting\|nominal\|balanced | 0.781 | 0.113 | 0.801 | False |
| hist_gradient_boosting\|nominal\|none | 0.773 | 0.109 | 0.790 | False |
| hist_gradient_boosting\|ordinal\|balanced | 0.694 | 0.035 | 0.713 | False |
| hist_gradient_boosting\|ordinal\|none | 0.724 | 0.089 | 0.736 | False |
| hist_gradient_boosting\|two_stage\|balanced | 0.795 | 0.049 | 0.836 | False |
| hist_gradient_boosting\|two_stage\|none | 0.836 | 0.086 | 0.846 | False |
| random_forest\|nominal\|balanced | 0.771 | 0.044 | 0.826 | False |
| random_forest\|nominal\|none | 0.777 | 0.101 | 0.813 | False |
| random_forest\|ordinal\|balanced | 0.799 | 0.063 | 0.837 | False |
| random_forest\|ordinal\|none | 0.755 | 0.095 | 0.791 | False |
| random_forest\|two_stage\|balanced | 0.748 | 0.070 | 0.810 | False |
| random_forest\|two_stage\|none **(selected)** | 0.847 | 0.097 | 0.854 | True |

Pooled out-of-fold predictions, all development rows:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 803 | 0.214 | 0.250 | 0.750 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.053 | 0.692 |
| state_majority | 803 | 0.441 | 0.452 | 0.877 | 0.997 | 0.000 | 0.000 | 0.812 | 0.000 | 0.080 | 0.538 |
| persistence | 803 | 0.844 | 0.801 | 0.948 | 0.998 | 0.831 | 0.571 | 0.805 | 0.571 |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 803 | 0.782 | 0.770 | 0.951 | 0.982 | 0.797 | 0.357 | 0.945 | 0.357 | 0.143 | 0.077 |
| hist_gradient_boosting\|nominal\|none | 803 | 0.767 | 0.750 | 0.950 | 0.982 | 0.780 | 0.286 | 0.953 | 0.286 | 0.111 | 0.077 |
| hist_gradient_boosting\|ordinal\|balanced | 803 | 0.722 | 0.713 | 0.950 | 0.985 | 0.763 | 0.143 | 0.961 | 0.143 | 0.167 | 0.154 |
| hist_gradient_boosting\|ordinal\|none | 803 | 0.770 | 0.757 | 0.955 | 0.985 | 0.797 | 0.286 | 0.961 | 0.286 | 0.143 | 0.077 |
| hist_gradient_boosting\|two_stage\|balanced | 803 | 0.808 | 0.817 | 0.950 | 0.980 | 0.797 | 0.571 | 0.922 | 0.571 | 0.125 | 0.077 |
| hist_gradient_boosting\|two_stage\|none | 803 | 0.842 | 0.833 | 0.960 | 0.985 | 0.831 | 0.571 | 0.945 | 0.571 | 0.500 | 0.077 |
| random_forest\|nominal\|balanced | 803 | 0.783 | 0.806 | 0.944 | 0.977 | 0.763 | 0.571 | 0.914 | 0.571 | 0.000 | 0.000 |
| random_forest\|nominal\|none | 803 | 0.795 | 0.776 | 0.954 | 0.982 | 0.814 | 0.357 | 0.953 | 0.357 | 0.182 | 0.154 |
| random_forest\|ordinal\|balanced | 803 | 0.804 | 0.814 | 0.945 | 0.970 | 0.763 | 0.571 | 0.953 | 0.571 | 0.182 | 0.154 |
| random_forest\|ordinal\|none | 803 | 0.761 | 0.762 | 0.949 | 0.983 | 0.780 | 0.357 | 0.930 | 0.357 | 0.200 | 0.231 |
| random_forest\|two_stage\|balanced | 803 | 0.763 | 0.795 | 0.930 | 0.973 | 0.814 | 0.571 | 0.820 | 0.571 | 0.050 | 0.077 |
| random_forest\|two_stage\|none | 803 | 0.853 | 0.835 | 0.961 | 0.985 | 0.831 | 0.571 | 0.953 | 0.571 | 0.000 | 0.000 |

### Development, state Madhya Pradesh

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 249 | 0.939 | 0.960 | 0.952 | 0.950 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| hist_gradient_boosting\|nominal\|none | 249 | 0.896 | 0.892 | 0.944 | 0.950 | 0.950 | 0.750 | 0.917 | n<10 (support 4) | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|balanced | 249 | 0.776 | 0.767 | 0.936 | 0.950 | 0.950 | 0.250 | 0.917 | n<10 (support 4) | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|none | 249 | 0.677 | 0.710 | 0.936 | 0.950 | 0.975 | 0.000 | 0.917 | n<10 (support 4) | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|balanced | 249 | 0.935 | 0.959 | 0.948 | 0.945 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| hist_gradient_boosting\|two_stage\|none | 249 | 0.939 | 0.960 | 0.952 | 0.950 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|nominal\|balanced | 249 | 0.889 | 0.954 | 0.932 | 0.923 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|nominal\|none | 249 | 0.939 | 0.960 | 0.952 | 0.950 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|ordinal\|balanced | 249 | 0.938 | 0.956 | 0.940 | 0.934 | 0.975 | 1.000 | 0.917 | n<10 (support 4) | 0.000 | 0.000 |
| random_forest\|ordinal\|none | 249 | 0.917 | 0.899 | 0.952 | 0.956 | 0.975 | 0.750 | 0.917 | n<10 (support 4) | 0.000 | 0.000 |
| random_forest\|two_stage\|balanced | 249 | 0.920 | 0.955 | 0.936 | 0.928 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 249 | 0.939 | 0.960 | 0.952 | 0.950 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |

### Development, state Odisha

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 430 | 0.745 | 0.681 | 0.981 | 0.998 | 0.364 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|nominal\|none | 430 | 0.745 | 0.681 | 0.981 | 0.998 | 0.364 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|balanced | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| hist_gradient_boosting\|ordinal\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| hist_gradient_boosting\|two_stage\|balanced | 430 | 0.812 | 0.770 | 0.984 | 0.995 | 0.545 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|nominal\|balanced | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|nominal\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|ordinal\|balanced | 430 | 0.754 | 0.766 | 0.974 | 0.986 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|ordinal\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|balanced | 430 | 0.812 | 0.770 | 0.984 | 0.995 | 0.545 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|two_stage\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |

### Development, state Rajasthan

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 124 | 0.008 | 0.250 | 0.016 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.082 | 0.889 |
| state_majority | 124 | 0.228 | 0.250 | 0.839 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 0.375 | 0.667 |
| persistence | 124 | 0.510 | 0.670 | 0.734 | 1.000 | 0.500 | 0.400 | 0.779 | 0.400 |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 124 | 0.502 | 0.513 | 0.847 | 0.500 | 0.500 | 0.100 | 0.952 | 0.100 | 0.200 | 0.111 |
| hist_gradient_boosting\|nominal\|none | 124 | 0.517 | 0.515 | 0.855 | 0.500 | 0.500 | 0.100 | 0.962 | 0.100 | 0.200 | 0.111 |
| hist_gradient_boosting\|ordinal\|balanced | 124 | 0.503 | 0.549 | 0.847 | 1.000 | 0.125 | 0.100 | 0.971 | 0.100 | 0.250 | 0.222 |
| hist_gradient_boosting\|ordinal\|none | 124 | 0.623 | 0.655 | 0.879 | 1.000 | 0.250 | 0.400 | 0.971 | 0.400 | 0.333 | 0.111 |
| hist_gradient_boosting\|two_stage\|balanced | 124 | 0.588 | 0.643 | 0.839 | 1.000 | 0.250 | 0.400 | 0.923 | 0.400 | 0.143 | 0.111 |
| hist_gradient_boosting\|two_stage\|none | 124 | 0.668 | 0.713 | 0.879 | 1.000 | 0.500 | 0.400 | 0.952 | 0.400 | 0.500 | 0.111 |
| random_forest\|nominal\|balanced | 124 | 0.502 | 0.578 | 0.815 | 1.000 | 0.000 | 0.400 | 0.913 | 0.400 | 0.000 | 0.000 |
| random_forest\|nominal\|none | 124 | 0.349 | 0.359 | 0.839 | 0.000 | 0.375 | 0.100 | 0.962 | 0.100 | 0.182 | 0.222 |
| random_forest\|ordinal\|balanced | 124 | 0.537 | 0.590 | 0.855 | 1.000 | 0.000 | 0.400 | 0.962 | 0.400 | 0.200 | 0.222 |
| random_forest\|ordinal\|none | 124 | 0.312 | 0.314 | 0.806 | 0.000 | 0.125 | 0.200 | 0.933 | 0.200 | 0.214 | 0.333 |
| random_forest\|two_stage\|balanced | 124 | 0.442 | 0.518 | 0.734 | 0.500 | 0.375 | 0.400 | 0.798 | 0.400 | 0.053 | 0.111 |
| random_forest\|two_stage\|none | 124 | 0.675 | 0.715 | 0.887 | 1.000 | 0.500 | 0.400 | 0.962 | 0.400 | 0.000 | 0.000 |

### Development, year 2022

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 146 | 0.223 | 0.250 | 0.808 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) |  |  |
| state_majority | 146 | 0.475 | 0.479 | 0.959 | 1.000 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |
| persistence | 146 | 0.223 | 0.250 | 0.808 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) |  |  |
| hist_gradient_boosting\|nominal\|balanced | 146 | 0.409 | 0.418 | 0.870 | 0.924 | 0.000 | 0.000 | 0.750 | n<10 (support 2) |  |  |
| hist_gradient_boosting\|nominal\|none | 146 | 0.415 | 0.429 | 0.877 | 0.924 | 0.000 | 0.000 | 0.792 | n<10 (support 2) |  |  |
| hist_gradient_boosting\|ordinal\|balanced | 146 | 0.422 | 0.441 | 0.890 | 0.932 | 0.000 | 0.000 | 0.833 | n<10 (support 2) |  |  |
| hist_gradient_boosting\|ordinal\|none | 146 | 0.422 | 0.441 | 0.890 | 0.932 | 0.000 | 0.000 | 0.833 | n<10 (support 2) |  |  |
| hist_gradient_boosting\|two_stage\|balanced | 146 | 0.415 | 0.429 | 0.877 | 0.924 | 0.000 | 0.000 | 0.792 | n<10 (support 2) |  |  |
| hist_gradient_boosting\|two_stage\|none | 146 | 0.416 | 0.431 | 0.884 | 0.932 | 0.000 | 0.000 | 0.792 | n<10 (support 2) |  |  |
| random_forest\|nominal\|balanced | 146 | 0.384 | 0.379 | 0.849 | 0.932 | 0.000 | 0.000 | 0.583 | n<10 (support 2) |  |  |
| random_forest\|nominal\|none | 146 | 0.433 | 0.462 | 0.904 | 0.932 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |
| random_forest\|ordinal\|balanced | 146 | 0.455 | 0.450 | 0.863 | 0.881 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |
| random_forest\|ordinal\|none | 146 | 0.449 | 0.433 | 0.890 | 0.941 | 0.000 | 0.000 | 0.792 | n<10 (support 2) |  |  |
| random_forest\|two_stage\|balanced | 146 | 0.409 | 0.418 | 0.870 | 0.924 | 0.000 | 0.000 | 0.750 | n<10 (support 2) |  |  |
| random_forest\|two_stage\|none | 146 | 0.433 | 0.462 | 0.904 | 0.932 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |

### Development, year 2023

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 180 | 0.216 | 0.250 | 0.761 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) | 0.073 | 0.600 |
| state_majority | 180 | 0.478 | 0.493 | 0.950 | 1.000 | 0.000 | 0.000 | 0.971 | n<10 (support 2) | 0.375 | 0.600 |
| persistence | 180 | 0.745 | 0.743 | 0.972 | 1.000 | 0.500 | 0.500 | 0.971 | n<10 (support 2) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 180 | 0.585 | 0.576 | 0.961 | 1.000 | 0.333 | 0.000 | 0.971 | n<10 (support 2) | 0.333 | 0.200 |
| hist_gradient_boosting\|nominal\|none | 180 | 0.590 | 0.576 | 0.961 | 1.000 | 0.333 | 0.000 | 0.971 | n<10 (support 2) | 0.333 | 0.200 |
| hist_gradient_boosting\|ordinal\|balanced | 180 | 0.588 | 0.576 | 0.961 | 1.000 | 0.333 | 0.000 | 0.971 | n<10 (support 2) | 0.500 | 0.400 |
| hist_gradient_boosting\|ordinal\|none | 180 | 0.702 | 0.701 | 0.967 | 1.000 | 0.333 | 0.500 | 0.971 | n<10 (support 2) | 0.500 | 0.200 |
| hist_gradient_boosting\|two_stage\|balanced | 180 | 0.726 | 0.732 | 0.956 | 0.985 | 0.500 | 0.500 | 0.943 | n<10 (support 2) | 0.333 | 0.200 |
| hist_gradient_boosting\|two_stage\|none | 180 | 0.756 | 0.743 | 0.972 | 1.000 | 0.500 | 0.500 | 0.971 | n<10 (support 2) | 1.000 | 0.200 |
| random_forest\|nominal\|balanced | 180 | 0.668 | 0.692 | 0.939 | 0.964 | 0.333 | 0.500 | 0.971 | n<10 (support 2) | 0.000 | 0.000 |
| random_forest\|nominal\|none | 180 | 0.612 | 0.611 | 0.961 | 1.000 | 0.500 | 0.000 | 0.943 | n<10 (support 2) | 0.333 | 0.200 |
| random_forest\|ordinal\|balanced | 180 | 0.673 | 0.690 | 0.950 | 0.985 | 0.333 | 0.500 | 0.943 | n<10 (support 2) | 0.400 | 0.400 |
| random_forest\|ordinal\|none | 180 | 0.687 | 0.694 | 0.961 | 1.000 | 0.333 | 0.500 | 0.943 | n<10 (support 2) | 0.400 | 0.400 |
| random_forest\|two_stage\|balanced | 180 | 0.646 | 0.698 | 0.917 | 0.964 | 0.500 | 0.500 | 0.829 | n<10 (support 2) | 0.143 | 0.200 |
| random_forest\|two_stage\|none | 180 | 0.727 | 0.736 | 0.967 | 1.000 | 0.500 | 0.500 | 0.943 | n<10 (support 2) | 0.000 | 0.000 |

### Development, year 2024

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 477 | 0.872 | 0.844 | 0.973 | 0.994 | 0.882 | 0.500 | 1.000 | 0.500 | 0.000 | 0.000 |
| hist_gradient_boosting\|nominal\|none | 477 | 0.844 | 0.814 | 0.969 | 0.994 | 0.863 | 0.400 | 1.000 | 0.400 | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|balanced | 477 | 0.772 | 0.760 | 0.964 | 0.997 | 0.843 | 0.200 | 1.000 | 0.200 | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|none | 477 | 0.814 | 0.795 | 0.971 | 0.997 | 0.882 | 0.300 | 1.000 | 0.300 | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|balanced | 477 | 0.871 | 0.879 | 0.971 | 0.997 | 0.863 | 0.700 | 0.957 | 0.700 | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|none | 477 | 0.916 | 0.896 | 0.979 | 0.997 | 0.902 | 0.700 | 0.986 | 0.700 | 0.000 | 0.000 |
| random_forest\|nominal\|balanced | 477 | 0.883 | 0.885 | 0.975 | 0.997 | 0.843 | 0.700 | 1.000 | 0.700 | 0.000 | 0.000 |
| random_forest\|nominal\|none | 477 | 0.852 | 0.836 | 0.966 | 0.991 | 0.882 | 0.500 | 0.971 | 0.500 | 0.125 | 0.125 |
| random_forest\|ordinal\|balanced | 477 | 0.874 | 0.877 | 0.969 | 0.994 | 0.843 | 0.700 | 0.971 | 0.700 | 0.000 | 0.000 |
| random_forest\|ordinal\|none | 477 | 0.817 | 0.806 | 0.962 | 0.991 | 0.863 | 0.400 | 0.971 | 0.400 | 0.100 | 0.125 |
| random_forest\|two_stage\|balanced | 477 | 0.828 | 0.854 | 0.954 | 0.994 | 0.882 | 0.700 | 0.841 | 0.700 | 0.000 | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.912 | 0.893 | 0.977 | 0.997 | 0.902 | 0.700 | 0.971 | 0.700 | 0.000 | 0.000 |

## 2. Development supplements for the focus candidate


### rain_full_window: `random_forest|two_stage|none`, 803 rows, mean outer macro-F1 0.853 (persistence 0.845)


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 803 | 0.214 | 0.250 | 0.750 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.053 | 0.692 |
| state_majority | 803 | 0.441 | 0.452 | 0.877 | 0.997 | 0.000 | 0.000 | 0.812 | 0.000 | 0.080 | 0.538 |
| persistence | 803 | 0.844 | 0.801 | 0.948 | 0.998 | 0.831 | 0.571 | 0.805 | 0.571 |  | 0.000 |
| random_forest\|two_stage\|none | 803 | 0.855 | 0.836 | 0.970 | 0.998 | 0.831 | 0.571 | 0.945 | 0.571 | 0.000 | 0.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 124 | 0.008 | 0.250 | 0.016 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.082 | 0.889 |
| state_majority | 124 | 0.228 | 0.250 | 0.839 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 0.375 | 0.667 |
| persistence | 124 | 0.510 | 0.670 | 0.734 | 1.000 | 0.500 | 0.400 | 0.779 | 0.400 |  | 0.000 |
| random_forest\|two_stage\|none | 124 | 0.667 | 0.713 | 0.879 | 1.000 | 0.500 | 0.400 | 0.952 | 0.400 | 0.000 | 0.000 |

year=2022:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 146 | 0.223 | 0.250 | 0.808 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) |  |  |
| state_majority | 146 | 0.475 | 0.479 | 0.959 | 1.000 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |
| persistence | 146 | 0.223 | 0.250 | 0.808 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) |  |  |
| random_forest\|two_stage\|none | 146 | 0.475 | 0.479 | 0.959 | 1.000 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |

year=2023:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 180 | 0.216 | 0.250 | 0.761 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) | 0.073 | 0.600 |
| state_majority | 180 | 0.478 | 0.493 | 0.950 | 1.000 | 0.000 | 0.000 | 0.971 | n<10 (support 2) | 0.375 | 0.600 |
| persistence | 180 | 0.745 | 0.743 | 0.972 | 1.000 | 0.500 | 0.500 | 0.971 | n<10 (support 2) |  | 0.000 |
| random_forest\|two_stage\|none | 180 | 0.727 | 0.736 | 0.967 | 1.000 | 0.500 | 0.500 | 0.943 | n<10 (support 2) | 0.000 | 0.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.900 | 0.889 | 0.975 | 0.997 | 0.902 | 0.700 | 0.957 | 0.700 | 0.000 | 0.000 |

### rain_ending_dec_T-2: `random_forest|two_stage|none`, 803 rows, mean outer macro-F1 0.856 (persistence 0.845)


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 803 | 0.214 | 0.250 | 0.750 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.053 | 0.692 |
| state_majority | 803 | 0.441 | 0.452 | 0.877 | 0.997 | 0.000 | 0.000 | 0.812 | 0.000 | 0.080 | 0.538 |
| persistence | 803 | 0.844 | 0.801 | 0.948 | 0.998 | 0.831 | 0.571 | 0.805 | 0.571 |  | 0.000 |
| random_forest\|two_stage\|none | 803 | 0.860 | 0.834 | 0.969 | 0.998 | 0.831 | 0.571 | 0.938 | 0.571 | 0.000 | 0.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 124 | 0.008 | 0.250 | 0.016 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.082 | 0.889 |
| state_majority | 124 | 0.228 | 0.250 | 0.839 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 0.375 | 0.667 |
| persistence | 124 | 0.510 | 0.670 | 0.734 | 1.000 | 0.500 | 0.400 | 0.779 | 0.400 |  | 0.000 |
| random_forest\|two_stage\|none | 124 | 0.615 | 0.711 | 0.871 | 1.000 | 0.500 | 0.400 | 0.942 | 0.400 | 0.000 | 0.000 |

year=2022:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 146 | 0.223 | 0.250 | 0.808 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) |  |  |
| state_majority | 146 | 0.475 | 0.479 | 0.959 | 1.000 | 0.000 | 0.000 | 0.917 | n<10 (support 2) |  |  |
| persistence | 146 | 0.223 | 0.250 | 0.808 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) |  |  |
| random_forest\|two_stage\|none | 146 | 0.461 | 0.458 | 0.945 | 1.000 | 0.000 | 0.000 | 0.833 | n<10 (support 2) |  |  |

year=2023:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 180 | 0.216 | 0.250 | 0.761 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 2) | 0.073 | 0.600 |
| state_majority | 180 | 0.478 | 0.493 | 0.950 | 1.000 | 0.000 | 0.000 | 0.971 | n<10 (support 2) | 0.375 | 0.600 |
| persistence | 180 | 0.745 | 0.743 | 0.972 | 1.000 | 0.500 | 0.500 | 0.971 | n<10 (support 2) |  | 0.000 |
| random_forest\|two_stage\|none | 180 | 0.727 | 0.736 | 0.967 | 1.000 | 0.500 | 0.500 | 0.943 | n<10 (support 2) | 0.000 | 0.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.912 | 0.893 | 0.977 | 0.997 | 0.902 | 0.700 | 0.971 | 0.700 | 0.000 | 0.000 |

### with_kerala: `random_forest|two_stage|none`, 1013 rows, mean outer macro-F1 0.870 (persistence 0.846)


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 1013 | 0.217 | 0.250 | 0.767 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.049 | 0.692 |
| state_majority | 1013 | 0.439 | 0.452 | 0.868 | 0.997 | 0.000 | 0.000 | 0.812 | 0.000 | 0.068 | 0.538 |
| persistence | 1013 | 0.819 | 0.757 | 0.939 | 0.999 | 0.697 | 0.526 | 0.805 | 0.526 |  | 0.000 |
| random_forest\|two_stage\|none | 1013 | 0.842 | 0.799 | 0.959 | 0.996 | 0.697 | 0.526 | 0.977 | 0.526 |  | 0.000 |

state=Kerala:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 210 | 0.303 | 0.333 | 0.833 | 1.000 | 0.000 | 0.000 |  | n<10 (support 5) | 0.000 |  |
| state_majority | 210 | 0.303 | 0.333 | 0.833 | 1.000 | 0.000 | 0.000 |  | n<10 (support 5) | 0.000 |  |
| persistence | 210 | 0.707 | 0.611 | 0.905 | 1.000 | 0.433 | 0.400 |  | n<10 (support 5) |  |  |
| random_forest\|two_stage\|none | 210 | 0.696 | 0.607 | 0.895 | 0.989 | 0.433 | 0.400 |  | n<10 (support 5) |  |  |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 249 | 0.210 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 249 | 0.980 | 0.972 | 0.984 | 0.994 | 0.975 | 1.000 | 0.917 | n<10 (support 4) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 430 | 0.494 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 430 | 0.850 | 0.773 | 0.988 | 1.000 | 0.545 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 124 | 0.008 | 0.250 | 0.016 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.082 | 0.889 |
| state_majority | 124 | 0.228 | 0.250 | 0.839 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 | 0.375 | 0.667 |
| persistence | 124 | 0.510 | 0.670 | 0.734 | 1.000 | 0.500 | 0.400 | 0.779 | 0.400 |  | 0.000 |
| random_forest\|two_stage\|none | 124 | 0.703 | 0.723 | 0.911 | 1.000 | 0.500 | 0.400 | 0.990 | 0.400 |  | 0.000 |

year=2022:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 226 | 0.226 | 0.250 | 0.827 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) |  |  |
| state_majority | 226 | 0.470 | 0.479 | 0.925 | 1.000 | 0.000 | 0.000 | 0.917 | n<10 (support 4) |  |  |
| persistence | 226 | 0.226 | 0.250 | 0.827 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) |  |  |
| random_forest\|two_stage\|none | 226 | 0.470 | 0.479 | 0.925 | 1.000 | 0.000 | 0.000 | 0.917 | n<10 (support 4) |  |  |

year=2023:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 237 | 0.219 | 0.250 | 0.781 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.073 | 0.600 |
| state_majority | 237 | 0.474 | 0.493 | 0.924 | 1.000 | 0.000 | 0.000 | 0.971 | n<10 (support 3) | 0.375 | 0.600 |
| persistence | 237 | 0.656 | 0.630 | 0.941 | 1.000 | 0.214 | 0.333 | 0.971 | n<10 (support 3) |  | 0.000 |
| random_forest\|two_stage\|none | 237 | 0.646 | 0.627 | 0.932 | 0.989 | 0.214 | 0.333 | 0.971 | n<10 (support 3) |  | 0.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 550 | 0.212 | 0.250 | 0.736 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.042 | 0.750 |
| state_majority | 550 | 0.409 | 0.423 | 0.820 | 0.995 | 0.000 | 0.000 | 0.696 | 0.000 | 0.042 | 0.500 |
| persistence | 550 | 0.934 | 0.917 | 0.984 | 0.998 | 0.922 | 0.750 | 1.000 | 0.750 |  | 0.000 |
| random_forest\|two_stage\|none | 550 | 0.934 | 0.917 | 0.984 | 0.998 | 0.922 | 0.750 | 1.000 | 0.750 |  | 0.000 |

## 3. Held-out years


### 2024: BACKTEST_2024_ONE_SHOT

Fit rows 146 (by year {'2022': 146}); test rows 477, classes {'Safe': 347, 'Semi-Critical': 51, 'Over-Exploited': 69, 'Critical': 10}.


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 477 | 0.448 | 0.443 | 0.822 | 0.991 | 0.000 | 0.100 | 0.681 | 0.100 | 0.037 | 0.375 |
| hist_gradient_boosting\|nominal\|none | 477 | 0.404 | 0.417 | 0.818 | 0.988 | 0.000 | 0.000 | 0.681 | 0.000 | 0.048 | 0.500 |
| hist_gradient_boosting\|ordinal\|balanced | 477 | 0.416 | 0.425 | 0.820 | 0.986 | 0.020 | 0.000 | 0.696 | 0.000 | 0.049 | 0.500 |
| hist_gradient_boosting\|ordinal\|none | 477 | 0.387 | 0.394 | 0.769 | 0.971 | 0.000 | 0.200 | 0.406 | 0.200 | 0.038 | 0.500 |
| hist_gradient_boosting\|two_stage\|balanced | 477 | 0.005 | 0.006 | 0.004 | 0.003 | 0.020 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |
| hist_gradient_boosting\|two_stage\|none | 477 | 0.007 | 0.006 | 0.004 | 0.003 | 0.020 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |
| random_forest\|nominal\|balanced | 477 | 0.408 | 0.459 | 0.730 | 0.839 | 0.000 | 0.200 | 0.797 | 0.200 | 0.024 | 0.375 |
| random_forest\|nominal\|none | 477 | 0.353 | 0.386 | 0.751 | 0.905 | 0.000 | 0.000 | 0.638 | 0.000 | 0.043 | 0.625 |
| random_forest\|ordinal\|balanced | 477 | 0.340 | 0.421 | 0.702 | 0.787 | 0.000 | 0.000 | 0.899 | 0.000 | 0.029 | 0.500 |
| random_forest\|ordinal\|none | 477 | 0.357 | 0.385 | 0.757 | 0.916 | 0.000 | 0.000 | 0.623 | 0.000 | 0.044 | 0.625 |
| random_forest\|two_stage\|balanced | 477 | 0.004 | 0.006 | 0.004 | 0.003 | 0.020 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |
| random_forest\|two_stage\|none | 477 | 0.001 | 0.001 | 0.002 | 0.003 | 0.000 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 222 | 0.992 | 0.992 | 0.991 | 0.994 | 0.975 | 1.000 | 1.000 | n<10 (support 4) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 222 | 0.230 | 0.262 | 0.712 | 1.000 | 0.000 | 0.000 | 0.048 | n<10 (support 4) | 0.016 | 1.000 |
| hist_gradient_boosting\|nominal\|none | 222 | 0.227 | 0.259 | 0.703 | 0.987 | 0.000 | 0.000 | 0.048 | n<10 (support 4) | 0.015 | 1.000 |
| hist_gradient_boosting\|ordinal\|balanced | 222 | 0.218 | 0.251 | 0.698 | 0.981 | 0.025 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| hist_gradient_boosting\|ordinal\|none | 222 | 0.222 | 0.249 | 0.676 | 0.949 | 0.000 | 0.000 | 0.048 | n<10 (support 4) | 0.014 | 1.000 |
| hist_gradient_boosting\|two_stage\|balanced | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |
| hist_gradient_boosting\|two_stage\|none | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |
| random_forest\|nominal\|balanced | 222 | 0.239 | 0.303 | 0.536 | 0.688 | 0.000 | 0.000 | 0.524 | n<10 (support 4) | 0.010 | 1.000 |
| random_forest\|nominal\|none | 222 | 0.244 | 0.280 | 0.617 | 0.834 | 0.000 | 0.000 | 0.286 | n<10 (support 4) | 0.012 | 1.000 |
| random_forest\|ordinal\|balanced | 222 | 0.226 | 0.316 | 0.486 | 0.599 | 0.000 | 0.000 | 0.667 | n<10 (support 4) | 0.009 | 1.000 |
| random_forest\|ordinal\|none | 222 | 0.241 | 0.273 | 0.626 | 0.854 | 0.000 | 0.000 | 0.238 | n<10 (support 4) | 0.012 | 1.000 |
| random_forest\|two_stage\|balanced | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |
| random_forest\|two_stage\|none | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 193 | 0.943 | 0.900 | 0.995 | 1.000 | 0.800 |  |  | no Critical rows |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 193 | 0.492 | 0.497 | 0.969 | 0.995 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|nominal\|none | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|balanced | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|none | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|balanced | 193 | 0.013 | 0.100 | 0.005 | 0.000 | 0.200 |  |  | no Critical rows | 0.005 | 1.000 |
| hist_gradient_boosting\|two_stage\|none | 193 | 0.022 | 0.100 | 0.005 | 0.000 | 0.200 |  |  | no Critical rows | 0.005 | 1.000 |
| random_forest\|nominal\|balanced | 193 | 0.487 | 0.487 | 0.948 | 0.973 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|nominal\|none | 193 | 0.487 | 0.484 | 0.943 | 0.968 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|ordinal\|balanced | 193 | 0.482 | 0.476 | 0.927 | 0.952 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|ordinal\|none | 193 | 0.488 | 0.487 | 0.948 | 0.973 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|two_stage\|balanced | 193 | 0.010 | 0.100 | 0.005 | 0.000 | 0.200 |  |  | no Critical rows | 0.005 | 1.000 |
| random_forest\|two_stage\|none | 193 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |  |  | no Critical rows | 0.005 | 1.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.085 | 0.833 |
| state_majority | 62 | 0.218 | 0.250 | 0.774 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 6) | 0.273 | 0.500 |
| persistence | 62 | 0.742 | 0.750 | 0.903 | 1.000 | 0.500 | 0.500 | 1.000 | n<10 (support 6) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 62 | 0.273 | 0.281 | 0.758 | 0.000 | 0.000 | 0.167 | 0.958 | n<10 (support 6) | 0.182 | 0.333 |
| hist_gradient_boosting\|nominal\|none | 62 | 0.213 | 0.240 | 0.742 | 0.000 | 0.000 | 0.000 | 0.958 | n<10 (support 6) | 0.231 | 0.500 |
| hist_gradient_boosting\|ordinal\|balanced | 62 | 0.218 | 0.250 | 0.774 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 6) | 0.273 | 0.500 |
| hist_gradient_boosting\|ordinal\|none | 62 | 0.214 | 0.224 | 0.468 | 0.000 | 0.000 | 0.333 | 0.562 | n<10 (support 6) | 0.100 | 0.500 |
| hist_gradient_boosting\|two_stage\|balanced | 62 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |
| hist_gradient_boosting\|two_stage\|none | 62 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |
| random_forest\|nominal\|balanced | 62 | 0.291 | 0.312 | 0.742 | 0.000 | 0.000 | 0.333 | 0.917 | n<10 (support 6) | 0.167 | 0.333 |
| random_forest\|nominal\|none | 62 | 0.229 | 0.323 | 0.629 | 0.500 | 0.000 | 0.000 | 0.792 | n<10 (support 6) | 0.190 | 0.667 |
| random_forest\|ordinal\|balanced | 62 | 0.218 | 0.250 | 0.774 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 6) | 0.273 | 0.500 |
| random_forest\|ordinal\|none | 62 | 0.230 | 0.323 | 0.629 | 0.500 | 0.000 | 0.000 | 0.792 | n<10 (support 6) | 0.190 | 0.667 |
| random_forest\|two_stage\|balanced | 62 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |
| random_forest\|two_stage\|none | 62 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 477 | 0.448 | 0.443 | 0.822 | 0.991 | 0.000 | 0.100 | 0.681 | 0.100 | 0.037 | 0.375 |
| hist_gradient_boosting\|nominal\|none | 477 | 0.404 | 0.417 | 0.818 | 0.988 | 0.000 | 0.000 | 0.681 | 0.000 | 0.048 | 0.500 |
| hist_gradient_boosting\|ordinal\|balanced | 477 | 0.416 | 0.425 | 0.820 | 0.986 | 0.020 | 0.000 | 0.696 | 0.000 | 0.049 | 0.500 |
| hist_gradient_boosting\|ordinal\|none | 477 | 0.387 | 0.394 | 0.769 | 0.971 | 0.000 | 0.200 | 0.406 | 0.200 | 0.038 | 0.500 |
| hist_gradient_boosting\|two_stage\|balanced | 477 | 0.005 | 0.006 | 0.004 | 0.003 | 0.020 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |
| hist_gradient_boosting\|two_stage\|none | 477 | 0.007 | 0.006 | 0.004 | 0.003 | 0.020 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |
| random_forest\|nominal\|balanced | 477 | 0.408 | 0.459 | 0.730 | 0.839 | 0.000 | 0.200 | 0.797 | 0.200 | 0.024 | 0.375 |
| random_forest\|nominal\|none | 477 | 0.353 | 0.386 | 0.751 | 0.905 | 0.000 | 0.000 | 0.638 | 0.000 | 0.043 | 0.625 |
| random_forest\|ordinal\|balanced | 477 | 0.340 | 0.421 | 0.702 | 0.787 | 0.000 | 0.000 | 0.899 | 0.000 | 0.029 | 0.500 |
| random_forest\|ordinal\|none | 477 | 0.357 | 0.385 | 0.757 | 0.916 | 0.000 | 0.000 | 0.623 | 0.000 | 0.044 | 0.625 |
| random_forest\|two_stage\|balanced | 477 | 0.004 | 0.006 | 0.004 | 0.003 | 0.020 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |
| random_forest\|two_stage\|none | 477 | 0.001 | 0.001 | 0.002 | 0.003 | 0.000 | 0.000 | 0.000 | 0.000 | 0.017 | 1.000 |

#### 2024 supplement rain_full_window (`random_forest|two_stage|none`), fit 146, test 477


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.025 | 0.056 | 0.008 | 0.003 | 0.020 | 0.200 | 0.000 | 0.200 | 0.017 | 1.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 222 | 0.992 | 0.992 | 0.991 | 0.994 | 0.975 | 1.000 | 1.000 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 193 | 0.943 | 0.900 | 0.995 | 1.000 | 0.800 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 193 | 0.007 | 0.100 | 0.005 | 0.000 | 0.200 |  |  | no Critical rows | 0.005 | 1.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.085 | 0.833 |
| state_majority | 62 | 0.218 | 0.250 | 0.774 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 6) | 0.273 | 0.500 |
| persistence | 62 | 0.742 | 0.750 | 0.903 | 1.000 | 0.500 | 0.500 | 1.000 | n<10 (support 6) |  | 0.000 |
| random_forest\|two_stage\|none | 62 | 0.023 | 0.083 | 0.032 | 0.000 | 0.000 | 0.333 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.025 | 0.056 | 0.008 | 0.003 | 0.020 | 0.200 | 0.000 | 0.200 | 0.017 | 1.000 |

#### 2024 supplement rain_ending_dec_T-2 (`random_forest|two_stage|none`), fit 146, test 477


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.019 | 0.026 | 0.004 | 0.003 | 0.000 | 0.100 | 0.000 | 0.100 | 0.017 | 1.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 222 | 0.992 | 0.992 | 0.991 | 0.994 | 0.975 | 1.000 | 1.000 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 193 | 0.943 | 0.900 | 0.995 | 1.000 | 0.800 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 193 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |  |  | no Critical rows | 0.005 | 1.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.085 | 0.833 |
| state_majority | 62 | 0.218 | 0.250 | 0.774 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 6) | 0.273 | 0.500 |
| persistence | 62 | 0.742 | 0.750 | 0.903 | 1.000 | 0.500 | 0.500 | 1.000 | n<10 (support 6) |  | 0.000 |
| random_forest\|two_stage\|none | 62 | 0.021 | 0.042 | 0.016 | 0.000 | 0.000 | 0.167 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 477 | 0.211 | 0.250 | 0.727 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.047 | 0.750 |
| state_majority | 477 | 0.410 | 0.422 | 0.824 | 0.994 | 0.000 | 0.000 | 0.696 | 0.000 | 0.050 | 0.500 |
| persistence | 477 | 0.920 | 0.900 | 0.981 | 0.997 | 0.902 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 477 | 0.019 | 0.026 | 0.004 | 0.003 | 0.000 | 0.100 | 0.000 | 0.100 | 0.017 | 1.000 |

#### 2024 supplement with_kerala (`random_forest|two_stage|none`), fit 226, test 550


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 550 | 0.212 | 0.250 | 0.736 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.042 | 0.750 |
| state_majority | 550 | 0.409 | 0.423 | 0.820 | 0.995 | 0.000 | 0.000 | 0.696 | 0.000 | 0.042 | 0.500 |
| persistence | 550 | 0.934 | 0.917 | 0.984 | 0.998 | 0.922 | 0.750 | 1.000 | 0.750 |  | 0.000 |
| random_forest\|two_stage\|none | 550 | 0.012 | 0.046 | 0.007 | 0.002 | 0.016 | 0.167 | 0.000 | 0.167 | 0.015 | 1.000 |

state=Kerala:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 73 | 0.295 | 0.333 | 0.795 | 1.000 | 0.000 | 0.000 |  | n<10 (support 2) | 0.000 |  |
| state_majority | 73 | 0.295 | 0.333 | 0.795 | 1.000 | 0.000 | 0.000 |  | n<10 (support 2) | 0.000 |  |
| persistence | 73 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |  | n<10 (support 2) |  |  |
| random_forest\|two_stage\|none | 73 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |  | n<10 (support 2) | 0.000 |  |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| state_majority | 222 | 0.207 | 0.250 | 0.707 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.015 | 1.000 |
| persistence | 222 | 0.992 | 0.992 | 0.991 | 0.994 | 0.975 | 1.000 | 1.000 | n<10 (support 4) |  | 0.000 |
| random_forest\|two_stage\|none | 222 | 0.002 | 0.002 | 0.005 | 0.006 | 0.000 | 0.000 | 0.000 | n<10 (support 4) | 0.005 | 1.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 193 | 0.493 | 0.500 | 0.974 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 193 | 0.943 | 0.900 | 0.995 | 1.000 | 0.800 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 193 | 0.008 | 0.100 | 0.005 | 0.000 | 0.200 |  |  | no Critical rows | 0.005 | 1.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 6) | 0.085 | 0.833 |
| state_majority | 62 | 0.218 | 0.250 | 0.774 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 6) | 0.273 | 0.500 |
| persistence | 62 | 0.742 | 0.750 | 0.903 | 1.000 | 0.500 | 0.500 | 1.000 | n<10 (support 6) |  | 0.000 |
| random_forest\|two_stage\|none | 62 | 0.020 | 0.083 | 0.032 | 0.000 | 0.000 | 0.333 | 0.000 | n<10 (support 6) | 0.097 | 1.000 |

year=2024:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 550 | 0.212 | 0.250 | 0.736 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.042 | 0.750 |
| state_majority | 550 | 0.409 | 0.423 | 0.820 | 0.995 | 0.000 | 0.000 | 0.696 | 0.000 | 0.042 | 0.500 |
| persistence | 550 | 0.934 | 0.917 | 0.984 | 0.998 | 0.922 | 0.750 | 1.000 | 0.750 |  | 0.000 |
| random_forest\|two_stage\|none | 550 | 0.012 | 0.046 | 0.007 | 0.002 | 0.016 | 0.167 | 0.000 | 0.167 | 0.015 | 1.000 |

### 2025: PREVIOUSLY_SEEN_ONCE_2025

Fit rows 326 (by year {'2023': 180, '2022': 146}); test rows 362, classes {'Safe': 252, 'Semi-Critical': 41, 'Over-Exploited': 61, 'Critical': 8}.


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 362 | 0.205 | 0.250 | 0.696 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 8) | 0.066 | 0.636 |
| state_majority | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| persistence | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 362 | 0.502 | 0.520 | 0.865 | 0.984 | 0.098 | 0.000 | 1.000 | n<10 (support 8) | 0.093 | 0.364 |
| hist_gradient_boosting\|nominal\|none | 362 | 0.445 | 0.482 | 0.848 | 0.992 | 0.000 | 0.000 | 0.934 | n<10 (support 8) | 0.083 | 0.364 |
| hist_gradient_boosting\|ordinal\|balanced | 362 | 0.569 | 0.574 | 0.834 | 0.992 | 0.049 | 0.500 | 0.754 | n<10 (support 8) | 0.071 | 0.364 |
| hist_gradient_boosting\|ordinal\|none | 362 | 0.498 | 0.499 | 0.823 | 0.992 | 0.000 | 0.250 | 0.754 | n<10 (support 8) | 0.069 | 0.364 |
| hist_gradient_boosting\|two_stage\|balanced | 362 | 0.837 | 0.830 | 0.950 | 0.988 | 0.707 | 0.625 | 1.000 | n<10 (support 8) | 0.111 | 0.091 |
| hist_gradient_boosting\|two_stage\|none | 362 | 0.862 | 0.851 | 0.967 | 1.000 | 0.780 | 0.625 | 1.000 | n<10 (support 8) | 0.000 | 0.000 |
| random_forest\|nominal\|balanced | 362 | 0.465 | 0.504 | 0.862 | 0.992 | 0.024 | 0.000 | 1.000 | n<10 (support 8) | 0.093 | 0.364 |
| random_forest\|nominal\|none | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| random_forest\|ordinal\|balanced | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| random_forest\|ordinal\|none | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| random_forest\|two_stage\|balanced | 362 | 0.743 | 0.726 | 0.950 | 0.992 | 0.805 | 0.125 | 0.984 | n<10 (support 8) | 0.300 | 0.273 |
| random_forest\|two_stage\|none | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| state_majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| persistence | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 131 | 0.463 | 0.497 | 0.771 | 0.989 | 0.000 | 0.000 | 1.000 | n<10 (support 3) | 0.037 | 0.250 |
| hist_gradient_boosting\|nominal\|none | 131 | 0.422 | 0.433 | 0.748 | 1.000 | 0.000 | 0.000 | 0.733 | n<10 (support 3) | 0.033 | 0.250 |
| hist_gradient_boosting\|ordinal\|balanced | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| hist_gradient_boosting\|ordinal\|none | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| hist_gradient_boosting\|two_stage\|balanced | 131 | 0.913 | 0.875 | 0.954 | 0.989 | 0.846 | 0.667 | 1.000 | n<10 (support 3) | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|none | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |
| random_forest\|nominal\|balanced | 131 | 0.451 | 0.500 | 0.779 | 1.000 | 0.000 | 0.000 | 1.000 | n<10 (support 3) | 0.038 | 0.250 |
| random_forest\|nominal\|none | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| random_forest\|ordinal\|balanced | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| random_forest\|ordinal\|none | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| random_forest\|two_stage\|balanced | 131 | 0.843 | 0.802 | 0.954 | 0.989 | 0.885 | 0.333 | 1.000 | n<10 (support 3) | 0.000 | 0.000 |
| random_forest\|two_stage\|none | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 169 | 0.794 | 0.747 | 0.976 | 0.994 | 0.500 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|nominal\|none | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|balanced | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|ordinal\|none | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|balanced | 169 | 0.914 | 0.914 | 0.988 | 0.994 | 0.833 |  |  | no Critical rows | 0.000 | 0.000 |
| hist_gradient_boosting\|two_stage\|none | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |
| random_forest\|nominal\|balanced | 169 | 0.635 | 0.583 | 0.970 | 1.000 | 0.167 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|nominal\|none | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|ordinal\|balanced | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|ordinal\|none | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|two_stage\|balanced | 169 | 0.914 | 0.914 | 0.988 | 0.994 | 0.833 |  |  | no Critical rows | 0.000 | 0.000 |
| random_forest\|two_stage\|none | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 5) | 0.100 | 1.000 |
| state_majority | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| persistence | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 62 | 0.263 | 0.278 | 0.758 | 0.000 | 0.111 | 0.000 | 1.000 | n<10 (support 5) | 0.231 | 0.500 |
| hist_gradient_boosting\|nominal\|none | 62 | 0.215 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.231 | 0.500 |
| hist_gradient_boosting\|ordinal\|balanced | 62 | 0.459 | 0.506 | 0.839 | 0.000 | 0.222 | 0.800 | 1.000 | n<10 (support 5) | 0.300 | 0.500 |
| hist_gradient_boosting\|ordinal\|none | 62 | 0.323 | 0.350 | 0.774 | 0.000 | 0.000 | 0.400 | 1.000 | n<10 (support 5) | 0.250 | 0.500 |
| hist_gradient_boosting\|two_stage\|balanced | 62 | 0.621 | 0.581 | 0.839 | 0.500 | 0.222 | 0.600 | 1.000 | n<10 (support 5) | 0.167 | 0.167 |
| hist_gradient_boosting\|two_stage\|none | 62 | 0.771 | 0.761 | 0.887 | 1.000 | 0.444 | 0.600 | 1.000 | n<10 (support 5) | 0.000 | 0.000 |
| random_forest\|nominal\|balanced | 62 | 0.215 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.231 | 0.500 |
| random_forest\|nominal\|none | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| random_forest\|ordinal\|balanced | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| random_forest\|ordinal\|none | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| random_forest\|two_stage\|balanced | 62 | 0.627 | 0.633 | 0.839 | 1.000 | 0.556 | 0.000 | 0.978 | n<10 (support 5) | 0.429 | 0.500 |
| random_forest\|two_stage\|none | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |

year=2025:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 362 | 0.205 | 0.250 | 0.696 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 8) | 0.066 | 0.636 |
| state_majority | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| persistence | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |
| hist_gradient_boosting\|nominal\|balanced | 362 | 0.502 | 0.520 | 0.865 | 0.984 | 0.098 | 0.000 | 1.000 | n<10 (support 8) | 0.093 | 0.364 |
| hist_gradient_boosting\|nominal\|none | 362 | 0.445 | 0.482 | 0.848 | 0.992 | 0.000 | 0.000 | 0.934 | n<10 (support 8) | 0.083 | 0.364 |
| hist_gradient_boosting\|ordinal\|balanced | 362 | 0.569 | 0.574 | 0.834 | 0.992 | 0.049 | 0.500 | 0.754 | n<10 (support 8) | 0.071 | 0.364 |
| hist_gradient_boosting\|ordinal\|none | 362 | 0.498 | 0.499 | 0.823 | 0.992 | 0.000 | 0.250 | 0.754 | n<10 (support 8) | 0.069 | 0.364 |
| hist_gradient_boosting\|two_stage\|balanced | 362 | 0.837 | 0.830 | 0.950 | 0.988 | 0.707 | 0.625 | 1.000 | n<10 (support 8) | 0.111 | 0.091 |
| hist_gradient_boosting\|two_stage\|none | 362 | 0.862 | 0.851 | 0.967 | 1.000 | 0.780 | 0.625 | 1.000 | n<10 (support 8) | 0.000 | 0.000 |
| random_forest\|nominal\|balanced | 362 | 0.465 | 0.504 | 0.862 | 0.992 | 0.024 | 0.000 | 1.000 | n<10 (support 8) | 0.093 | 0.364 |
| random_forest\|nominal\|none | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| random_forest\|ordinal\|balanced | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| random_forest\|ordinal\|none | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| random_forest\|two_stage\|balanced | 362 | 0.743 | 0.726 | 0.950 | 0.992 | 0.805 | 0.125 | 0.984 | n<10 (support 8) | 0.300 | 0.273 |
| random_forest\|two_stage\|none | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |

#### 2025 supplement rain_full_window (`random_forest|two_stage|none`), fit 326, test 362


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 362 | 0.205 | 0.250 | 0.696 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 8) | 0.066 | 0.636 |
| state_majority | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| persistence | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |
| random_forest\|two_stage\|none | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| state_majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| persistence | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |
| random_forest\|two_stage\|none | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 5) | 0.100 | 1.000 |
| state_majority | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| persistence | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |
| random_forest\|two_stage\|none | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |

year=2025:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 362 | 0.205 | 0.250 | 0.696 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 8) | 0.066 | 0.636 |
| state_majority | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| persistence | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |
| random_forest\|two_stage\|none | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |

#### 2025 supplement rain_ending_dec_T-2 (`random_forest|two_stage|none`), fit 326, test 362


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 362 | 0.205 | 0.250 | 0.696 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 8) | 0.066 | 0.636 |
| state_majority | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| persistence | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |
| random_forest\|two_stage\|none | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| state_majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| persistence | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |
| random_forest\|two_stage\|none | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 5) | 0.100 | 1.000 |
| state_majority | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| persistence | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |
| random_forest\|two_stage\|none | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |

year=2025:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 362 | 0.205 | 0.250 | 0.696 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 8) | 0.066 | 0.636 |
| state_majority | 362 | 0.413 | 0.437 | 0.818 | 0.992 | 0.000 | 0.000 | 0.754 | n<10 (support 8) | 0.083 | 0.455 |
| persistence | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |
| random_forest\|two_stage\|none | 362 | 0.867 | 0.857 | 0.970 | 1.000 | 0.805 | 0.625 | 1.000 | n<10 (support 8) |  | 0.000 |

#### 2025 supplement with_kerala (`random_forest|two_stage|none`), fit 406, test 449


all:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 449 | 0.210 | 0.250 | 0.724 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.066 | 0.667 |
| state_majority | 449 | 0.414 | 0.437 | 0.822 | 0.994 | 0.000 | 0.000 | 0.754 | 0.000 | 0.080 | 0.500 |
| persistence | 449 | 0.892 | 0.886 | 0.973 | 0.997 | 0.849 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 449 | 0.892 | 0.886 | 0.973 | 0.997 | 0.849 | 0.700 | 1.000 | 0.700 |  | 0.000 |

state=Kerala:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 87 | 0.304 | 0.333 | 0.839 | 1.000 | 0.000 | 0.000 |  | n<10 (support 2) | 0.067 | 1.000 |
| state_majority | 87 | 0.304 | 0.333 | 0.839 | 1.000 | 0.000 | 0.000 |  | n<10 (support 2) | 0.067 | 1.000 |
| persistence | 87 | 0.984 | 0.995 | 0.989 | 0.986 | 1.000 | 1.000 |  | n<10 (support 2) |  | 0.000 |
| random_forest\|two_stage\|none | 87 | 0.984 | 0.995 | 0.989 | 0.986 | 1.000 | 1.000 |  | n<10 (support 2) |  | 0.000 |

state=Madhya Pradesh:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| state_majority | 131 | 0.200 | 0.250 | 0.664 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 3) | 0.024 | 0.250 |
| persistence | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |
| random_forest\|two_stage\|none | 131 | 0.926 | 0.888 | 0.969 | 1.000 | 0.885 | 0.667 | 1.000 | n<10 (support 3) |  | 0.000 |

state=Odisha:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| state_majority | 169 | 0.491 | 0.500 | 0.964 | 1.000 | 0.000 |  |  | no Critical rows | 0.000 | 0.000 |
| persistence | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |
| random_forest\|two_stage\|none | 169 | 0.953 | 0.917 | 0.994 | 1.000 | 0.833 |  |  | no Critical rows |  | 0.000 |

state=Rajasthan:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 62 | 0.016 | 0.250 | 0.032 | 1.000 | 0.000 | 0.000 | 0.000 | n<10 (support 5) | 0.100 | 1.000 |
| state_majority | 62 | 0.213 | 0.250 | 0.742 | 0.000 | 0.000 | 0.000 | 1.000 | n<10 (support 5) | 0.286 | 0.667 |
| persistence | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |
| random_forest\|two_stage\|none | 62 | 0.798 | 0.789 | 0.903 | 1.000 | 0.556 | 0.600 | 1.000 | n<10 (support 5) |  | 0.000 |

year=2025:

| model | n | macro-F1 | bal. acc. | accuracy | recall Safe | recall Semi-Crit. | recall Critical | recall Over-Expl. | Critical recall (rule) | change precision | change recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| majority | 449 | 0.210 | 0.250 | 0.724 | 1.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.066 | 0.667 |
| state_majority | 449 | 0.414 | 0.437 | 0.822 | 0.994 | 0.000 | 0.000 | 0.754 | 0.000 | 0.080 | 0.500 |
| persistence | 449 | 0.892 | 0.886 | 0.973 | 0.997 | 0.849 | 0.700 | 1.000 | 0.700 |  | 0.000 |
| random_forest\|two_stage\|none | 449 | 0.892 | 0.886 | 0.973 | 0.997 | 0.849 | 0.700 | 1.000 | 0.700 |  | 0.000 |
