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
