# Verification Report — ALL-INDIA Level 2: Build the all-India dataset

## 1. Summary

- **Milestone:** ALL-INDIA Level 2 (handoff `docs/handoffs/ALLINDIA_L2_DATASET.md`, commit `b3e8d0c`).
- **Session:** separate Claude Code verification session (ADR-0013). I did not write this work. I worked read-only;
  the only file I created in the repository is this report. Scratch scripts are outside the project.
- **Date:** 2026-12-12 (IST, UTC+05:30).
- **Verdict: FAIL on one check (V11), with two smaller deviations (V12, V13).** Everything else reproduces
  exactly: hashes, counts, priors, the forbidden-input gate, tier separation, polygon uniqueness and station
  assignment.
- **Resulting status:** stays **REVIEW PENDING** until the fixes in §4 are made, or the operator accepts them in
  writing.

## 2. Checks

| # | Check | Result | Evidence |
|---|---|---|---|
| V1 | L2 unit tests | **PASS** | `allindia_l2/tests`: Ran 8, OK |
| V2 | `tools/tests`, `verify_m0` | **FAIL (not caused by L2)** | `tools/tests`: Ran 141, 3 failures, 1 skipped. Two are the known `.venv_graphify` failures (`test_no_collected_data_in_project`, `test_verify_m0_reports_pass`). The third, `test_rainfall_and_et_run_concurrently_and_share_the_pacer`, failed under load and passed when re-run alone (1.05 s), so it is a timing flake. The handoff reported 2 failures. `verify_m0`: FAIL, only on the 106 `.venv_graphify` files |
| V3 | Full rebuild of the release | **NOT RUN** | Only about 790 MB of RAM was free, out of 16 GB, and other sessions' Python processes were running. The ~25 min NWDP/WRIS streaming build could have disturbed them. V4–V5 replace it |
| V4 | Outputs match the manifest | **PASS** | SHA-256 of all 6 release files and `unit_registry.csv` equal `manifest.json`. The TIER_A and TIER_B hashes equal the L4 pins |
| V5 | Raw data and inputs unchanged | **PASS** | I re-hashed all **1,024** files in `manifest.inputs_sha256`: 0 mismatches, 0 missing. These cover the crosswalk, the labels, the config, the zonal features, the polygons, the WRIS and NWDP partitions and the IMD releases. The code hashes in the manifest equal today's files. No file under `allindia_l2/`, `data/` or `config/` changed after `b3e8d0c`, except `config/m9_training_approval.json` (the L3 approval entries). I started a modification-time scan of `data/raw` and SQLite checkpoints and stopped it unfinished after more than 15 minutes. It would be weak evidence anyway, because other sessions' collectors may write there |
| V6 | Network use matched the approval (none) | **PASS** | There is no HTTP, socket or `urllib` code in `allindia_l2/` or in the modules it imports. Every input existed before L2 (V5). No new package |
| V7 | Counts in the handoff | **PASS** | All recomputed from the files: registry 34,095 (A 11,216 / B 916 / C 21,963); downgrades 8,945 to C (no certified polygon) and 888 to B in exactly the 10 listed states; TIER_A 9,098 / B 830 / C 17,203; TRANSITIONS 24,894; station QA 48,521 (WRIS 24,936 / 14,445 assigned; NWDP 23,585 / 8,864); dictionary 64 columns, 35 predictors; Tier B 827 Safe + 3 Semi-Critical; Tier A rows with a GWL depth 328 / 282 / 1,198 / 680; 457 Tier A prior SoE values (MP 248, OD 209), all T=2025; NWDP drops 313 / 306 / 5 / 18; 14 ambiguous name unit-years; 233 AP stations quarantined |
| V8 | No forbidden input | **PASS** | I screened the 35 manifest predictors with my own pattern list (`official`, `extraction`, `resource`, `recharge`, `future`, `stage`, `categor`, `label`, `soe`, `draft`, prior age/year/availability, station counts, `ms4`/`msl`, target/unit/district ids). Only the 4 ADR-0020 prior names and `state_categorical` match, and they are allowed. Every predictor has role FEATURE. No table column is outside the dictionary. `aquifer_type` and `mi_wells_per_km2` are empty in every row. The target-year SoE (`own_soe`) is not in the tables |
| V9 | Priors at the row's own cutoff | **PASS** | I recomputed the four prior fields and A* for all 27,131 tier rows from the crosswalk, the corrected labels and the `allindia` availability block, independently of `rules.prior_features`: **0 mismatches**, and 0 rows with a prior available after C(T) or with A* ≥ T. No 2017 label is used as a prior (its date is UNKNOWN). Priors by year match the handoff (none for 2022; 2020 for 2023; 2022 for 2024; 2022 or 2023 for 2025) |
| V10 | Tiers never pooled; one unit = one polygon | **PASS** | Separate files; 0 `row_id`s in two tiers; every row's tier equals its registry tier; 0 duplicate (state, T, poly_key) or (T, unit_key) in A/B; 0 empty `poly_key` in A/B |
| V10b | Station assignment (spot check) | **PASS** | An independent shapely point-in-polygon test (`.venv_geo`, seed 20261212) over all 2,779 certified polygons. 300 of 300 sampled ASSIGNED stations fall in exactly their assigned polygon and no other of that layer. 200 of 200 LOCATED_NO_CERTIFIED_UNIT stations fall in no certified unit of their filed state |
| V10c | GWL / IMD observation window | **PASS** | `v3.target_years_for`: 2020-03-31 → none, 2020-04-01 → 2022, 2023-03-31 → 2024, 2024-03-31 → 2025, 2024-04-01 → none. So GWL for T uses 1 Apr T-2 .. 31 Mar T-1 ≤ C(T). IMD uses water year T-2 and JJAS T-2. `assert_no_leakage` runs on every row |
| **V11** | **SEALED 2025 rows untouched** | **FAIL** | The flag itself is right: 5,826 rows outside MP/OD/RJ are SEALED, Kerala included (152 rows), as the brief says. But **summaries of the sealed labels were written and published before the L4 rule** (see below) |
| V12 | Near-boundary definition (ADR-0020 §7) | **FAIL (minor)** | `rules.NEAR_POINTS = 10.0`. ADR-0020 §7 says "at most 5 points". The handoff's 144 (A, 2025) and 1 (C, 2025) use 10 points. At 5 points they are **79** and **1**. L3 and L4 call the same `rules.near_boundary`, so their near-boundary metrics use 10 points too |
| V13 | Prior encoding (ADR-0020 §3, ADR-0019 D1) | **FAIL (minor)** | `prior_published_category = "Saline"` in 99 Tier A and 114 Tier C rows. The ADRs define the encoding as the four classes plus MISSING. This is not leakage: the prior is published and available ≤ C(T). But it is an undocumented fifth level, and the persistence baseline maps it to the majority class |

### V11 detail: sealed label summaries

- `data/processed/allindia/level2_20261212/manifest.json` → `checks`:
  - `class_state_year_tier` has 157 cells for 2025, for example `Critical|Uttar Pradesh|2025|A: 25`;
  - `prior_category_change_by_tier_year` has `A|2025|changed: 147`, `A|2025|same: 2077`, `C|2025|…`.
- `reports/allindia_l2_eda.md` (committed in `b3e8d0c` and pushed 13:29 IST) shows:
  - 2025 rows by tier;
  - the 2024→2025 and 2023→2025 TRANSITIONS tallies: changed / unchanged, better / worse.
- The handoff states "Tier B is almost all Safe (827 of 830)". That count includes the 271 sealed 2025 rows.
- These figures show almost exactly how well persistence would score on the sealed test: 147 changes in 2,224
  rows with a prior. They were in front of the session that then wrote the L4 selection rule (15:26 IST) and ran
  the one-shot test.
- ADR-0020 §6.3 says SEALED rows are "not read before the one-shot test". `TRANSITIONS.csv.gz` also carries the
  sealed `next_category` values openly. L3 and L4 code drops them by year, but any other reader can see them.

## 3. Observations (no fix required)

- **Tier B downgrades are per state** (`state_has_gwl`). A Tier A state keeps all its units in A even when most
  of them have no GWL value. In 2022, only 328 of 2,279 Tier A rows have one. This is consistent with ADR-0020 §5,
  where tiers are per state. Reports should still state GWL coverage beside every Tier A number.
- **Six Tier B rows have an empty `district_lgd_code`.** They form one shared group in district-grouped CV. That
  is harmless, but worth knowing.
- **The ADR-0020 APPROVED status** rests on the operator's brief. I cannot see that brief, so I did not verify it.
- **The state-year z-scores** use the features (not the labels) of all rows in the same tier, state and year,
  including rows in other CV folds. This is transductive feature scaling. It is not label leakage.

## 4. Fixes needed

1. **V11 (required).**
   - In `allindia_l2/build.py` `run_checks` and in `allindia_l2/eda.py`, exclude every row with
     `holdout_status == "SEALED"` from all label-derived counts. This covers class counts, prior-vs-current changes,
     near-boundary counts by class, and TRANSITIONS tallies whose `next_holdout_status` is SEALED.
   - Report only the sealed row count.
   - Add a unit test that fails if any manifest or EDA key for a sealed state-year carries a category.
   - Move the sealed `next_category`/`next_soe_pct` out of `TRANSITIONS.csv.gz`, or blank them (keep a sealed
     side file that only a one-shot test may open).
   - This needs a new release directory, because releases are never overwritten. It will change the pinned table
     hashes, so the operator must decide whether to rebuild.
   - Because the summaries are already pushed, the **operator must decide how the L4 2025 result is labelled**
     (see the L4 verification report, check T8). I did not change git history.
2. **V12.** Set `rules.NEAR_POINTS = 5.0` to match ADR-0020 §7, or amend the ADR to 10 points with the operator's
   approval. Then regenerate the near-boundary counts and metrics. Changing `rules.py` changes the L4 code hash, so
   do it only under a new level.
3. **V13.** Either map a Saline prior to `MISSING` in `rules.prior_features`, or get an operator ruling that adds
   `Saline` as an allowed prior level in ADR-0020 §3. Add a test for whichever is chosen.
4. **V2 (housekeeping, not L2's).**
   - Resolve `.venv_graphify`: delete it, or add it to the gitignore and to `SKIP_DIRS` (operator decision).
   - Make the pacer test robust to load, or mark it, so the suite is green when the code is correct.

## 5. Commands executed

```text
.venv_ml\Scripts\python.exe -B -m unittest discover -s allindia_l2/tests -t .   -> Ran 8, OK
.venv_ml\Scripts\python.exe -B -m unittest discover -s tools/tests -t .         -> Ran 141, FAILED (failures=3, skipped=1)
.venv_ml\Scripts\python.exe -B -m unittest tools.tests.test_parallel_collection.ControllerTests.test_rainfall_and_et_run_concurrently_and_share_the_pacer -> OK (alone)
.venv\Scripts\python.exe tools\verify_m0.py                                    -> RESULT: FAIL (.venv_graphify only)
.venv_ml\Scripts\python.exe -B <scratch>\verify_l2_l4.py      -> hashes, 1,024 input re-hashes, counts, priors, gate, tiers
.venv_geo\Scripts\python.exe -B <scratch>\spot_stations.py    -> assigned_ok 300, unassigned_ok 200
git log / git reflog origin/main / git diff --stat b3e8d0c HEAD -- allindia_l2 data config
```

The scratch scripts live in this session's temp folder, outside the project. They read project files only.
