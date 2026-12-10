# Groundwater Run 82 Recovery Report

**Date:** 2026-12-04 (IST)  
**Project:** `E:\classification`  
**Scope:** Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu (existing registered queues unchanged)

---

## 1. Root Cause of Refusal
`m3_collect.py collect --phase D --authorization-id M3-D-NAT-18-MADHYA-PRADESH` refused with exit code `3` (`status: REFUSED`, `network_requests_sent: 0`) because `run 82` of `M3-D-NAT-18-MADHYA-PRADESH` had completed without a generated data report (`data/audit/m3/collection/phase_D_M3-D-NAT-18-MADHYA-PRADESH_run000082.json`).

## 2. Recorded State of Run 82
From `data/checkpoints/groundwater.sqlite` (`runs` table, read-only):
- `run_id`: `82`
- `command`: `m3-D:M3-D-NAT-18-MADHYA-PRADESH`
- `started_utc`: `2026-12-04T12:51:47.968241Z`
- `ended_utc`: `2026-12-04T12:58:48.017876Z`
- `status`: `BUDGET_EXHAUSTED`
- `notes`: `request budget exhausted (profile used 13408/270793, this invocation 200/200)`

Run 82 was **not** interrupted or still running; it had completed its 200-request batch cleanly and only lacked its post-run data report.

## 3. Data Report Recovery
- At initial process inspection, `PID 22744` (`"E:\classification\.venv\Scripts\python.exe" -B level1_groundwater\m3_collect.py data-report --phase D --authorization-id M3-D-NAT-18-MADHYA-PRADESH --run-id 82`) was already running on the host alongside `PID 32056` / `PID 6372` (`collect_nationwide.py` / `m3_collect.py verify`).
- No duplicate `data-report` command was launched.
- `PID 32056` / `PID 6372` completed `verify` (`exit 0`, `2292 s`) at `2026-12-04 23:28:03` IST and released `runner.lock`.
- `PID 22744` completed at `2026-12-04 23:30:06` IST and wrote:
  - `data/audit/m3/collection/phase_D_M3-D-NAT-18-MADHYA-PRADESH_run000082.json` (`22,047` bytes)
  - `data/audit/m3/collection/phase_D_M3-D-NAT-18-MADHYA-PRADESH_run000082.md` (`917` bytes)
- Interrupted-run reconciliation was **not** required (`active runs (ended_utc IS NULL): 0`).

## 4. Checkpoint Integrity & Observation Counts
- `PRAGMA quick_check` on `data/checkpoints/groundwater.sqlite`: `ok`
- **Before recovery:** `2,962,441` verified readings in whole M3 checkpoint; `2,853,963` in the four selected states; `13,408` attempts in ledger.
- **After recovery (before resumption):** `2,962,441` whole M3 checkpoint; `2,853,963` four selected states; `13,408` attempts in ledger (zero data loss).

## 5. Runner Resumption & Confirmed Progress
- Resumed via `.\.venv\Scripts\python.exe -B level1_groundwater\collect_nationwide.py --queue config\groundwater_four_state_queue.json`.
- **Active runner:** `PID 21820` (`logs/groundwater_nationwide/runner.lock` held by `21820`), executing `m3_collect.py collect` (`PID 13004`).
- **Confirmed progress (`groundwater.sqlite` read-only):**
  - `run_id = 83` started at `2026-12-04T18:09:02.379302Z` (`status: RUNNING`).
  - `attempts` increased from `13,408` to `13,483` (`+75` new attempts; latest at `2026-12-04T18:12:09.288135Z` for `Madhya Pradesh / DHAR / Madhya Pradesh GW`).
  - `VERIFIED_COMPLETE` windows increased from `3,747` to `3,771` (`+24`); `VERIFIED_EMPTY` increased from `1,491` to `1,506` (`+15`); `SPLIT` increased from `1,922` to `1,932` (`+10`).

## 6. Other Collectors & Remaining Follow-up
- **Rainfall:** Actively running (`PID 15172`, `2,377,758` verified observations, `8,671` requests sent); uninterrupted.
- **ET:** Complete for approved scope (`292,069` verified observations); untouched.
- **NWDP / M6 / M7 / M8:** Untouched.
- **Remaining unregistered districts (separate follow-up, not modified here):** Odisha (`1/32` districts registered), Rajasthan (`1/65`), and Tamil Nadu (`1/41`) still have unregistered source districts in the M3 queue.
