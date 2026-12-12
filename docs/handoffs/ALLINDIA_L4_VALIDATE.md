# Handoff Report — ALL-INDIA Level 4: Improve, validate and test once

- **Session:** Claude Code implementation session, 2026-12-12. Status: **REVIEW PENDING**. Next: the separate M11
  independent validation session (ADR-0013). Nothing here is COMPLETED.
- **Authorization:** operator brief "I approve Level 4"; `.venv_ml`; no network.
- **Preconditions:** ALL-INDIA Level 3 (commit `d062ca5`) is itself REVIEW PENDING. No Level 2 verification report
  file exists (see the Level 3 handoff).

## 1. Summary

| Tier | Selected by the rule | Nested-CV macro-F1 (2022–2024) | One-shot 2025 test, SEALED |
|---|---|---|---|
| A | `rf\|none` (beat persistence 0.685) | 0.713 ± 0.047 | **0.630, against persistence 0.798** |
| B | persistence (all methods tie, 0.899) | 0.899 | 1.000 (270 Safe + 1 Semi-Critical; uninformative) |

The Tier A model passed the pre-committed rule, then failed the one-shot test. The cause is in §3. **Persistence
remains the best 2025 predictor** in this project. Full report: `reports/allindia_l4_results.md` (§ Conclusion).

## 2. What was done (brief items)

1. **Rule first.**
   - `reports/allindia_l4_selection_rule.md` was committed in `91ccbd8` and pushed before any tuning. It pins the
     code hash `d7efde21…` and the TIER_A and TIER_B hashes.
   - `allindia_l4.run.rule_problems` refuses every command unless the rule is committed, unchanged and pins both.
   - `cv` refuses once a selection exists. `select` never overwrites. `test` writes
     `logs/allindia_l4/test_started.json` first and refuses if that marker or the results exist.
2. **Nested CV** grouped by `district_lgd_code`:
   - outer 5, inner 3; 2022–2024; tiers separately;
   - candidates: RF and HGB (the two best Level 3 families) × {class weights, none, oversampling};
   - ≤ 30 settings each, from the Level 7D grids.
   - Oversampling is `allindia_l4.run.Oversampled`. imbalanced-learn is not installed, and no network install was
     made. It resamples inside `fit` only, so it touches training folds only.
   - Time: Tier A ~48 min, Tier B ~3 min.
3. **Calibration of the change risk** (1 − P(prior)):
   - fitted on the inner out-of-fold scores of the tuned setting: isotonic with ≥ 50 changes, else sigmoid, else none;
   - applied to the outer fold;
   - Brier raw and calibrated in the CV table; reliability plot `reports/figures/allindia_l4/tier_a_reliability.png`.
4. **Explainability** (`reports/allindia_l4_explain.json`, development rows only):
   - permutation importance over the outer folds, refit with each fold's tuned setting (figure);
   - confusion matrices per tier (in the report) and per state (`reports/allindia_l4_confusion.csv`);
   - the 20 worst out-of-fold errors;
   - the state-prediction check: Tier A balanced accuracy 0.63 (chance 0.07); Tier B 0.49 (chance 0.09).
5. **Selection by code:** `reports/allindia_l4_selection.json`.
6. **One-shot test:**
   - Fit rows: 2022–2024 rows with `label_availability` ≤ 31 Mar 2024. Tier A 2,775 (2022: 2,231; 2023: 544),
     Tier B 79.
   - Tier A `rf|none` was re-tuned with 3 inner grouped folds.
   - 2,240 Tier A and 271 Tier B 2025 rows were read and scored **once**: SEALED rows as the test, MP/OD/RJ (546 rows)
     separately as "seen once".
   - Baselines were scored beside it. Results: `reports/allindia_l4_test_results.json`; per state and per class in
     `reports/allindia_l4_metrics.csv` (stage = test).
7. Report, this handoff, commit and push.

## 3. Findings that matter

- **The CV win was a 2022 effect.** Pooled out-of-fold macro-F1 for rf|none against persistence:
  - 2022: 0.379 vs 0.210 (no prior exists);
  - 2023: 0.756 vs 0.751;
  - 2024: 0.868 vs 0.871.
- **Fit-set shift in the test.** The C(2025) availability rule leaves only 509 of 2,775 fit rows with a four-class
  prior; every 2025 row has one. The prior is by far the strongest input (permutation importance 0.42). So the refit
  model under-used it.
  - **Sealed results:** rf|none Critical recall 0.164 against 0.590 for persistence; macro-F1 0.630 against 0.798.
  - This is a protocol consequence. The rule, written before tuning, did not foresee it.
- **The SoE-trend rule equals persistence on every row, in development and on the test.**
- **Calibration did not help.** Brier 0.055 raw and 0.055 calibrated; sparse high-risk bins.
- **Tier B carries no four-class information:** 557 + 2 development rows, 270 + 1 test rows.
- **Kerala 2025 counts in SEALED** as the rule says, although Level 7D had scored it once.

## 4. Do not

- **Do not re-run `test`.** The marker blocks it.
- **Do not treat the hybrid "persistence + model when no prior" as validated.** It was never tested on 2025, and the
  sealed 2025 rows are now used.

## 5. Files

- **Created:**
  - `allindia_l4/__init__.py`, `run.py`, `report.py`;
  - `allindia_l4/tests/__init__.py`, `allindia_l4/tests/test_level4.py`;
  - `reports/allindia_l4_selection_rule.md`, `allindia_l4_selection.json`, `allindia_l4_explain.json`,
    `allindia_l4_test_results.json`, `allindia_l4_results.md`, `allindia_l4_metrics.csv`,
    `allindia_l4_confusion.csv`;
  - `reports/figures/allindia_l4/*.png`;
  - this handoff.
- **Logs (git-ignored):** `logs/allindia_l4/` (per-candidate CV JSON with out-of-fold predictions, the test marker),
  `logs/allindia_l4_cv_log.txt`.

## 6. Tests (actual results)

```
.venv_ml\Scripts\python.exe -B -m unittest discover -s allindia_l4/tests -t .   # Ran 6, OK
```

The tests cover:
- the oversampler (balances classes, keeps every row);
- the calibrator choice and the Brier score;
- the selection rule (a tie keeps persistence; the model must beat both baselines; ties break on PR-AUC, then the
  fixed order);
- the 2025 read refused without the test marker;
- the rule guard refusing an unpinned hash.

Before the rule was pinned, a smoke run (2 settings) of every candidate on Tier B and a Tier A subsample completed
without errors.

`tools/tests` and `verify_m0` were not re-run; their two known failures come from `.venv_graphify`.

## 7. Next recommended action

The operator starts the **separate M11 independent validation session**. It should check:
- the rule commit precedes the CV logs (`91ccbd8`, pushed before the CV started);
- the hashes, and that 2025 rows were read only by `test`;
- the fit-set shift explanation.
