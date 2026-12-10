# Independent Verification Report — Groundwater Unresolved-Window Reconciliation

**Date:** 2026-12-09 (IST)  
**Role:** Independent verification session (read-only on implementation & checkpoints; per `AGENTS.md` and `ADR-0013`)  
**Verdict:** **VERIFIED WITH CONDITIONS — additional safeguards required**

---

## 1. Evidence & Integrity Hashes
All checkpoints and artifacts were verified read-only (`?mode=ro`) with zero live collector processes running (`Win32_Process` empty; `Free RAM: 719.5 MiB`, `Free Disk: 59.24 GiB`):
- `data/checkpoints/groundwater.sqlite` (`200,347,648` B, `sha256_16=c9089b7b78f5326d`)
- `data/checkpoints/groundwater_revisit_R01.sqlite` (`98,304` B, `sha256_16=12c3c71c05e8b3e3`)
- `data/checkpoints/groundwater_revisit_R02.sqlite` (`3,727,360` B, `sha256_16=fb4e6ca5c236cdd4`)
- `data/audit/m3/recovery/groundwater_R02_final_by_window.csv` (`86,444` B, `sha256_16=a614610f24d70982`)
- `data/audit/m3/recovery/groundwater_unresolved_inventory_v2.csv` (`270,490` B, `sha256_16=2898ab5d1e55adc3`)
- `data/audit/m3/recovery/groundwater_85_contradictory_empty_audit_v2.csv` (`15,241` B, `sha256_16=c7189b40311f2004`)
- `data/audit/m3/recovery/groundwater_551_vs_125_reconciliation_v2.json` (`5,042` B, `sha256_16=5118e5110aaacd77`)
- `data/audit/m3/recovery/groundwater_r03_recovery_plan_v2.json` (`2,915` B, `sha256_16=9b972ce2392dceea`)
- `level1_groundwater/src/m3_unresolved_reconcile.py` (`17,650` B, `sha256_16=976dda298e5210cf`)

---

## 2. Independent Arithmetic & Scope Verification
- **551 vs 125:** Independently reproduced directly from SQLite and `groundwater_R02_final_by_window.csv`:
  - `groundwater.sqlite` unresolved leaf windows: `570` total = **551** in the 5 target states (`63 MP + 202 OD + 233 RJ + 52 TN + 1 KL FAILED`) + **19** in Gujarat (`18 REVIEW_REQUIRED + 1 PARTIAL`).
  - R02 (`groundwater_R02_final_by_window.csv`, 5 states): `340 with_readings + 85 returned_empty + 125 unresolved = 550`; plus `1` Kerala R01 = **551** (`341 + 85 + 125 = 551`).
  - R02 Gujarat: `4 with_readings + 14 unresolved = 18` (plus `1` Gujarat `PARTIAL` not in R02 = `19`).
  - R02 requests: `1,500 / 1,500` used (`0` remaining). No R03 authorization exists.
- **29,688,554 observation count:** `29,206,103` (`groundwater.sqlite` 5-state `VERIFIED_COMPLETE`) + `1,210` (`groundwater_revisit_R01.sqlite` Kerala) + `481,241` (`groundwater_revisit_R02.sqlite` 5-state `VERIFIED_COMPLETE`) = **29,688,554** (arithmetically exact, **subject to Condition 1 below**).

---

## 3. Verification Findings & Conditions

### Finding 1 (HIGH — Merge / Double-Counting Risk): 102 Casefold-Duplicate Windows
Independent query against `groundwater.sqlite` and `groundwater_revisit_R02.sqlite` found **102** `VERIFIED_COMPLETE` windows in R02 whose `(state_name, UPPER(district_name), agency_name, start_date, end_exclusive)` **already exist as `VERIFIED_COMPLETE` in `groundwater.sqlite`** under a different case spelling (e.g., `DINDORI` vs `Dindori` in MP, `AJMER` vs `Ajmer` in Rajasthan).
- **Impact:** Summing `29,206,103 + 481,241` or merging all `340` R02 windows into `groundwater.sqlite` without station/timestamp deduplication **double-counts** observations across case-variant district spellings.
- **Condition:** Controlled reconciliation MUST deduplicate by `(station_code, timestamp, agency, mode)` / canonical district at export or exclude casefold-already-verified windows before incrementing verified totals.

### Finding 2 (MEDIUM — Implementation Defects in `m3_unresolved_reconcile.py`)
1. **Line 323–325 (`r01_5`):** Queries `groundwater_revisit_R01.sqlite` without filtering `state_name IN ('Madhya Pradesh','Odisha','Rajasthan','Tamil Nadu','Kerala')`. Safe only because R01 currently contains 1 Kerala row.
2. **Line 357–360 (`r03_plan`):** Hardcodes `authorization_active=False` and `r02_budget_used=1500` instead of reading `config/m3_authorizations.json` and `attempts` count dynamically.
3. **Line 187 (`main_unres`):** Queries `status IN (...)` without explicitly asserting leaf-only (`NOT EXISTS (SELECT 1 FROM windows c WHERE c.parent_window_id=w.window_id)`). Holds on current data (`570` leaves) but lacks a guard.
4. **R03 budget scope (`0–4` requests):** Covers **only** `CHURU` (`07c55a461fb1a3526af1a508`) and `Ramanathapuram` (`f5b3571cc7a4cdd500fafc5e`); does not cover Odisha's `72` `"GGZ"` errors, `51` overlapping-page windows, or Gujarat's `19` windows.

### Finding 3 (Verified Source Discrepancies)
- **Ramanathapuram (`f5b3571cc7a4cdd500fafc5e`):** All 4 `OK` attempts (`68221` in MAIN; `1130`, `1337`, `1438` in R02) have **identical** `581` rows and **identical `body_sha256`** (`054ab4c17437b5ef73c7306b71072ef03a26491586a9aa6089ba5bbc7e224b8b`), establishing deterministic short-page (`< 1000`) content.
- **Churu (`07c55a461fb1a3526af1a508` vs `ab4dac08e920a0652ee670a6`):** Both `CHURU` and `Churu` have identical page-0 `body_sha256` (`f51b6672f8b9dce3b8e07de9596896620fda98c21310ac8cdf9c7b3c99c42e67`, `1,000` rows), and `Churu` (`ab4dac08e920a0652ee670a6`) completed page 1 (`116` rows, `6534b824e907764fb2a164b79058125f707cd291247bd17cbeb7f70736afa436`) in R02 (`1,116` total). `CHURU`'s 1,000-row page 0 cannot be promoted on its own, though sibling `Churu` covers the series.
- **Odisha:** `72` `agency='Odisha'` windows fail reproducibly with `statusCode=500: For input string: "GGZ"` (provider bug); `51` `Odisha GW` 1-day windows repeat keys across pages (`> 1000` rows/day, non-deterministic `ORDER BY`).
- **85 contradictory empties:** Correctly quarantined (`CONTRADICTORY_EMPTY_AFTER_POSITIVE`), never promoted to `VERIFIED_EMPTY`.

### Finding 4 (LOW — Test Coverage Gaps)
`test_z_unresolved_reconciliation.py` has only **1** synthetic test (`Ran 1 test, OK`). Missing tests: (a) casefold-duplicate overlap detection between MAIN and R02, (b) dynamic `r01_5` state filtering when non-5-state rows exist, (c) `SPLIT` parent with unresolved child handling, and (d) explicit test of `groundwater_r03_recovery_plan_v2.json` schema/values.

---

## 4. Tests Executed
- `.\.venv\Scripts\python.exe -m unittest level1_groundwater.tests.test_z_unresolved_reconciliation level1_groundwater.tests.test_z_nationwide_report_recovery -v` → **Ran 6 tests in 0.096s, OK** (`0` failed).
