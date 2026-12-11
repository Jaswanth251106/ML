# Handoff Report — Level 7D: v2 models with prior_published_category

## 1. Summary
- **Milestone ID:** Level 7D (training phase, ADR-0019 v2 models).
- **Responsible session:** Claude Code implementation session.
- **Role:** implementation.
- **Date and time:** 2026-12-11, IST (+05:30). Runs between 14:02 and 14:41 UTC.
- **Resulting status:** **REVIEW PENDING.** Independent verification and the operator's decision are needed.
- **Commits:** two, both of the selection rule only, as step 1 authorizes. Nothing was pushed. All code, results and this report are uncommitted.
  - `f163fb3`: the rule.
  - `e9ba3d4`: the rule re-pinned before any training. See §3.
- **Bottom line:** no v2 model is better than persistence.
  - The rule selected `random_forest|two_stage|none`. Its development margin over persistence is +0.0016 macro-F1, against a fold sd of about 0.09. That is a tie.
  - On 2025 (previously seen once) its predictions are identical to persistence's.
  - The 2024 backtest cannot test any model that uses the prior: its only fit year, 2022, has no prior.
  - The backtest also exposed a defect in the two-stage fallback (§5).

## 2. What was run (all `.venv_ml`, no network: the netguard sitecustomize was on PYTHONPATH)

| Step | Command | Output |
|---|---|---|
| Rule (step 1) | written, hash-pinned, committed before any training | `reports/level7_selection_rule.md` |
| Nested CV, 12 candidates + 3 baselines | `python -m level7d_model.model_v2 cv` | `logs/level7d/cv/*.json`, `logs/level7d/cv.log` |
| Selection by code | `... select` | `reports/level7_selection.json` |
| Supplements (development) | `... supplement` | `logs/level7d/supplement/*.json` |
| One-shot held-out | `... backtest` | `logs/level7d/backtest_results.json`; start marker `logs/level7d/backtest_started.json` |
| Report | `... report` | `reports/level7_results.md` |

**Data:**
- Level 7C table `GWL_IMD_PRIMARY` (sha256 `ec566ff2…`), MP/OD/RJ.
- Development: 803 rows, 2022–2024.
- 28 predictors. The IMD columns are not among them (ADR-0019 D3), so this one analysis covers both the GWL+IMD primary and the GWL-only sensitivity tables. Their predictor sets are identical.
- Kerala is reported separately: Level 8A is committed (`aebca4d`) but has no verification or approval record.

## 3. Rule and guard
- **Design:** the brief's evaluation design.
  - Selection: nested CV, outer 5 folds grouped by `district_lgd_code`, inner 3 grouped folds, `RandomizedSearchCV` with 30 settings.
  - Primary metric: mean outer macro-F1.
  - Eligible only if it **beats persistence**. The best eligible candidate wins.
  - Critical recall is reported only when the evaluation set has 10 or more Critical rows.
- **Note on authority:** this design differs from ADR-0019 decision 4 (a rolling-origin backtest on 2023 and 2024). Level 7B did not approve it; it only reported that a 2023 backtest has 0 fit rows. The rule records the brief as the authority. **ADR-0019 still needs an amendment by its owner.**
- **Guard:** `cv`, `select` and `backtest` refuse to run unless:
  - the rule is committed in HEAD and identical to the working copy;
  - the rule pins the current code hash (`81ccf0ed…`, over `model_v2.py` and the reused Level 3/4, metrics and splits code) and the 7C table hash.
- `backtest` writes a start marker first and refuses if the marker or its results exist.
- **Amendment before training:** the first commit's guard decoded `git show` as cp1252, so it could never match the UTF-8 rule.
  - The fix was `encoding="utf-8"`. It changed the code hash, which was re-pinned in `e9ba3d4`. The rule file records this.
  - No model had been trained at that point; the CV started at 14:02 UTC, after `e9ba3d4`.
- `report_v2.py` is not hashed. It only formats saved results.

## 4. Results (full tables, per year, state and class, in `reports/level7_results.md`)

**Development (nested CV, 2022–2024, MP/OD/RJ, 803 rows), mean outer macro-F1:**

| Model | Mean outer macro-F1 |
|---|---:|
| persistence | 0.845 (sd 0.091) |
| state-majority | 0.410 |
| majority | 0.213 |
| **RF two-stage, no weights (selected)** | **0.847** (sd 0.097) |
| HGB two-stage, no weights | 0.836 |
| RF ordinal, balanced | 0.799 |
| other candidates | 0.69–0.80 |

- Only the selected candidate beats persistence, by 0.0016.
- **Pooled, selected vs persistence:**
  - macro-F1 0.853 vs 0.844; accuracy 0.961 vs 0.948;
  - Critical recall 0.571 vs 0.571 (support 14);
  - Over-Exploited recall 0.953 vs 0.805.
- **The gain sits entirely in rows without a prior:**
  - 2022: 0.433 vs 0.223;
  - Rajasthan: 0.675 vs 0.510.
  - Madhya Pradesh is worse: 0.939 vs 0.980.
- **Change detection** (rows with a prior: 651, of which 13 changed): the selected model predicted 3 changes, 0 correct. Persistence predicts none by construction.

**Held-out (one-shot run):**

| Year | Fit rows | Test rows | Persistence macro-F1 / accuracy | Selected model | Best non-two-stage model |
|---|---|---|---|---|---|
| 2024 backtest | 146 (2022 only; every prior MISSING) | 477 (Critical 10) | 0.920 / 0.981; Critical recall 0.70 | 0.001 / 0.002 (defect, §5) | 0.448 / 0.822 (HGB nominal, balanced) |
| 2025, previously seen once | 326 (2022 + 2023) | 362 (Critical 8, so Critical recall n<10) | 0.867 / 0.970 | 0.867 / 0.970, identical predictions, 0 changes predicted | HGB two-stage, no weights: 0.862 |

**Supplements** (focus = the selected candidate):

| Supplement | Development mean outer macro-F1 | 2025 |
|---|---:|---|
| Rainfall, full window | 0.853 | equal to persistence |
| Rainfall, ending 31 Dec T-2 | 0.856 | equal to persistence |
| With Kerala (4 states, 1,013 development rows) | 0.870 (persistence 0.846) | Kerala 87 rows: model = persistence, 0.984 / 0.989 |

- In the 2024 backtest both rainfall variants inherit the defect.
- IMD publication dates are not evidenced (ADR-0019 D3).

## 5. Defects and limits found (reported, not fixed: the rule forbids changes after results)
1. **Two-stage fallback.** `TwoStageClassifier.fit` sets stage 1 to a constant 1.0 ("always CHANGE") when no fit row has a prior.
   - It should fall back to stage 2 alone, or to "no change".
   - In the 2024 backtest every fit row lacks a prior. All four two-stage models therefore never predicted the prior and scored about 0.
   - The unit tests did not cover a fit set with no priors.
   - A corrected rerun would be **post hoc** and must be labelled so. It also cannot change the conclusion: with no prior in training, any model is limited to about the state-majority level on 2024.
2. **The design of the 2024 backtest cannot test prior-based models.**
   - Under the approved dates only the 2022 rows are posted by C(2024), and they have no prior (the 2020 labels were posted 2022-01-31, after C(2022)).
   - A meaningful temporal check of a prior-based model needs training rows that have priors. The earliest such case is 2025, which is not untouched.
3. **Rare changes.** 13 in development, 8 in 2024, 11 in 2025. Too few to learn change detection.
4. **2024 is not independent of development.** 2024 rows are in the development folds.
5. **Small supports.** Critical: 14 in development, 10 in 2024 (Critical recall reportable there), 8 in 2025 (not reportable). Odisha has no Critical rows.

## 6. Tests (actual results)

| Test | Command | Result |
|---|---|---|
| Level 7D synthetic tests (11) | `.venv_ml\Scripts\python.exe -m unittest discover -s level7d_model/tests -t .` | **PASS** (11/11) |
| Guard after the commit | `model_v2.rule_problems()` | `[]` |

**The tests cover:**
- the change metrics;
- the persistence and state-majority baselines;
- the two-stage invariants: the prior is kept when no change is predicted and never returned when a change is predicted;
- that all 12 candidates fit;
- a nested-CV smoke run and its refusal of 2025;
- `load_rows` refusing 2025;
- the selection rule: best candidate beating persistence, NO_MODEL_SELECTED, and a tie with persistence not counting as beating it;
- the guard refusing without a committed rule, and the backtest refusing when results exist.

## 7. Files

| Path | State |
|---|---|
| `reports/level7_selection_rule.md` | committed (`f163fb3`, `e9ba3d4`) |
| `level7d_model/__init__.py`, `model_v2.py` (pinned), `report_v2.py`, `tests/` | new, uncommitted |
| `reports/level7_selection.json`, `reports/level7_results.md` | new, uncommitted |
| `docs/handoffs/LEVEL7D_MODEL_V2.md` | this report |
| `logs/level7d/…` | git-ignored results |

No dependencies were added.

## 8. Open decisions for the operator
1. **Accept the conclusion:** persistence remains the reference. No v2 model should be packaged.
2. **Whether to authorize a post-hoc, labelled rerun** of the two-stage models with a corrected fallback. Expected value is low (§5.2).
3. **Amend ADR-0019 decision 4** to match the design used, and decide what a valid temporal check for prior-based models should be.
4. **Rule on ADR-0019 D3** (IMD publication dates). Rainfall showed no measurable gain either way.
5. **Approve Level 8A** before Kerala joins the main rows.
6. **Commit authorization** for the Level 7C and 7D code and reports.
