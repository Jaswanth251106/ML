# Three-State Groundwater & Rainfall Collection Progress Report

**Date:** 2026-12-05 (IST)  
**Project:** `E:\classification`  
**Scope:** Odisha, Rajasthan, Tamil Nadu (with active Madhya Pradesh runner preserved)

---

## 1. Summary Table (Groundwater — 2020-01-01..2026-10-31)

| State | Districts available (source IDs) | Districts registered | Districts completed (0 pending) | Verified readings (M3 checkpoint) | Pending windows (2020+) | Unresolved windows |
|---|---:|---:|---:|---:|---:|---:|
| Odisha | 32 | 32 | 1 | 144,981 | 5,164 | 20 |
| Rajasthan | 65 | 65 | 1 | 180,344 | 7,980 | 7 |
| Tamil Nadu | 35 distinct names (41 IDs) | 35 | 1 | 284,919 | 5,401 | 18 |
| Madhya Pradesh (active) | 56 | 56 | 16 | 2,294,071 | 6,019 (+1 in progress) | 38 |

*Note on Tamil Nadu (41 IDs vs 35 distinct names):* `geo_districts` in `groundwater.sqlite` contains 6 districts with two source IDs each (`Cuddalore`: `407`/`133118`, `Dharmapuri`: `408`/`133105`, `Dindigul`: `409`/`133113`, `Madurai`: `416`/`133124`, `Theni`: `426`/`133125`, `Virudhunagar`: `435`/`133126`). `m3_collect.py plan` deduplicated these via verified aliases into 35 registered district names (`5,494` windows in scope).

---

## 2. Groundwater Runner, Blocker Recovery & Reliability Fix
- **Run 83 recovery:** `run 83` of `M3-D-NAT-18-MADHYA-PRADESH` (`BUDGET_EXHAUSTED`, `200/200` requests, `125,253` retrieved) lacked its post-run data report. After `PID 38380` finished `verify` (`exit 0`, `1779 s`) and released `runner.lock`, `m3_collect.py data-report --phase D --authorization-id M3-D-NAT-18-MADHYA-PRADESH --run-id 83` generated:
  - `data/audit/m3/collection/phase_D_M3-D-NAT-18-MADHYA-PRADESH_run000083.json`
  - `data/audit/m3/collection/phase_D_M3-D-NAT-18-MADHYA-PRADESH_run000083.md`
- **Workflow reliability fix:** Updated `level1_groundwater/collect_nationwide.py` (`_run_closed_for_report` + `run_authorization`) so that if `collect` refuses with `"has no data report"` for an already-closed non-`RUNNING` run, the runner automatically executes `m3_collect.py data-report` once before retrying `collect`. Verified with 2 offline tests in `level1_groundwater/tests/test_z_nationwide_report_recovery.py` (`Ran 2 tests, OK`).
- **Missing district registration (`0` network requests):**
  - `M3-D-NAT-23-ODISHA` (`plan`, `run_id 84`): `5,099` new windows registered (`5,330` in scope; `cap 13,000`, `used 0`, `remaining 13,000`).
  - `M3-D-NAT-26-RAJASTHAN` (`plan`, `run_id 85`): `7,882` new windows registered (`8,036` in scope; `cap 20,100`, `used 0`, `remaining 20,100`).
  - `M3-D-NAT-27-TAMIL-NADU` (`plan`, `run_id 86`): `5,334` new windows registered (`5,494` in scope; `cap 13,800`, `used 0`, `remaining 13,800`).
- **Active runner:** `PID 28208` (`collect_nationwide.py --queue config\groundwater_four_state_queue.json`) is actively running `run_id = 87` (`M3-D-NAT-18-MADHYA-PRADESH`, `PID 37692`). Ledger `attempts` rose from `13,608` to `13,778` (`+170` requests); MP `VERIFIED_COMPLETE` rose from `3,031` to `3,077` (`+46` windows). Once MP finishes or exhausts its budget, `collect_nationwide.py` will automatically hand over to Odisha, Rajasthan, and Tamil Nadu.

---

## 3. NWDP Bulk Groundwater Overlap (Read-Only Inventory)
From `data/audit/nwdp/four_state_groundwater_comparison.csv` and `bulk_collection_summary.json` (`307/308` GW files downloaded, `94,057,464` normalized rows):
- **Odisha:** `1,861,944` MANUAL (`30` districts) + `2,430,907` TELEMETRIC (`30` districts) vs `144,976` India-WRIS (`both_station_days = 12,374`, `opposite_sign = 0`).
- **Rajasthan:** `1,573,030` MANUAL (`33` districts) + `1,990,318` TELEMETRIC (`33` districts) vs `194,242` India-WRIS (`both_station_days = 29,091`, `opposite_sign = 12`).
- **Tamil Nadu:** `960,169` MANUAL (`42` districts) + `7,295,655` TELEMETRIC (`42` districts) vs `317,412` India-WRIS (`both_station_days = 29,361`, `opposite_sign = 384`).
NWDP records are kept strictly separate from `groundwater.sqlite` for downstream deduplicated integration.

---

## 4. Rainfall Collection Progress (Parallel Mode)
- **Active runner:** `PID 6104` (`collect_rainfall.py --queue config\rainfall_four_state_queue.json --parallel`, `run_id = 7`), sharing the `0.5 req/s` pacer.
- **Progress (`2026-12-05T05:28:24Z`):** `3,437,477` saved observations (`12,023` requests sent; `+55,317` observations and `+195` requests since resumption).
- **Queue by state:**
  - **Madhya Pradesh:** `53` districts (`119` units), `18` processed, `3,437,477` obs, `1,761` pending (across all 4 states).
  - **Odisha:** `30` districts (`60` units), `420` `PENDING` windows queued.
  - **Rajasthan:** `33` districts (`52` units), `364` `PENDING` windows queued.
  - **Tamil Nadu:** `38` districts (`69` units), `483` `PENDING` windows queued.

---

## 5. Evapotranspiration (ET) Audit
From `data/audit/et_four_state_summary.json` (`complete = True`, `24` partition files, `292,069` rows, `0` unresolved windows):
- **Madhya Pradesh:** `51` districts, `98,583` obs, `2020-01-01..2025-06-30`
- **Odisha:** `30` districts, `58,020` obs, `2020-01-01..2025-06-30`
- **Rajasthan:** `33` districts, `63,822` obs, `2020-01-01..2025-06-30`
- **Tamil Nadu:** `37` districts, `71,644` obs, `2020-01-01..2025-06-30`
All post-`2025-06-30` months (`2025-07-01..2026-11-30`) are `CONFIRMED_EMPTY` in India-WRIS (`NRSC VIC MODEL`). Units and actual-vs-reference ET remain unverified (not supplied by source). ET was not restarted.

---

## 6. Monitoring & Resume Commands
```powershell
# Groundwater status & resume
.\.venv\Scripts\python.exe -B level1_groundwater\collect_nationwide.py --queue config\groundwater_four_state_queue.json --status
.\.venv\Scripts\python.exe -B level1_groundwater\collect_nationwide.py --queue config\groundwater_four_state_queue.json

# Rainfall status & resume (parallel mode)
.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --status
.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --parallel

# Combined parallel status
.\.venv\Scripts\python.exe -B collection_pipeline.py --status --mode parallel
```
