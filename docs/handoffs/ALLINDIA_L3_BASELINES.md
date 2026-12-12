# Handoff Report — ALL-INDIA Level 3: Baselines and first models

- **Session:** Claude Code implementation session, 2026-12-12. Status: **REVIEW PENDING** (independent verification,
  ADR-0013). Nothing here is COMPLETED.
- **Authorization:** operator brief "I approve Level 3 training". `.venv_ml` (scikit-learn 1.10.0); no network.
- **Level 2 verification:** the operator stated on 2026-12-12 that Level 2 verification was complete. **No
  verification report file was found** in the repository (docs/milestone_reports, the whole tree, main and
  origin/main). The session proceeded on the operator's word, after asking. This is recorded in
  `config/m9_training_approval.json` → `allindia_level3.level2_verification`.

## 1. Summary

**No model beats persistence.** Tier A, 5-fold district-grouped CV, 2022–2024 rows:

| Method | Macro-F1 |
|---|---|
| Persistence | 0.685 ± 0.045 |
| rf_direct (best model) | 0.661 ± 0.010 |
| hgb_direct | 0.651 |
| hgb_soe_regressor | 0.638 |
| change_model | 0.615 |

- **2022 is the exception.** It has no available prior, so persistence falls back to the training majority. There
  rf_direct reaches 0.451 against 0.210.
- **The SoE-trend rule equals persistence on every development row.** No development row has two published SoE values
  (SoE starts in 2023).
- **Tier B is 557 Safe + 2 Semi-Critical,** so it cannot be evaluated as four classes.
- **On TRANSITIONS (labels only),** persistence reaches 0.827 and the change model 0.550.

Full conclusion: `reports/allindia_l3_results.md` § Conclusion.

## 2. What was done (brief items)

1. **Seal.**
   - `allindia_l3.run.read_dev` reads each record's year field first. A record outside 2022–2024 is dropped before any
     other field is accessed. This covers SEALED 2025 and MP/OD/RJ 2025. The own-SoE join from `corrected_labels.csv`
     follows the same rule.
   - `assert_development` refuses any non-development row in every fold's train and test sets (year, `holdout_status`,
     `next_holdout_status`).
   - Tests: `allindia_l3/tests/test_level3.py::SealTests`, on synthetic data and on the real tables. Dropped at load:
     Tier A 2,289, Tier B 271, TRANSITIONS 7,170. TRANSITIONS also drops pairs whose next year is 2020, because only
     next years 2022–2024 are development years.
   - **Approval config:** `config/m9_training_approval.json` now lists TIER_A, TIER_B and TRANSITIONS under
     `datasets`, each with its SHA-256, checked against the Level 2 manifest. A new `allindia_level3` block was added.
     The loader calls the house gate `h12_level3.check_approval`.
2. **Baselines:**
   - majority and state-majority (from the training fold);
   - persistence (training majority when there is no four-class prior), as in Level 3;
   - SOE_TREND_RULE: prior SoE + change / (A* − A**) × (T − A*), cut at 70/90/100, with persistence when SoE is
     missing. A** comes from LGD-linked TRANSITIONS pairs.
3. **Models** are sklearn Pipelines. Preprocessing is a median imputer with missing indicators for numeric columns and
   one-hot for `prior_published_category` and `state_categorical`. Seed is 20261212; there is no hyperparameter
   search.
   - (a) `hgb_direct` and `rf_direct` (300 trees, min leaf 2), both with balanced class weights.
   - (b) `hgb_soe_regressor`, fitted on training rows with a published own SoE (≥ 30 rows, else NOT_FITTED) and cut
     at 70/90/100.
   - (c) `change_model` = Level 7D `TwoStageClassifier`:
     - change yes/no relative to the prior, returning the prior when no change is predicted;
     - stage 2 alone when there is no prior;
     - plus a direction stage (better/worse, fitted on changed rows). A predicted change takes stage 2's most probable
       class on that side.
4. **Evaluation:** Tier A and Tier B separately, 2022–2024 rows, Saline excluded. 5-fold district-grouped CV
   (`level7d_model.model_v2.grouped`, which checks there is no district overlap) and leave-one-state-out. The change
   model (+ baselines) was also trained on TRANSITIONS, with only `prior_category`, `prior_soe_pct`, `years_between`
   and `state` as inputs; it is reported separately.
5. **Metrics:** every metric the brief asked for, per fold, as mean and sd over folds, and pooled out-of-fold per
   state and per year. Near-boundary macro-F1 is undefined (n = 0) for the tiers because no development row has a
   prior SoE.
6. **Outputs:**
   - `reports/allindia_l3_results.md`: one table per tier plus TRANSITIONS, verdicts by code, and the written
     conclusion;
   - `reports/allindia_l3_metrics.csv` (long format);
   - `reports/figures/allindia_l3/*.png`;
   - out-of-fold predictions and `run_info.json` in `data/processed/allindia/level3_20261212/` (git-ignored; never
     overwritten).

## 3. Problems found and fixed during the run

- **`change_metrics` crashed** on a slice with no four-class prior: an empty numpy array is float, and `&` refuses
  it. Fixed with `dtype=bool`. Test: `MetricTests`.
- **`ChangeModel.predict` silently truncated "Over-Exploited" to "Over-Exploite".** It copied a fixed-width
  numpy string array (U13) and then assigned a 14-character class into it. Fixed with `astype(object)`. The test
  `test_direction_never_truncates_class_names` failed on the old code and passes now.
- The two failed runs left only a `.__building__` folder, which was deleted before each re-run. No result was
  published from them.

## 4. Caveats for the reviewer

- **No tuning.** Fixed hyperparameters, balanced class weights, change threshold 0.5. The change model over-predicts
  change, especially on TRANSITIONS.
- **The conclusion section was written by hand** after the run and appended to the generated report. A re-run would
  regenerate the report without it.
- **Kerala:** its 2022–2024 rows are in Tier A, and its 2025 rows are SEALED, as in Level 2.
- **TRANSITIONS includes NAME_MATCH_UNVERIFIED pairs** (no LGD identity).

## 5. Files

- **Created:**
  - `allindia_l3/__init__.py`, `allindia_l3/run.py`;
  - `allindia_l3/tests/__init__.py`, `allindia_l3/tests/test_level3.py`;
  - `reports/allindia_l3_results.md`, `reports/allindia_l3_metrics.csv`, `reports/figures/allindia_l3/` (3 PNGs);
  - this handoff.
- **Modified:** `config/m9_training_approval.json`: 3 datasets and the `allindia_level3` block added. The existing
  entries are unchanged.
- **Data / logs (git-ignored):** `data/processed/allindia/level3_20261212/`, `logs/allindia_l3/run_log.txt`.

## 6. Commands and tests (actual results)

```
.venv_ml\Scripts\python.exe -B -m allindia_l3.run                                # 3rd run exit 0 (~8 min)
.venv_ml\Scripts\python.exe -B -m unittest discover -s allindia_l3/tests -t .    # Ran 6, OK
.venv_ml\Scripts\python.exe -B -m unittest discover -s allindia_l2/tests -t .    # OK
```

`tools/tests` and `verify_m0` were not re-run this level. Their two known failures from Level 2 come from
`.venv_graphify` (operator decision pending).

## 7. Next recommended action

A fresh verification session reviews this handoff and the seal. It should also write the missing Level 2
verification report, or confirm where it is.

For Level 4, the evidence points to a hybrid: persistence when a prior exists, a model when it does not. Also worth
trying: tuning the change threshold, and an SoE trend once two SoE vintages are available (2025 is sealed).
None of this has been started.
