# Verification Report — ALL-INDIA Level 4: Improve, validate and test once

## 1. Summary

- **Milestone:** ALL-INDIA Level 4 (handoff `docs/handoffs/ALLINDIA_L4_VALIDATE.md`; rule commit `91ccbd8`,
  results commit `2f1515d`).
- **Session:** separate Claude Code verification session (ADR-0013). I did not write this work. I worked
  read-only. **I did not re-run `cv`, `select`, `explain` or `test`**: the guards forbid it, and re-running would
  re-use the spent 2025 test.
- **Date:** 2026-12-12 (IST, UTC+05:30).
- **Verdict: CONDITIONAL PASS.**
  - The protocol was followed in code. The rule came first, the hashes are pinned, the CV is district-grouped with
    no overlap, the selection was made by the rule, and the 2025 rows were read only by `test`.
  - Every number I could recompute matches its source file.
  - Two conditions:
    - **T8**: the sealed 2025 label summaries were published in Level 2 before the rule (see the L2 verification
      report, V11), so the test was not fully blind.
    - **T10**: the selected model's own 2025 predictions were not saved, so its test numbers can only be checked
      for internal consistency.
- **Headline finding confirmed:** persistence (macro-F1 0.798 on 1,694 SEALED Tier A rows) beats the selected
  rf|none (0.630). The fit-set shift explanation holds.
- **Resulting status:** stays **REVIEW PENDING** until the operator decides on T8.

## 2. Checks

| # | Check | Result | Evidence |
|---|---|---|---|
| T1 | L4 unit tests | **PASS** | `allindia_l4/tests`: Ran 6, OK. The handoff did not run `tools/tests` or `verify_m0`. I ran them: 3 failures and FAIL, all outside L4 (see L2 report V2) |
| T2 | Code and table pins | **PASS** | `python -m allindia_l4.run hash` gives code `d7efde21…cb7e`, TIER_A `06aa94e2…09ff`, TIER_B `e18aefd2…4024`, exactly as pinned in `reports/allindia_l4_selection_rule.md`. All 12 CV logs, `selection.json`, `test_started.json` and `test_results.json` carry `d7efde21` |
| T3 | Rule committed before tuning | **PASS** | `91ccbd8` committed 15:26:37 IST and pushed 15:26:46 (`git reflog origin/main`). The first CV file (`TIER_A/baselines.json`) is at 15:26:48. The last CV file is at 16:17:19, then the selection at 16:17:30, explain at 16:18:54, the test marker at 16:19:02 and the test results at 16:19:39 |
| T4 | Network use (none approved) | **PASS** | No network code. No package install: imbalanced-learn is absent, and the in-house `Oversampled` is used instead |
| T5 | Raw data and checkpoints unchanged | **PASS** | L4 reads only the L2 tables (hashes equal the pins) and the L2 inputs (all 1,024 re-hashed unchanged, L2 report V5). L4 writes only `reports/` and `logs/` |
| T6 | No forbidden input | **PASS** | The predictors are the 35 of the L2 manifest (L2 report V8). `own_soe`, the target-year SoE that L3 attaches, is not in the column list `L4.predictors()`, and L4 never uses it |
| T7 | No district in both train and test; tiers separate | **PASS** | I recomputed the folds with `grouped(rows, 5, seed=20261212)` and checked them against the logs: every OOF row's fold matches. **0 shared districts** in each of the 5 outer folds, and 0 in every inner 3-fold split, for both tiers. The OOF rows are exactly the 6,665 (A) and 559 (B) development rows. The tiers have separate logs, selection entries and test blocks |
| **T8** | **SEALED 2025 untouched until step 6** | **PASS in code, FAIL in blindness** | Code: `read_2025` refuses without the marker, and the marker is written after selection and explain. No OOF or explain row is from 2025 (the worst errors are 2022–2024). Only the selected candidate and the baselines were scored on 2025. But the Level 2 EDA and manifest had already published the sealed class counts per state and `A\|2025\|changed 147 / same 2077` before the rule was written (L2 report V11) |
| T9 | CV numbers match their source | **PASS** | For every tier × candidate, I recomputed the per-fold macro-F1 from the OOF predictions against the table labels. Means match `selection.json` to 1e-16, under the project's definition (`metrics.summary`: classes present in the truth). With sklearn's union-of-labels macro-F1, Tier B rf\|balanced and rf\|oversample would be 0.793 and 0.798 instead of 0.888 and 0.897, so that definition should be stated beside Tier B. Baselines match: A majority 0.210, state-majority 0.386, persistence = SoE rule = 0.685; B all 0.899. The SoE-trend rule differs from persistence on 0 OOF rows |
| T9b | Selection re-applied | **PASS** | Ranking A: rf\|none, hgb\|none, rf\|oversample, hgb\|balanced, hgb\|oversample, rf\|balanced, so **rf\|none** (0.7128 > 0.6845). Ranking B: rf\|none first, but it ties persistence at 0.899, so **persistence**. Both are identical to the file |
| T10 | 2025 test numbers match their source | **PARTIAL** | Recomputed from the tables: fit rows A 2,775 (2022: 2,231, 2023: 544) and B 79; 2025 rows A 2,240 = 1,694 SEALED + 546 seen once, B 271. The baselines' 2025 macro-F1, balanced accuracy and Critical recall all match (A SEALED: persistence 0.798 / 0.809 / 0.590; majority 0.211; state-majority 0.375. Seen once: persistence 0.904). The rf\|none block is internally consistent: macro-F1 0.630 equals the mean per-class F1, balanced accuracy 0.639 equals the mean recall, Critical recall 0.164 = 10/61, and the per-state n sum to 1,694. Its per-row predictions were not saved, so I could not recompute it without re-running the test, which is forbidden |
| T11 | Fit-set shift explanation | **PASS** | 509 of 2,775 fit rows (18 %) have a four-class prior, against 2,224 of 2,240 test rows (99 %). Pooled OOF by year, rf\|none against persistence: 2022 0.379 / 0.210, 2023 0.756 / 0.751, 2024 0.868 / 0.871, exactly as reported. Prior permutation importance 0.424 |
| T12 | Other claims | **PASS** | Brier for rf\|none: 0.0546 raw, 0.0552 calibrated, so calibration did not help (it is slightly worse); isotonic in all 5 folds. State check: A 0.630 (14 states, chance 0.071); B 0.486 (11 states, chance 0.091). Tier B SEALED is 270 Safe + 1 Semi-Critical. The reporting minimums are applied: seen-once Critical (12 rows) shows "n < 30", and change metrics there show "n < 50" |
| T13 | ADR-0020 §6–7 coverage | **PARTIAL** | Near-boundary metrics use 10 points, not the ADR's 5 (L2 report V12). On SEALED rows they are empty in any case, because no SEALED row has a prior SoE (prior SoE exists only for MP/OD). Leave-one-state-out exists in L3 only, not for the tuned L4 setting. That is acceptable, since it is "a check, not a selection criterion", but it is not reported for the selected model. Kerala 2025 (104 four-class rows) is inside SEALED although Level 7D scored it once. That follows the brief, but the operator still has to rule on it |

## 3. Fixes needed

1. **T8 (operator decision, required).** Record how the 2025 Tier A result is labelled. I recommend:
   - "one-shot, but sealed class and change counts were visible beforehand (ALL-INDIA L2 manifest/EDA)";
   - with Kerala's 104 rows marked as seen once in Level 7D.
   The conclusion "persistence beats rf|none" does not depend on the exposure, because any influence on the rule
   would have worked in the model's favour, and the model still lost. But the result must not be called a blind test. Prevent it next
   time with L2 fix 1. The next clean test is the frozen prospective one (ADR-0020 §6.4).
2. **T10.** In `allindia_l4/run.py` `cmd_test`, or in the next level's one-shot test, write the per-row
   predictions and change scores to `logs/…/test_predictions.csv.gz`, with their SHA-256 in the results JSON, so a
   verifier can recompute every test number. Do not re-run this L4 test to obtain them.
3. **T9.** In `reports/allindia_l4_results.md`, state that macro-F1 and balanced accuracy average only the classes
   present in the truth (`metrics.summary`). Tier B's 0.899 depends on that convention.
4. **T13.**
   - Apply the L2 near-boundary fix (5 points), or amend the ADR.
   - Report leave-one-state-out for the selected Tier A setting next to the CV, in the next modelling level.
   - Record the operator's Kerala 2025 ruling.

## 4. Commands executed

```text
.venv_ml\Scripts\python.exe -B -m unittest discover -s allindia_l4/tests -t .   -> Ran 6, OK
.venv_ml\Scripts\python.exe -B -m allindia_l4.run hash                          -> d7efde21… / 06aa94e2… / e18aefd2… (= pins)
.venv_ml\Scripts\python.exe -B -m unittest discover -s tools/tests -t .         -> Ran 141, FAILED (failures=3; see L2 report V2)
.venv\Scripts\python.exe tools\verify_m0.py                                    -> FAIL (.venv_graphify only)
.venv_ml\Scripts\python.exe -B <scratch>\verify_l2_l4.py   -> folds, district overlap, CV/OOF recompute, selection, test baselines
git log --format="%h %ci" ; git reflog show --date=iso origin/main ; ls -la --time-style=full-iso logs/allindia_l4 reports/allindia_l4_*
```

Not run, on purpose: `allindia_l4.run cv | select | explain | test`. Their guards refuse them, and `test` must
never be repeated.
