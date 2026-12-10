# Handoff Report — Level 1: Secure and Unblock

## 1. Summary
- **Milestone ID:** Level 1 (operator roadmap "Secure and Unblock"); touches M3–M8 bookkeeping.
- **Responsible session:** Claude Code implementation session.
- **Role:** implementation. Nothing here is self-approved.
- **Date and time:** 2026-12-10, 21:30–22:45 IST (+05:30).
- **Authorization:** the operator's Level 1 brief (Jaswanth, operator). It authorizes:
  - the backup;
  - abandoning run 477;
  - recording the listed decisions;
  - the four defect fixes;
  - the test runs and documentation;
  - one commit and push.

  It does **not** authorize collection, network requests, training or Level 2.
- **Resulting status:** **READY FOR INDEPENDENT VERIFICATION** (Level 1 REVIEW PENDING). Two operator follow-ups are open (§7).
- **Milestone register:**

  | Milestone | Status |
  |---|---|
  | M3 | IN PROGRESS |
  | M4–M7 | REVIEW PENDING |
  | M8 | IN PROGRESS |
  | M9–M12 | NOT STARTED |

### Completion gate (brief §11), as implemented

| Requirement | State | Evidence |
|---|---|---|
| Validated backup exists | done | §A |
| Backup row counts equal the originals | done, 13 of 13 databases | §A |
| Required operator decisions recorded | done | §C |
| Four Step 3 defects corrected and tested | done | §D, 22 regression tests |
| Step 4 builder no longer refuses for missing approvals | done | `check_approvals()` returns `[]`; `require_approvals()` passes |
| Relevant test suites pass | **not all** | §6. Every remaining failure is pre-existing and classified there; none is caused by Level 1. |
| README and milestones reflect the actual status | done | §F |
| Level 1 handoff written | done | this file |
| Git commit created (and pushed) | see §5 and the final session message | |

---

## A. Backup (Task 1)
- **Tool:** `tools/level1_backup_checkpoints.py`.
- **Method:** SQLite online-backup API (`Connection.backup`), one read transaction per database, so the counts and the copy see one snapshot.
- **Source connections are read-only:**
  - The source is opened read-only (`mode=ro`) with `SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE`, so closing never merges or deletes a `-wal`.
  - A WAL-mode database with no `-wal` file is opened `immutable=1`, so no `-wal` or `-shm` is created.
  - The main file is never copied alone.
- **Copies are self-contained:** each copy is switched to `journal_mode=DELETE`, a single file.
- **Before and after:** the main file and `-wal` of every source are SHA-256 hashed. Any change aborts the run.
- **Destination:** `E:\classification\data_backup\20261210T213657+0530\` (410 MB).
  - **Copy this directory to another physical drive or cloud storage.** C:, D: and E: are one physical disk (V3-D8 evidence).
  - Location choice: the brief asks for a path "outside the repository tree" and names `data_backup/<timestamp>/`. CLAUDE.md allows writes only inside `E:\classification`, and the Git repository root is `E:\classification`. So the backup sits outside the `data/` tree and is git-ignored (`/data_backup/` added to `.gitignore`), but inside the project folder.
- **Manifest:** `backup_manifest.json` (SHA-256 `ba06aefc…cb6d`) and `backup_manifest.csv` (`ed3b3612…0c90`). Re-check with `python -B tools\level1_backup_checkpoints.py --verify data_backup\20261210T213657+0530`.

| Database | Tables | Rows (source = backup) | integrity_check | Source main SHA-256 | Source WAL |
|---|---:|---:|---|---|---|
| evapotranspiration.sqlite | 9 | 11,110 | ok | `5d10bd5b…` | 0 B |
| geographic_references.sqlite | 2 | 872 | ok | `29590990…` | 0 B |
| geographic_references_nationwide.sqlite | 2 | 1,786 | ok | `33f5f9ab…` | 0 B |
| groundwater.sqlite | 10 | 330,422 | ok | `c78020b2…` (before run 477 change) | none |
| groundwater_labels.sqlite | 4 | 12,642 | ok | `bef47a26…` | 0 B |
| groundwater_m2_sample.sqlite | 10 | 248 | ok | `ed1730a8…` | none |
| groundwater_revisit_R01.sqlite | 10 | 13 | ok | `12c3c71c…` | none |
| groundwater_revisit_R02.sqlite | 10 | 7,029 | ok | `fb4e6ca5…` | none |
| labels_nationwide.sqlite | 5 | 56,840 | ok | `046e5a89…` | none |
| labels_nationwide_lgd.sqlite | 2 | 62 | ok | `56aff077…` | 0 B |
| nwdp_bulk.sqlite | 6 | 2,440 | ok | `576df98a…` | none |
| nwdp_processing.sqlite | 6 | 779 | ok | `b3298ba2…` | 0 B |
| rainfall.sqlite | 8 | 350,117 | ok | `fb1a41c8…` | `959b59d4…` (4,140,632 B) |

- **The rainfall WAL is preserved.** The rainfall WAL holds the 6,842 WAL-only Kerala records. Its hash is the same before and after (`959b59d4…`, as recorded in Steps 3 and 4). The backup copy is 136,531,968 B, the main file's size plus the merged WAL pages.
- These are checkpoint *table rows*; the ~87 million observations live in `data/raw/`. Table-by-table counts are in the manifest.
- **Incident during the first attempt.** My first run opened the WAL-mode `labels_nationwide.sqlite`, which had no `-wal` file, with `mode=ro`. SQLite then created an empty `labels_nationwide.sqlite-wal` (0 bytes) and a `-shm`.
  - The source-fingerprint guard stopped the run.
  - The main file was byte-identical (`046e5a89…`), so no data changed.
  - I removed exactly those two new files (the 0-byte WAL and its index). Neither held data, and neither existed before.
  - I fixed the tool (`immutable=1` when no `-wal` exists) and re-ran from the start.
  - The incomplete first copy is kept as `data_backup/20261210T213609+0530_ABORTED_INCOMPLETE/`. It is not a valid backup and can be deleted on the operator's instruction.
  - The final run created and removed no file in `data/checkpoints/` (directory listing compared before and after).

### Raw archives that must be preserved (`data/raw/`, about 41 GB; not copied by Level 1)
| Folder | Files | Size |
|---|---:|---:|
| groundwater/collection | 163,079 | 21.7 GB |
| groundwater/revisit | 2,994 | 0.35 GB |
| groundwater/m2_sample | 60 | 6 MB |
| rainfall/collection | 206,657 | 0.59 GB |
| evapotranspiration/collection | 9,774 | 9 MB |
| nwdp/groundwater | 614 | 13.2 GB |
| nwdp/rainfall | 944 | 2.85 GB |
| geography (nationwide, official_boundaries, administrative_references, tls) | 2,648 | 0.50 GB |
| official_groundwater_assessments (35 source folders + nationwide + catalogue) | ~330 | 0.9 GB |

The operator's external copy should take both `data_backup\20261210T213657+0530\` and `data\raw\`. Optionally add `data\processed\`, `data\audit\` and `data\checkpoints\*-wal` if a full snapshot is wanted. The backup already contains the WAL content.

## B. Groundwater run 477 (Task 2)
- **Recorded ABANDONED** with `tools/level1_abandon_run_477.py --apply` at 2026-12-10T16:08:41Z. Details: `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md`.
- **Exactly one row changed.** All 10 tables were compared with the backup, and the only difference is `runs` row 477.
- **Checkpoint SHA-256:** `c78020b2…` → `a1b0286c7cf4c6e068ac721400f678f505d6b175ae7d3810e786a764b2b90d91`. `integrity_check` is ok.
- **Lock guard:** lock PID 16052 is now a reused PID (`conhost.exe`, started 20:50 IST, after the 09:46 IST lock). The tool compares process start time with lock time, so a real live owner would still block the change.
- **Nothing else touched:**
  - Window statuses are unchanged: RETRY_PENDING 556, PENDING 3,598, IN_PROGRESS 1, PARTIAL 1.
  - The lock file is kept.
  - Nothing was resumed and no request was sent. The 55 rainfall windows were not retried.

## C. Operator decisions recorded (Task 3)
- **File:** `config/step4_h12_operator_decisions.json` (SHA-256 `24231655…71d3`).
- **Approval stamp on every approved decision:** `approved_by` "Jaswanth (operator)" and `approved_on` 2026-12-10T21:39:59+05:30.
- **Audit block:** an `approval_record` block states that the session entered the operator's written instruction and decided nothing itself.

| ID | Status | Approved option |
|---|---|---|
| V3-D1 | APPROVED | `GGZ_NEGATIVE_AS_DEPTH_SIGN_CLASS_RESTRICTED` |
| V3-D3 | APPROVED | `PRE_APR_MAY_T2_POST_OCT_DEC_T2_PRE_BEFORE_POST` |
| V3-D5 | APPROVED | `TIER_A_GE90_PRIMARY_80_95_SENSITIVITY_NEVER_ZERO_FILL` |
| V3-D6 | APPROVED | `TIER_A_PRIMARY_TIER_B_SENSITIVITY_ONLY` |
| V3-D7 | APPROVED | `PIN_RECONCILED_FIVE_STATE_V1_20261209_V1_NO_RUN_477_RESUME` (+ run 477 disposition) |
| S4-D2 | APPROVED | `STRICT_POINT_IN_2017_BLOCK_POLYGON` |
| S4-D3 | APPROVED | `PER_MODE_STATION_MEDIAN_FEATURES_V1` |
| S4-D4 | APPROVED | `AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY` |
| V3-D4 | APPROVED | `GE4_PRIMARY_PLUS_SEPARATE_GE2_MANUAL_VARIANT` |
| V3-D2 | PENDING, default applies | `EXCLUDE_FROM_PRIMARY` |
| S4-D1 | PENDING, default applies | `DO_NOT_APPLY_KEEP_QUARANTINED` |
| V3-D8 | PENDING (not in the instruction) | — |

- **The builder's approval gate now passes:** `check_approvals()` returns `[]` and `require_approvals()` passes.
- **The feature table was not built** (Level 2).
- **Test change:** the Step 4 test that asserted "decision file is PENDING" now asserts the recorded approvals. A broken record (one decision reset to PENDING) is still refused.

## D. The four Step 3 defects (Task 4)
The status report (13:00 IST) listed these defects before Step 3 v2 (13:46–14:26 IST) had worked on them. Level 1 checked each against the current code and data and closed the gaps that remained.

| # | Defect | Found in current code | Level 1 action | Regression tests |
|---|---|---|---|---|
| 1 | Fixed 500 m cutoff applied to elevation | v2/v3 already apply the physical range [-10, 6000] m to MS4/MSL. Only the historical v1 script still has the 500 m rule (kept unchanged as provenance of the v1 outputs). **No per-station check existed.** | New `offline_followup/level1_gwl_robust_station_qa.py`, a per-station robust check (below). Audit flags only. | 5 |
| 2 | Rainfall duplicate conflicts | v2 quarantined conflict groups with both values. v3 records every conflicting dual morning report with all its values (4,307 days: RJ 4,278, MP 29; none malformed). **Gap:** the Step 4 reader kept the first row of any repeated station rain-day and silently dropped the second. | `step4_h12_dataset.stream_rain` now records every row of a repeated station rain-day (value, tier, file) and stops with `RainfallDuplicateConflict`. It never picks one, even when the values agree. On the real data this count is 0. | 4 |
| 3 | Leap-year denominator | Step 4 `window_days()` and v2/v3 use inclusive calendar windows, so 2025 = 366 days and the 90% threshold is 330 (365 days gives 329). The old M8 `level4_features` code (superseded, not the ADR-0017 H12 path) uses trailing 365-day windows; it was left unchanged and is not used by Step 4. | Verified, with regression tests that pin it. | 4 |
| 4 | Truncated Rajasthan rainfall export | Step 3 v2 already reran the full export offline from the checkpoint (`data/processed/rainfall/export_v2_20261210/`, 57,565,887 rows = checkpoint). | **No second export was run.** New `tools/level1_verify_rainfall_export.py` re-proved the Rajasthan output independently against the checkpoint. The truncated `collection/partitions.__building__` stays as evidence. | 5 |

### Defect 4 result
Reading the backup copy of the checkpoint, so the live file was not opened:
- **All 7 Rajasthan files pass:** bytes, SHA-256, full gzip decompression and row count all match the manifest.
- **Rows:** **17,258,005**, equal to `sum(pages.records)` over Rajasthan's COMPLETE windows (17,258,005).
- **No `.part` files** remain.
- **Output:** `logs/level1/rajasthan_export_verification.json`.

### Defect 1 audit result
- **Input:** the pinned export `reconciled_five_state_v1_20261209_v1`.
- **Rule:** per series (state, agency, mode, code, station), median ± 6 × max(1.4826·MAD, 0.5 m), on at least 10 physically plausible readings. Counts at k = 4 and 10 are also reported. Quality-flagged rows (the 627 CONFLICT_FLAGGED) are left out.
- **Outputs:**
  - `data/audit/level1_gwl_robust_station_qa_20261210/gwl_station_robust_qa.csv.gz` (33,003 series; SHA-256 `b0dcd191…a327`);
  - `gwl_robust_qa_summary.json` (`e68ea864…e7f1`).

| Code / mode | Series (assessed / too short) | Plausible readings | Robust-flagged (k=6) |
|---|---|---:|---:|
| MS4 Telemetric | 394 (388 / 6) | 1,163,723 | 21,809 |
| GGZ Telemetric | 6,246 (6,187 / 59) | 26,350,895 | 505,416 |
| GGZ Manual | 61 (61 / 0) | 197,975 | 8,506 |
| HGZ Manual | 21,194 (6,099 / 15,095) | 150,955 | 675 |
| HGZ Telemetric | 2,853 (595 / 2,258) | 16,095 | 85 |
| MSL Manual / Telemetric | 1,180 / 1,075 (all too short) | 21 / 15 | 0 |

- **The defect is confirmed.** **369,069** MS4 readings are above 500 m (the rows the v1 rule rejected), and the per-station check flags only **7,701** of them. The other 361,368 are normal plateau levels.
- **Use is restricted.** The flags are recorded only and change no feature. Neither the export, nor Step 3 outputs, nor the operator-approved Step 4 dictionary v1 changes.
- **Proposed decision L1-D1 (not decided):** whether Step 4 should drop k=6 robust outliers from its GWL station medians, as a separately reported sensitivity first.
- The depth ceiling of 500 m below ground (GGZ/HGZ) is a physical limit on depth and stays.

### Step 4 unchanged by the defect 2 change
- I re-ran `python -B -m offline_followup.step4_h12_dataset qa --out <scratchpad>`.
- 11 of 12 published Step 4 outputs are byte-identical to `data/audit/step4_h12_20261210/provenance_manifest.json`.
- The twelfth, `step4_qa_summary.json`, differs only in `generated_utc`.
- `inputs_unchanged: true`.

## E. Regression tests added
`offline_followup/tests/test_level1_regressions.py`, 22 tests, all on synthetic fixtures in temporary directories (no production file, no network):
- defect 1: 5;
- defect 2: 4;
- defect 3: 4;
- defect 4: 5;
- backup tool: 1 (WAL-only rows copied, a WAL-mode database without a WAL file gets no new file, the source is unchanged, a corrupted backup is detected);
- run 477 lock guard: 3 (reused PID, live owner, no lock).

## F. Documentation (Task 6)
- **README.md:**
  - Removed the stray line. It was `# ML` written in UTF-16 (NUL bytes) at the end of a UTF-8 file, which made the file read as binary.
  - Replaced "Production-grade" with "research pipeline … no model trained yet".
  - Added a "Where the project stands" section (data collected, backup, run 477, no model trained).
  - Updated the milestone table.
  - Recorded the run 477 exception to checkpoint immutability.
  - Added the Level 1 verification commands.
  - README had no literal "no data has been collected" sentence. The outdated status claims (M3 in progress, M4–M12 not started, "production-grade") were the stale content, and they are corrected.
- **MILESTONES.md:**
  - Structure M0–M12 is kept.
  - New statuses: M4, M5, M6, M7 REVIEW PENDING; M8 IN PROGRESS; M3 stays IN PROGRESS (3,598 PENDING and 556 RETRY_PENDING windows mean its acceptance criterion is not met).
  - Each changed section has a dated "Level 1 status update" bullet with evidence. All history is kept.
- **config/project.json:**
  - `current_milestone` M3 → M8.
  - Statuses changed to match MILESTONES.md: M4–M7 REVIEW PENDING, M8 IN PROGRESS. `verify_m0` requires the two to agree, and that milestones after the current one are NOT STARTED.
  - Semantically these are the only changes. The array layout was expanded (one item per line), which is cosmetic.
  - `collection_status` still reads NOT STARTED, because `verify_m0` and `test_m0_foundation` hard-code that M0-era invariant (open item §7).
- **tools/tests/test_m0_foundation.py:** `test_milestones_md_mismatch_detected` tampered with the M4 row, which pinned M4 = NOT STARTED. It now tampers with M9, the first row still NOT STARTED, and checks the same detection.

## 2. Files created
| Path | Purpose |
|---|---|
| `tools/level1_backup_checkpoints.py` | Validated online backup and `--verify` (SHA-256 `f9e540c1…dd5`) |
| `tools/level1_abandon_run_477.py` | Guarded one-row run 477 disposition (`b2c6a0d2…c6be`) |
| `tools/level1_verify_rainfall_export.py` | Offline export-versus-manifest-versus-checkpoint verifier (`51298aad…df1`) |
| `offline_followup/level1_gwl_robust_station_qa.py` | Per-station robust GWL audit (`2f31a2b5…092a`) |
| `offline_followup/tests/test_level1_regressions.py` | 22 regression tests (`8cccef0f…808f`) |
| `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md` | Run 477 note (`3846a7c1…6e10`) |
| `docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md` | This handoff |
| `data_backup/20261210T213657+0530/` (git-ignored) | Validated backup and manifests |
| `data/audit/level1_gwl_robust_station_qa_20261210/` (git-ignored) | Robust QA outputs |
| `logs/level1/` (git-ignored) | Run logs, test logs, Rajasthan verification |

## 3. Files modified
| Path | Change |
|---|---|
| `data/checkpoints/groundwater.sqlite` | One row: run 477 → ABANDONED (operator-authorized) |
| `config/step4_h12_operator_decisions.json` | Operator approvals recorded |
| `config/project.json` | current_milestone M8; M4–M7 REVIEW PENDING; M8 IN PROGRESS |
| `MILESTONES.md`, `README.md` | Status corrections (§F) |
| `.gitignore` | `/data_backup/` |
| `offline_followup/step4_h12_dataset.py` | Conflict-aware duplicate rain-day handling (`RainfallDuplicateConflict`, `rain_duplicate_report`) |
| `offline_followup/tests/test_step4_h12_dataset.py` | Live-decision test now asserts the recorded approvals |
| `tools/tests/test_m0_foundation.py` | Tamper row M4 → M9 |

## 4. Files removed
| Path | Reason |
|---|---|
| `data/checkpoints/labels_nationwide.sqlite-wal` (0 bytes) and `-shm` | Created by the aborted first backup attempt seconds earlier; no data; restores the original state (§A) |

No source data, raw archive, export or earlier versioned output was removed or overwritten.

## 5. Commands executed (key)
```text
tools/level1_backup_checkpoints.py                         -> exit 1 (first run, guard stopped it: new empty -wal)
tools/level1_backup_checkpoints.py                         -> exit 0 (13 databases; integrity ok; counts match; sources unchanged)
tools/level1_abandon_run_477.py --dry-run / --apply        -> exit 0 / exit 0 (1 row)
offline_followup.level1_gwl_robust_station_qa              -> exit 0 (33,003 series)
tools/level1_verify_rainfall_export.py --state Rajasthan   -> exit 0 (17,258,005 = checkpoint)
offline_followup.step4_h12_dataset qa --out <scratchpad>   -> exit 0 (11/12 identical; 1 differs only in timestamp)
```

## 6. Tests performed and actual results
Run on 2026-12-10, 21:47–22:30 IST, with `.venv\Scripts\python.exe -B -m unittest discover -s <suite> -t . -v`. Logs: `logs/level1/test_runs/` (first full run), `logs/level1/test_runs_after_fix/` (rerun after the M3 correction).

| Suite | Exit | Tests run | Result | Notes |
|---|---|---:|---|---|
| `offline_followup/tests` | 0 | 155 | **OK** | Includes the 22 new Level 1 regression tests and the 30 Step 4 tests |
| `level2_rainfall/tests` | 0 | 27 | **OK** | Includes the isolated approval-refusal sandbox tests |
| `level3_evapotranspiration/tests` | 0 | 28 | **OK** | The "REFUSED … not approved" line is expected test output |
| `level4_features/tests` | 0 | 33 | **OK** (22 skipped) | Skips are pre-existing (`.venv_geo`-only tests) |
| `level4_geography/tests` | 0 | 35 | **OK** | |
| `level4_labels/tests` | 0 | 63 | **OK** | |
| `offline_preparation/tests` | 0 | 22 | **OK** | |
| `gec_labels/tests`, `model3_classification/tests` | 1 | 0 | not importable | Both folders are empty (no tests, no `__init__.py`). Pre-existing. |
| `level1_groundwater/tests` (full, before the M3 fix) | 1 | 589 | 6 failures | 2 (test_w phase-A, test_y production-flag) first failed on the Level 1 M3 change and now fail only on pre-existing item 5; the other 4 are pre-existing (below) |
| `level1_groundwater` `test_w` + `test_y` (after the M3 fix) | 1 | 64 | 4 failures | All pre-existing (below) |
| `tools/tests` (first run) | 1 | 119 | 5 failures + 2 errors | 2 were caused by Level 1 and are fixed: the M3 allowance test (M3 status) and `test_milestones_md_mismatch_detected` (M4 tamper row) |
| `tools/tests` (after the fix) | 1 | 119 | 3 failures + 2 errors | All pre-existing (below) |
| `tools/verify_m0.py` (after the fix) | 1 | — | 17 PASS, 2 FAIL | Both FAILs pre-existing. "MILESTONES.md matches config: current M8" **PASS**. |

**Pre-existing failures:** none caused by Level 1, and none hidden. The project already had each of these before this session:
1. **`tools.tests.test_m1_audit` RF14 and GW20 (2 errors):** `E:\Aqua\data\raw\agriculture_historical\*.csv` no longer exist (legacy read-only folder; reported in Step 4 too).
2. **`test_repository_root_and_no_remotes` and the verify_m0 "no git remotes" FAIL:** the remote `origin` (`github.com/Jaswanth251106/ML`) was configured outside this session. The M0 rule says "no remotes".
3. **`test_no_collected_data_in_project`, the verify_m0 "no collected data…" FAIL and `test_verify_m0_reports_pass`:** the `.venv_geo/` tree (numpy/scipy DLLs) inside the project, plus collected data, trip M0-era invariants.
4. **`test_g_workspace…no_subprocess_or_legacy_execution`:** `level1_groundwater/collect_nationwide.py` uses `subprocess` (collection week, awaiting review).
5. **`test_s_m3_safeguards…real_register_has_no_active_record` (42 ≠ 36) and three `test_w`/`test_y` tests asserting the recorded Phase A authorization state** (`…tripwire_flag_and_m3_status…`, `…phase_a_draft_revision…`, `…production_flag_and_register…`): `config/m3_authorizations.json` has more ACTIVE authorizations (Odisha C1, TN and others added in the collection week) than the reviewed Phase A record these tests pin. The file is unchanged since its commit (last modified 2026-12-09 12:29). The tripwire test reaches this assertion only while M3 is IN PROGRESS, which is the original committed state.
6. **`test_x…revisit_plan…`:** `revisit-plan` correctly refuses because `groundwater_revisit_R01.sqlite` and `data/raw/groundwater/revisit/R01` exist without a round record (collection week, 9 Dec). Confirmed by running the test body directly.
7. **`test_y…only_the_transport_module_imports_a_network_library`:** network imports found in `.venv_geo/` (pip), `level4_labels/src/official_sources.py`, `level_nwdp_bulk/download.py` and `level3_evapotranspiration/src/et_client.py` (pre-existing modules).

The full `level1_groundwater` suite (22 minutes) was not re-run after the M3 correction. Only `test_w` and `test_y` were re-run, because they read the M3 status. The other failing tests (items 4–6) do not read M3's status.

**Caused by Level 1 and fixed in this session:**
- Setting M3 to REVIEW PENDING broke three tests that pin M3 = IN PROGRESS. M3 was put back to IN PROGRESS, which is also the accurate status: its acceptance criterion is unmet.
- `test_milestones_md_mismatch_detected` pinned M4 = NOT STARTED; its tamper row moved to M9.

## 7. Blockers and open items
1. **The external copy is the operator's job.** Copy `data_backup\20261210T213657+0530\` and `data\raw\` to another physical drive or cloud storage. Level 1 cannot reach another device.
2. **The `collection_status` field** in `config/project.json` says NOT STARTED, which is untrue. `tools/verify_m0.py` and `test_m0_foundation` enforce it as an M0 invariant, so correcting it needs an ADR and a verifier change (M0 is REVIEW PENDING).
3. **M3 open windows:** 3,598 PENDING and 556 RETRY_PENDING. They need an operator decision: record them as not collected, or authorize collection.
4. **Proposed decision L1-D1:** whether Step 4 should use robust outlier flags (sensitivity first).
5. **Pre-existing test failures** (§6) need owners: M1 legacy files missing under `E:\Aqua`; the `.venv_geo` tree inside the project trips M0 and transport checks; the git remote `origin` conflicts with the M0 "no remotes" rule; and so on.
6. **Step 4** itself still needs its independent verification, and Level 1 does not replace it.
7. `data_backup/20261210T213609+0530_ABORTED_INCOMPLETE/` can be deleted on the operator's instruction.

## 8. Pending tasks
- Independent verification of Level 1 (`docs/milestone_reports/LEVEL1_VERIFICATION.md`, fresh session).
- Level 2 is **not** started and needs the operator's authorization after verification.

## 9. Next recommended action
1. Run the fresh verification session.
2. Make the external copy.
3. Decide items 2–4 of §7.

## 10. Changes requiring independent review
- **Backup:**
  - integrity and counts: `--verify`, plus independent `PRAGMA integrity_check` and table counts against the live sources;
  - rainfall WAL hash unchanged;
  - the `labels_nationwide` incident and its cleanup.
- **Run 477:** one-row diff against the backup.
- **Decisions file** against the brief.
- **Defects:**
  - defect 2 code change and its no-change proof on real data;
  - defect 1 rule and parameters;
  - defect 3 tests;
  - defect 4 verifier and counts.
- **Status changes:** MILESTONES/project.json (including keeping M3 IN PROGRESS) and the `test_m0_foundation` tamper-row change.
- **No unauthorized source change:** `data/raw`, exports, Step 2–4 outputs and other checkpoints unchanged.
