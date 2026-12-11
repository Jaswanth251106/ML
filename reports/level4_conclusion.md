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
