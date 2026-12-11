# Handoff Report — Level 4: Improve and validate

## 1. Summary
- **Milestone ID:** Level 4 (operator roadmap "Improve and validate"). It builds on the Level 2 datasets and the Level 3 code.
- **Responsible session:** Claude Code implementation session. It also implemented Levels 2 and 3, and verifies none of them.
- **Role:** implementation
- **Date and time:** 2026-12-11, about 11:40–12:50 IST (+05:30)
- **Authorization:** the operator approved Level 4 on 2026-12-11, with these conditions:
  - use `.venv_ml`;
  - no network requests;
  - the 2025 rows stay sealed until step 6.
- **Resulting status:** **DONE — REVIEW PENDING.**
  - The 2025 test was scored **once**. No model file was saved.

### Timeline (the order is the evidence)
| Time (IST) | Event | Commit / evidence |
|---|---|---|
| 11:44:47 | Selection rule and one-shot protocol committed, **before any Level 4 tuning** | `708a366` |
| 11:52–12:30 | Nested CV, 45 result files, about 42 min of compute | `logs/level4/cv_run.log` |
| ~12:31 | Rule applied → `reports/level4_selection.json`; explainability run on 2022–2024 only | |
| 12:34:00 | Code, selection and pre-test report committed | `ebf96af` |
| 12:34:06–12:34:41 | **Single 2025 scoring** | `logs/level4/test_scored.json`: head `ebf96af…`, `selection_sha256` `79df1214…8e38` = the committed file |
| after | Conclusion written; report regenerated from the saved results; nothing in the model, rule, features or metrics changed | |

**Second-scoring attempt.** A later attempt to re-run `test`, only to show that the guard refuses a second scoring, was blocked by the session's permission system before it ran. No second scoring took place. The refusal is covered by unit tests instead.

## 2. Results (full tables in `reports/level4_results.md`)

### 2.1 Selection (rule applied literally)
| Dataset | Chosen | Dev mean outer macro-F1 | Pooled Critical hits | State-majority dev macro-F1 |
|---|---|---:|---:|---:|
| GWL_ONLY | **NO_MODEL_SELECTED**: every candidate has 0 pooled Critical hits | best 0.3720 | 0 | 0.410 |
| PRIMARY | `random_forest\|oversample\|ordinal` | 0.4045 ± 0.068 | 1 of 10 | 0.494 |
| MANUAL_GE2 | `hist_gradient_boosting\|none\|ordinal` | 0.4028 ± 0.037 | 1 of 19 | 0.466 |

### 2.2 The one 2025 test (macro-F1 / balanced accuracy)
| Dataset (test rows; fit rows) | Majority | State-majority | **Persistence** | Selected model |
|---|---|---|---|---|
| GWL_ONLY (362; 326) | 0.2052 / 0.2500 | 0.4134 / 0.4365 | **0.8674 / 0.8575** | — |
| PRIMARY (52; 81) | 0.1867 / 0.2500 | 0.4693 / 0.5000 | **0.8250 / 0.8250** | 0.2981 / 0.2700 |
| MANUAL_GE2 (64; 181) | 0.1923 / 0.2500 | 0.4661 / 0.5000 | **0.8607 / 0.8542** | 0.5583 / 0.5667 |

- **Persistence** (the publication-gated prior, available for every 2025 row) is the best method in every dataset, by 0.30–0.53 macro-F1.
- **MANUAL_GE2 model:** beats state-majority by +0.0922 macro-F1 (64 rows, 4 Critical, 1 recovered).
- **PRIMARY model:** below state-majority (−0.1712), with 0/2 Critical recovered.
- **Per class and per state:** in the report.
- **Honest conclusion:** `reports/level4_conclusion.md`, embedded in the results.

### 2.3 Development findings
- **Tuning:** best mean outer macro-F1 is 0.3720 / 0.4336 / 0.4247, against 0.372 / 0.373 / 0.421 in Level 3. The PRIMARY gain is inside its fold std (± 0.157).
- **State-majority:** no candidate beats it in any dataset, in either the 4-class or the binary framing.
- **Imbalance:** no strategy recovers Critical. Pooled Critical hits are 0–2 for all 36 candidate results.
- **Ordinal framing:** ranks first in GWL_ONLY and MANUAL_GE2.
- **State proxy:**
  - the state can be predicted from the features (balanced accuracy 0.633–0.745);
  - out-of-fold predictions agree with state-majority on 60–85 % of rows;
  - the top MANUAL_GE2 importance is the Manual station count, which is monitoring density, not hydrology.

## 3. What was built
- **`model3_classification/src/h12_level4.py`:** commands `cv`, `select`, `explain`, `test`, `report`.
  - `RandomOverSampleClassifier`: oversamples only the rows passed to `fit`, and is tested never to touch prediction or validation rows. imbalanced-learn was **not** installed (no network).
  - `OrdinalClassifier`: cumulative binary models with monotone P(y > k).
  - Nested CV:
    - outer = the Level 3 folds;
    - inner = 3 district-grouped folds (`grouped_folds`), overlap-checked;
    - `RandomizedSearchCV` with 30 settings, `f1_macro`, seed 20261204, 6 workers.
  - **Grids:**
    - random forest: n_estimators {100, 300}, max_depth {None, 3, 5, 8, 12}, min_samples_leaf {1, 2, 4, 8}, max_features {sqrt, 0.5, 1.0};
    - gradient boosting: learning_rate {0.03, 0.05, 0.1, 0.2}, max_depth {None, 2, 3, 5}, max_leaf_nodes {7, 15, 31}, min_samples_leaf {5, 10, 20, 40}, l2 {0, 0.1, 1}, max_iter {100, 200, 400}.
  - **The 2025 guard (`unseal_problems`)** requires three things:
    - the rule and the selection are committed;
    - both are unchanged against `HEAD`;
    - no marker exists.
    - The marker is written *before* any 2025 row is read, so even a crash cannot allow a second scoring.
  - Test baselines are fitted on the fit rows (`fit_eligible_when_heldout_2025`).
- **`model3_classification/src/h12_level4_report.py`:** builds the report, `level4_cv_summary.json` and the 23 figures from the saved results only.
- **`model3_classification/src/h12_level3.py`:**
  - keeps `fit_eligible_when_heldout_2025`;
  - its seal docstring and report wording are corrected (Level 3 verification item 6);
  - its outputs are unchanged (the re-run metrics and out-of-fold files are byte-identical).
- **Level 3 errata E13-1 to E13-4:** corrected in `reports/level3_conclusion.md` (results regenerated) and `docs/handoffs/LEVEL3_BASELINES.md`.
- **Feature set v2:** **skipped.** No approved entry exists in `config/step4_h12_operator_decisions.json`; only S4-D3, dictionary v1, is approved.

## 4. Files
| Path | SHA-256 | Tracked |
|---|---|---|
| `model3_classification/src/h12_level4.py` | `e414356a…96c6` | yes |
| `model3_classification/src/h12_level4_report.py` | `cd774fe7…d783` | yes |
| `model3_classification/tests/test_h12_level4.py` (13 tests) | `16410e7f…8955` | yes |
| `reports/level4_selection_rule.md` | `7fa56c1c…61de` | yes (`708a366`) |
| `reports/level4_selection.json` | `79df1214…8e38` | yes (`ebf96af`) |
| `reports/level4_test2025.json` | `0a448296…fe7b` | yes |
| `reports/level4_results.md` | `3282ecef…c6d2` | yes |
| `reports/level4_cv_summary.json` | `7d3753c9…c597` | yes |
| `reports/level4_conclusion.md` | `7e5e459a…0626` | yes |
| `reports/figures/level4/*.png` (23) | — | yes |
| `data/processed/h12_level4/test2025_predictions_*.csv` | `00af6af5…`, `b0d7d1eb…`, `be215916…` | no (data) |
| `logs/level4/cv/*.json` (45), `explain.json`, `test_scored.json`, run logs | — | no |

**Also modified:**
- `model3_classification/src/h12_level3.py`;
- `model3_classification/tests/test_h12_level3.py` (fixture column);
- `reports/level3_conclusion.md`, `reports/level3_results.md`, `reports/level3_summary.json`;
- `docs/handoffs/LEVEL3_BASELINES.md`.

No file was removed.

## 5. Tests performed and actual results
All runs used the network guard. Logs are in `logs/level4/`.

| Suite | Result |
|---|---|
| `model3_classification/tests` (.venv_ml) | **Ran 26, OK** (13 Level 3 + 13 Level 4) |
| `model3_classification/tests` (.venv) | Ran 26, OK (15 skipped: need scikit-learn) |
| `offline_followup/tests` | **Ran 162, OK** |

**The Level 4 tests cover:**
- oversampling only inside fit, and validation folds never resampled;
- ordinal probabilities summing to 1, with constant thresholds;
- grid prefixes matching real parameters;
- the selection rule: eligibility, no-model case, tie-breaks, refusal on a missing candidate;
- the unseal guard: uncommitted, already scored, and no read when refused;
- CV and baselines refusing 2025 rows;
- binary scoring.

**Known failures not re-run here** (unchanged since Level 3):
- `verify_m0` and three `test_m0_foundation` tests fail on `.venv_ml`. They need the one-line exemption in the remediation-owned `tools/verify_m0.py`.
- The `$RKM3CNG` M1 error.

## 6. Blockers and open items
1. **The 2025 rows are now used.** Every later 2025 number is post hoc. A future untouched test needs new data (a later assessment year or other states).
2. **`verify_m0` / `.venv_ml` exemption:** for the remediation owner or the operator (Level 3 verification, item 1).
3. **Network-approval note for the Level 3 PyPI install** (Level 3 verification, item 5). The operator should confirm in writing.
4. **Small test sets and Critical support:** 2 and 4 Critical rows in the 2025 tests. No Critical claim is possible.
5. **Carried forward:**
   - Level 1 §J;
   - the upstream Step 4 verification;
   - the `$RKM3CNG` copy;
   - the uncommitted ADR-0018 remediation (untouched by this session).

## 7. Next recommended action
1. A fresh session verifies Level 4. It should check:
   - the timeline: the rule commit precedes all files in `logs/level4/cv`, and the selection commit precedes the marker;
   - that the CV and selection reproduce (re-run `cv` into an empty `logs/level4/cv` copy in scratch);
   - the 2025 scores, from the saved predictions only. It must not re-run `test`.
2. The operator decides the next target. The honest reference model is now persistence. A useful next question is whether environmental features predict *changes* relative to the last published category.

## 8. Changes requiring independent review
- All of `h12_level4.py`, especially the oversampler, the ordinal wrapper, the guard and the selection code.
- The report text and conclusion, checked against `level4_test2025.json` and `level4_cv_summary.json`.
