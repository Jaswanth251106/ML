# Handoff Report — Step 3 v3: final scientific corrections (H1, H2, H3, H5) for H12 environmental inputs

## 1. Summary
- **Milestone ID:** Step 3 corrective release `step3_v3_corrections_20261210` (ADR-0017 H12 pilot)
- **Responsible session:** Claude Code implementation session (2026-12-10). **Role change, recorded under ADR-0013:**
  - This session earlier wrote the independent verification `docs/milestone_reports/AQUAVIZ_STEP2_STEP3_V2_INDEPENDENT_VERIFICATION.md`.
  - The operator then assigned it implementation ownership of the corrections that verification requested.
  - It therefore **must not verify this release**. A fresh session must.
- **Role:** implementation
- **Date and time:** 2026-12-10, about 15:00–15:40 IST (UTC+05:30)
- **Resulting status:** **REVIEW PENDING.** This session does not self-certify.
- **Ownership check:**
  - Only two `headroom` MCP helpers were running; no collector or other project process.
  - No other session had written since 14:50.
  - All corrections went into new files and new versioned folders. The one exception is the H5 test edit, which the operator asked for.
  - Resources: 1.2–1.5 GB free RAM, 58 GB free on E:. Peak process memory was about 210 MB.

## 2. Fixes

### H1 — MS4 is derived from GGZ
- **Evidence (`derived_ms4_exclusion_manifest.csv`).** MS4 + GGZ is constant (std ≤ 0.01 m) at identical station and timestamp:

  | Verdict | Stations | MS4 rows |
  |---|---:|---:|
  | Confirmed derived | 390 of 394 | 1,176,585 of 1,176,624 |
  | Not constant | 1 | 27 |
  | Too few pairs | 3 | 12 |

  - **All 372,576 MS4 values above 500 m**, including the 369,069 that v2 had marked valid, belong to confirmed-derived stations.
- **Contract (`gwl_feature_contract_v3.json`).**
  - Primary allowlist = {GGZ, HGZ}.
  - MS4 = `DERIVED_FROM_GGZ_RESTRICTED`.
  - MSL = `DATUM_UNVERIFIED_RESTRICTED`.
- **Feature guard.** `check_feature_codes()` refuses any code outside the allowlist. It also refuses a derived code next to its parent (GGZ + MS4), so the two can never enter a model as independent information.
- **Raw values preserved.** The reconciled export is unchanged: its 35 partitions were re-hashed before and after the run. The manifest lists each station's MS4 rows, date range and partition files.

### H2 — Year-aware H12 seasonal gate
- **Exact intervals per target year T** (`h12_season_intervals.csv`):
  - window: 1 April T-2 to 31 March T-1 (2025: 2023-04-01..2024-03-31, 366 days);
  - pre-monsoon: 1 April–31 May T-2;
  - post-monsoon: 1 October–31 December T-2;
  - June T-2: sensitivity flag only;
  - March T-1: a separate "late-window recession" flag, never pre-monsoon.
- **Rule.** Every interval is asserted to lie inside the window, and pre is asserted to end before post. Readings outside the window, such as 2023-03-31 or 2024-04-01 for 2025, are not counted.
- **Primary gate (unchanged):** ≥ 4 strict depth readings plus a same-cycle pre/post pair.
- **Separate columns:**
  - two-reading Manual experiment;
  - June sensitivity;
  - sign-class restricted primary;
  - the v2 month-only results, kept for before/after accounting.
- **Outputs.**
  - Per station and window: `data/processed/groundwater/step3_gwl_eligibility_v3_20261210/gwl_station_window_eligibility_v3.csv.gz` (66,231 rows, with coordinates for the Step 4 spatial join).
  - Summary: `gwl_h12_seasonal_eligibility_v3.csv`.

### H3 — Source-qualified daily rainfall
- **Input:** the verified v2 accepted MPS export. Each partition's hash was checked against its manifest before use.
- **Rain-day:** (D-1 08:30, D 08:30] IST, labelled D.
- **Decisions:**

  | Decision | Rule | Station-days |
  |---|---|---:|
  | `ACCEPTED_TIER_A` | One morning report (08:00 or 08:30), or an identical 08:00 + 08:30 pair collapsed to one value. 24-hour semantics PROVISIONAL. | **1,048,104** (903,681 of them verified zero days) |
  | `CANDIDATE_TIER_B` | Exactly the eight 3-hour synoptic intervals (11:30 … 08:30) summed. Interval semantics EMPIRICAL. `primary_eligible = false`. | **48,056** |
  | Excluded: conflicting dual report | 08:00 ≠ 08:30 | 4,307 |
  | Excluded: incomplete 3-hourly | Some but not all eight intervals | 9,465 |
  | Excluded: 3-hourly plus extra report | | 612 |
  | Excluded: hourly regime | Not verified; boundaries misaligned with 08:30 | 2,830 |
  | Excluded: other sub-daily combination | | 5,424 |
  | Excluded: non-standard single time | | 882 |
  | Excluded: morning report next to sub-daily days | Ambiguous | 2,261 |
  | Telemetric MPS rows | Out of Manual daily scope; per-station list kept | 1,084,178 rows |

- **Reconciliation:** 1,492,503 readings in daily rows plus 130,554 in the exclusion manifest equals **1,623,057**, all Manual readings. No duplicate station rain-days.
- **Never done:**
  - zero-fill a missing day;
  - sum two reports of the same day;
  - use one morning reading as the total of a sub-daily day;
  - average conflicting values.
- **Quarantine.** The four v2 conflict groups are preserved byte-for-byte as `mps_conflict_quarantine_v2_preserved.csv.gz`, and the SHA-256 matches v2.
- **Outputs** in `data/processed/rainfall/step3_mps_daily_v3_20261210/`:
  - 21 daily partitions;
  - `rainfall_daily_exclusion_manifest.csv.gz` (25,781 station-days, each with its values and `raw_file#page_row` references);
  - `rainfall_station_window_missing_day_manifest.csv` (expected, observed, accepted, missing and excluded days by reason, per station and H12 window);
  - `telemetric_mps_excluded_by_station.csv`;
  - `manifest.json`.

### H5 — Stale approval test
- **File:** `level2_rainfall/tests/test_rainfall_collector.py`. The two obsolete assertions were "live queue unapproved" and "real checkpoint absent".
- **New test `test_recorded_live_approval_is_preserved`.** It reads the approval record (`approved: true`, `approved_on 2026-12-04T05:38:42+00:00`, `approved_by` present) and never writes it.
- **`test_cli_refuses_without_approval_and_sends_nothing` now:**
  - uses an explicitly **unapproved** sandbox copy of the queue;
  - patches `HttpsTransport.__call__` to fail the test if any request is attempted;
  - asserts exit code 2;
  - asserts the real `rainfall.sqlite` and `-wal` keep their size and mtime;
  - asserts the live queue file is unchanged.

## 3. Groundwater eligibility before and after (primary ≥ 4, pilot states)

| State, target year | Manual: v2 "March–May" → v3 same-cycle | Telemetric: v2 "March–May" → v3 same-cycle |
|---|---|---|
| MP 2022 | 19 → 19 | 0 → 0 |
| MP 2023 | 2 → 2 | 296 → **50** |
| MP 2024 | 935 → 935 | 588 → **314** |
| MP 2025 | 0 → 0 | 1,194 → **980** |
| OD 2022 | 268 → 264 | 193 → 192 |
| OD 2023 | 297 → 296 | 332 → **203** |
| OD 2024 | 880 → 880 | 486 → 408 |
| OD 2025 | 334 → 334 | 682 → 598 |
| RJ 2022 | 24 → 20 | 38 → 36 |
| RJ 2023 | 53 → 53 | 101 → 101 |
| RJ 2024 | 437 → 437 | 101 → 100 |
| RJ 2025 | 389 → 389 | 434 → **171** |

- The two-reading Manual experiment for RJ gives 5,040, 4,898, 5,401 and 5,263 for 2022–2025.
- The v2 month-only columns in the v3 file reproduce v2's published numbers exactly.
- **Station counts are not BLOCK eligibility.** BLOCK-level eligibility remains UNKNOWN until Step 4.

## 4. Rainfall coverage, Manual MPS, v3 (stations meeting ≥ 80 / 90 / 95% of window days)

| State | Year | Tier A | Tier A+B | v2 (any reading) at 90% |
|---|---|---|---|---:|
| MP | 2022 | 171 / 144 / 140 | 171 / 144 / 140 | 144 |
| MP | 2023 | 146 / 131 / 126 | 146 / 132 / 126 | 132 |
| MP | 2024 | 60 / 59 / 54 | 72 / 71 / 54 | 71 |
| MP | 2025 | 51 / 49 / 49 | 99 / 94 / 75 | 102 |
| OD | 2022 | 50 / 37 / 11 | 50 / 37 / 11 | 38 |
| OD | 2023 | 17 / 16 / 16 | 17 / 16 / 16 | 16 |
| OD | 2024 | 18 / 17 / 17 | 18 / 17 / 17 | 19 |
| OD | 2025 | **1 / 1 / 1** | 12 / 10 / 5 | 13 |
| RJ | 2022 | 331 / 327 / 327 | 331 / 327 / 327 | 327 |
| RJ | 2023 | 331 / 331 / 331 | 331 / 331 / 331 | 331 |
| RJ | 2024 | 327 / 327 / 327 | 327 / 327 / 327 | 330 |
| RJ | 2025 | 259 / 231 / 159 | 269 / 239 / 161 | 273 |

Thresholds use the real window lengths: 292 / 329 / 347 days for 365-day windows and 293 / 330 / 348 for 2025 (366 days). The 90% threshold stays provisional.

## 5. Files

### Created
| Path | Purpose |
|---|---|
| `offline_followup/step3_v3_corrections.py` | v3 builder (H1, H2, H3; checkpoint fingerprinting) |
| `offline_followup/tests/test_step3_v3_corrections.py` | 21 focused tests |
| `data/audit/step3_v3_corrections_20261210/` | `derived_ms4_exclusion_manifest.csv`, `gwl_h12_seasonal_eligibility_v3.csv`, `h12_season_intervals.csv`, `gwl_v3_summary.json`, `mps_daily_h12_coverage_sensitivity_v3.csv`, `mps_daily_decisions_by_agency.csv`, `mps_daily_regimes_by_agency.csv`, `rain_v3_summary.json` |
| `data/processed/groundwater/step3_gwl_eligibility_v3_20261210/` | `gwl_station_window_eligibility_v3.csv.gz` (SHA-256 `18666561…2007`), `gwl_feature_contract_v3.json`, `manifest.json` |
| `data/processed/rainfall/step3_mps_daily_v3_20261210/` | daily partitions, exclusion, missing-day and telemetric manifests, preserved quarantine, `manifest.json` (SHA-256 `0026265e…ce83`) |
| `logs/step3_v3/gwl_run.log`, `rain_run.log` | run output |
| `docs/handoffs/AQUAVIZ_STEP3_V3_DECISION_REGISTER.md` | operator decisions V3-D1…D8 |
| this file | implementation report and verification handoff |

### Modified
| Path | Change |
|---|---|
| `level2_rainfall/tests/test_rainfall_collector.py` | H5 (§2) |

### Not modified
- v1 and v2 code and releases;
- `config/*`, including the rainfall approval;
- ADR-0017, `MILESTONES.md`, `config/project.json`;
- all checkpoints, raw data and run 477.

## 6. Commands and results
```text
python -B -m offline_followup.step3_v3_corrections gwl    -> exit 0 (28,207,703 rows; inputs_unchanged true; ~26 min)
python -B -m offline_followup.step3_v3_corrections rain   -> exit 0 (inputs_unchanged, checkpoint_db_and_wal_unchanged, quarantine match: true)
python -B -m unittest offline_followup.tests.test_step3_v3_corrections -v   -> 21 tests OK (one code defect found and fixed during development: depth_reading checked the 500 m limit before the datatype)
python -B -m unittest discover -s offline_followup/tests -t .                -> 103 tests OK
python -B -m unittest discover -s level2_rainfall/tests -t .                 -> 25 tests OK (was 24 with 1 FAIL)
python -B -m unittest discover -s level3_evapotranspiration/tests -t .       -> 28 tests OK
python -B tools/verify_m0.py   -> 18 PASS, 1 FAIL (the M0-era "no collected data" check, expected since collection began)
```

## 7. Checkpoint and WAL preservation
Taken before and after the rainfall run; identical:

| File | SHA-256 | Size | mtime |
|---|---|---:|---|
| `rainfall.sqlite` | `fb1a41c8ce152664…4740` | 136,527,872 | 09:14:33 |
| `rainfall.sqlite-wal` | `959b59d422f7b052…6613` | 4,140,632 | 09:15:24 |
| `rainfall.sqlite-shm` | (volatile wal-index; size and mtime only) | 32,768 | 13:46:09, unchanged by v3 |
| `groundwater.sqlite` | `c78020b26a39c481…9b2e` (no WAL) | — | 09:52:20 |

These equal the independent verification's baseline.

**Requirements:**
- v3 never opens a SQLite file (a test asserts the module does not import `sqlite3`).
- Do not delete, rename, truncate or checkpoint `rainfall.sqlite-wal`: it holds 6,842 committed Kerala records.
- Any integrity record must hash the database **and** its WAL (`sqlite_file_set_digest`).
- A backup must use SQLite's online-backup API or `VACUUM INTO`, never a copy of the main file alone, and must then be validated (row counts, `integrity_check`).
- Readers should use a scratch copy of db + wal, or `mode=ro` *without* `immutable=1`, because `immutable=1` silently ignores the WAL.

## 8. Remaining scientific uncertainties
- The GGZ sign is physically consistent but **undocumented**.
- Tier A 24-hour semantics are standard SRG practice but **not stated by the source**.
- Tier B interval semantics are **empirical**.
- The pre-monsoon window is a **recommended candidate**.
- The 90% rainfall threshold is **provisional**.
- **Odisha:** tier A rainfall coverage collapses for 2025 (1 station at 90%).
- **2022–2023 groundwater windows are sparse:** MP manual has 19 and 2 stations passing.
- The 2017 polygon vintage still applies.

## 9. Step 4 readiness: **CONDITIONALLY READY**
Environmental dataset construction may begin after the operator decides **V3-D1, V3-D3, V3-D5 and V3-D6**, and after a fresh independent session verifies this release. It is then restricted to:
- Groundwater: GGZ and HGZ depth, through the v3 same-cycle gate.
- Rainfall: Manual tier A daily totals.
- No MS4, MSL, ET or NWDP.
- Pinned v1/v2 inputs.

Training remains blocked until Step 4 reports BLOCK-level abstention and class support.

## 10. Independent verification instructions (fresh session)
1. `python -B -m unittest offline_followup.tests.test_step3_v3_corrections level2_rainfall.tests.test_rainfall_collector -v`
2. Re-hash the output files against both `manifest.json` files.
3. Independently recompute:
   - MS4 + GGZ constancy for 5 stations;
   - the same-cycle gate for 5 station-windows from raw partitions, at least one of which passes v2 only through March T-1;
   - tier decisions for 5 RJ SW conflicting pairs and 5 CWC tier B days, against `raw_file#page_row`;
   - the 1,623,057 reading reconciliation;
   - the coverage table.
4. Confirm the checkpoint db and WAL hashes in §7 are unchanged.
5. Confirm v1 and v2 releases and configs are untouched.
6. Do not trust this report's numbers without rerunning them.
