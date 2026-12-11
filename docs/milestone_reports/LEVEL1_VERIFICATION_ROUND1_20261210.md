# Independent Verification Report — Level 1: Secure and Unblock

## 1. Summary
- **Milestone ID:** Level 1 (operator roadmap "Secure and Unblock"; implementation commit `18cd5c0`)
- **Responsible session:** separate Claude Code verification session (fresh; did not implement Level 1)
- **Role:** verification (ADR-0013). Read-only, except for writing this report.
- **Date and time:** 2026-12-10, about 22:35–23:15 IST (+05:30)
- **Inputs reviewed:**
  - `docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md` and `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md`;
  - `git show 18cd5c0` (15 files);
  - CLAUDE.md, AGENTS.md, MILESTONES.md, `config/project.json`, ADR-0013, ADR-0017, the Step 3 v3 and Step 4 registers and reports;
  - the checkpoints, the backup, the exports and the audit outputs themselves.
- **Resulting milestone status:** unchanged. This report recommends; the user authorizes. M3 stays IN PROGRESS. No status file was edited.

---

## A. Executive verdict

**CONDITIONAL PASS**

### What is verified
Level 1 did what it claims on its core tasks:
- every checkpoint has a logically complete, integrity-checked backup that includes the 6,842 WAL-only Kerala records;
- run 477 was changed in exactly one row, in three columns;
- the nine approvals are recorded exactly as recommended;
- the four Step 3 defects are corrected or proven, and I reproduced the key numbers with independent code;
- no source observation, raw file or published release changed.

### Why it is not a full PASS
1. **No independent physical copy exists.** C:, D: and E: are partitions of one NVMe disk, and no external or cloud copy exists. The external-backup requirement is **FAIL**. This is an operator action, not an implementation defect.
2. **42 M3 collection authorizations are still ACTIVE.** This includes `M3-D-NAT-26-RAJASTHAN-C1`, the authorization run 477 ran under. Yet README says "no further collection is authorized", and V3-D7 says "Do not attempt new groundwater collection". Six of these authorizations were never reviewed into the recorded Phase A state; four tests flag exactly this.
3. **Documentation and status problems remain:**
   - M5 is REVIEW PENDING although its own acceptance criterion (a verified ET definition) is unmet;
   - the legacy read-only references `E:\Aqua` and `E:\MODEL` are in the Recycle Bin (since 2026-12-03), which the handoff describes only as "missing files";
   - `verify_m1.py` crashes.
4. **The Step 4 builder has gaps for Level 2:**
   - It builds only the primary table.
   - The approved V3-D4 (two-reading Manual) and S4-D4 (GWL-only) variants are neither built nor gated.
   - Step 4's own independent verification is still outstanding, and its code has changed since its audit release.

---

## B. Verified Level 1 deliverables

| # | Requirement | Verdict | Evidence (§) | Fix before Level 2? |
|---|---|---|---|---|
| 1 | Checkpoint backups complete | **PASS** | §C.1: 13 of 13 sources have backups | No |
| 2 | SQLite backup integrity | **PASS** | §C.2: integrity, hashes, counts and row-level diff | No |
| 3 | External physical backup | **FAIL** | §C.4: none exists; one physical disk | **Yes (operator action)** |
| 4 | Run 477 abandonment | **PASS** | §D: one row and three columns differ | No |
| 5 | Operator decisions | **PASS** | §E: 9 APPROVED, 3 PENDING | No |
| 6 | Groundwater elevation correction | **CONDITIONAL PASS** | §F.1: reproduced exactly; flags only; the method needs scientific review before any use | No (L1-D1 is separate) |
| 7 | Rainfall conflict handling | **CONDITIONAL PASS** | §F.2: refuses correctly; 0 duplicates in real data; evidence limited to an exception message | No |
| 8 | Leap-year correctness | **PASS** | §F.3 | No |
| 9 | Rajasthan export validity | **PASS** | §F.4: independent hash, gzip and row count | No |
| 10 | Regression tests | **PASS** | §G: 22 of 22, behavioural | No |
| 11 | Full test-suite status | **CONDITIONAL PASS** | §H: every failure predates Level 1; several are real governance signals; one new flaky failure | Partly (§L) |
| 12 | Documentation and milestones | **CONDITIONAL PASS** | §I | Partly (§L) |
| 13 | Git commit and push | **PASS** (push inferred locally) | §J.1 | No |
| 14 | Raw-data preservation | **PASS** | §J.2 | No |
| 15 | Step 4 approval-gate readiness | **CONDITIONAL PASS** | §E.2 | Yes, as part of Level 2 scope |

**Totals:** 9 PASS, 5 CONDITIONAL PASS, 1 FAIL (15 requirements).

---

## C. Backup integrity and remaining external protection

**Safety method.** I never opened a live checkpoint with SQLite:
- I SHA-256-fingerprinted every `data/checkpoints` main, `-wal` and lock file at the start and the end;
- I byte-copied each main file and its WAL to a scratch directory on C: and ran every logical query against those copies;
- I opened the backup files with `mode=ro&immutable=1`;
- I deleted the scratch copies afterwards.

**Fingerprints.** Start and end are identical for all 21 files, and the directory listing is identical. My session changed nothing.

### C.1 Completeness and method
- **Database set:** the 13 `*.sqlite` sources equal the 13 files in `data_backup/20261210T213657+0530/checkpoints/` and the 13 manifest entries.
- **Method:** the manifest reads "sqlite3 online-backup API from mode=ro source with NO_CKPT_ON_CLOSE; copy set to journal_mode=DELETE". This is the official backup API, which the brief allows. Every backup reports `journal_mode=delete`.
- **Reading the tool** (`tools/level1_backup_checkpoints.py`):
  - one read transaction covers both the counts and the copy;
  - `immutable=1` is used only when no `-wal` exists;
  - the source fingerprint is compared before and after each copy.
- **Size:** 429,596,672 B, which is 410 MiB, matching the "410 MB" reported.

### C.2 Integrity, hashes and logical equality
Results (scratchpad `verify_backup.py` and `diff_all.py`, exit 0):

| Check | Result |
|---|---|
| Backup SHA-256 = manifest `backup_sha256` | 13 of 13 |
| `PRAGMA integrity_check` on the backup | `ok` 13 of 13 |
| Backup table counts = manifest source counts = manifest backup counts | 13 of 13 |
| Backup table counts = current source counts (main + WAL copy) | 13 of 13 (row totals as in the handoff table: 11,110 / 872 / 1,786 / 330,422 / 12,642 / 248 / 13 / 7,029 / 56,840 / 62 / 2,440 / 779 / 350,117) |
| Schema (`sqlite_master`) equal, backup vs current source | 13 of 13 |
| Row-level `EXCEPT` both ways, every table | **0 differences in 12 databases**; `groundwater.sqlite`: `runs` 1 row each way (run 477), nothing else |
| Current source main and WAL SHA-256 = manifest `source_fingerprint_before` | 12 of 13. `groundwater.sqlite` differs (`c78020b2…` → `a1b0286c…`), as expected after run 477 |

### C.3 The 6,842 WAL-only Kerala records
The metric used by the earlier Step 2/3 v2 verification is `sum(pages.records)` over windows with status `COMPLETE`, by state.

| Read | Total | Kerala |
|---|---:|---:|
| Main file only (`immutable=1`, WAL ignored) | 57,559,045 | 4,749,534 |
| Backup copy | **57,565,887** | **4,756,376** |

- The difference is exactly **6,842**, all Kerala.
- The WAL holds 9 pages (5,889 page records) and changes 11 Kerala windows (10 to COMPLETE, 1 to SPLIT).
- The other states are identical.
- **The backup contains the WAL-only records.**

### C.4 Timing: "byte-identical" and "one row modified"
The handoff makes two statements that look inconsistent. Both are true; they refer to different moments.

| Time (IST) | Event | Evidence |
|---|---|---|
| 21:36:57–21:37:22 | Backup run. Every source hashed before and after its copy; none changed (`all_sources_unchanged: true`). | manifest `created_at`; backup `runs` row 477 = `RUNNING`, `ended_utc` NULL |
| 21:38:41 (16:08:41Z) | Run 477 set ABANDONED. `groundwater.sqlite` changes from `c78020b2…` to `a1b0286c…`. | current row 477; file mtime 21:38:41 |
| 21:39:59 | `approved_on` stamped on the decision records | decisions file |

- "Byte-identical" covers the backup window.
- The one-row change came about 80 s later, against a backup that already held the pre-change state.
- The backup therefore holds the database contents from before the abandonment.
- **The backup is the pre-Level-1 groundwater state, and the live database differs from it only in `runs` row 477.**

### C.5 External backup status — FAIL
- **One disk:** `Get-PhysicalDisk` shows one device, a WD PC SN5000S 512 GB NVMe. C:, D: and E: are partitions 3, 4 and 5 of disk 0. No removable or second disk is attached.
- **No copy found:** no copy of the backup was found on D: or under the OneDrive folder. The Git remote holds code only.
- **Required operator action:** copy `data_backup\20261210T213657+0530\` (410 MiB) and `data\raw\` to another physical device or cloud storage. `data\raw\` holds about 41 GiB (≈44 GB decimal), 385,000+ files.
- **Until that copy exists, there is no disaster-recovery protection.**

---

## D. Groundwater run 477 findings

Sources: `tools/level1_abandon_run_477.py` (static review), the backup, and a byte copy of the live checkpoint.

| Check | Result |
|---|---|
| Run 477 status | `ABANDONED`. `ended_utc` 2026-12-10T16:08:41.714280Z. `notes` cites V3-D7 Option C and the handoff. |
| Intended record updated | Yes. Same `command`, `started_utc`, `config_sha256`, `args_json` (authorization `M3-D-NAT-26-RAJASTHAN-C1`). Only `status`, `ended_utc` and `notes` differ from the backup row. |
| Other rows and tables | `EXCEPT` both ways over all 10 tables: only `runs` 477 differs. No row added or deleted (counts equal). |
| Windows unchanged | IN_PROGRESS 1, PARTIAL 1, PENDING 3,598, RETRY_PENDING 556, REVIEW_REQUIRED 4, SPLIT 5,219, VERIFIED_COMPLETE 24,311, VERIFIED_EMPTY 10,454. Same as the backup. |
| Observations not deleted | `pages`, `attempts`, `errors` and `status_history` are identical to the backup. Run 477 keeps 18 attempts, 4 errors and 594 history rows. |
| No request sent | Run 477's last attempt was at 04:22:20Z (09:52 IST), and that is also the global maximum of `attempts.requested_utc`. Rainfall's last request was at 03:45:18Z. No raw file changed after 09:53 IST (§J.2). |
| No new run started | Max `run_id` is 477 in both backup and live. No `RUNNING` run exists. Run status counts: ABANDONED 1, BUDGET_EXHAUSTED 401, CIRCUIT_OPEN 23, COMPLETED 16, FAILED_WORK_REMAINS 31, INTERRUPTED 5. |
| Lock file | `pid=16052 acquired=2026-12-10T04:16:01Z`, kept unchanged (47 B, mtime 09:46:01). |
| Compatible with V3-D7 | Yes. The pinned export is untouched (§J.3). The run was not resumed. |
| M3 status | IN PROGRESS in both MILESTONES.md and project.json. No open nationwide work is marked complete. |

**Tool observations (Low):**
- `--dry-run` opens the checkpoint with a write-capable `sqlite3.connect(DB)`. It performs no write, and the database is in rollback-journal mode, but a read-only URI would be safer.
- `backup_has_checkpoint()` accepts *any* manifest with a valid groundwater entry. It does not bind to the current file's fingerprint.
- The `--apply` path has no fixture test. Only the lock guard is tested.

---

## E. Operator approval verification

### E.1 Decision records (`config/step4_h12_operator_decisions.json`, SHA-256 `24231655…71d3`)
- **Diff:** `git show 18cd5c0` shows that only `status`, `approved_option`, `approved_by` and `approved_on` changed, plus the new `approval_record` block and V3-D7's `run_477_disposition`.
- **Unchanged:** the option lists and `recommended_option` values are unchanged from the Step 4 release.

| ID | status | approved_option | = recommended | approved_by / approved_on |
|---|---|---|---|---|
| V3-D1 | APPROVED | GGZ_NEGATIVE_AS_DEPTH_SIGN_CLASS_RESTRICTED | yes | Jaswanth (operator) / 2026-12-10T21:39:59+05:30 |
| V3-D3 | APPROVED | PRE_APR_MAY_T2_POST_OCT_DEC_T2_PRE_BEFORE_POST | yes | same |
| V3-D5 | APPROVED | TIER_A_GE90_PRIMARY_80_95_SENSITIVITY_NEVER_ZERO_FILL | yes | same |
| V3-D6 | APPROVED | TIER_A_PRIMARY_TIER_B_SENSITIVITY_ONLY | yes | same |
| V3-D7 | APPROVED | PIN_RECONCILED_FIVE_STATE_V1_20261209_V1_NO_RUN_477_RESUME | yes | same |
| S4-D2 | APPROVED | STRICT_POINT_IN_2017_BLOCK_POLYGON | yes | same |
| S4-D3 | APPROVED | PER_MODE_STATION_MEDIAN_FEATURES_V1 | yes | same |
| S4-D4 | APPROVED | AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY | yes | same |
| V3-D4 | APPROVED | GE4_PRIMARY_PLUS_SEPARATE_GE2_MANUAL_VARIANT | yes | same |
| V3-D2 | **PENDING** | null (default EXCLUDE_FROM_PRIMARY) | — | null |
| S4-D1 | **PENDING** | null (default DO_NOT_APPLY_KEEP_QUARANTINED) | — | null |
| V3-D8 | **PENDING** | null | — | null |

**Compatibility with ADR-0017:**
- The 12-month window is unchanged (1 April T-2 to 31 March T-1), as is the cutoff C(T).
- GEC labels remain the target; extraction-stage values are not features.
- Tier A and Tier B geography are kept separate (BLOCK only).
- Rainfall uses ≥90% coverage and is never zero-filled.
- GWL depth and elevation are separated, and Manual and Telemetric modes are separated.
- ET stays disabled.

No approval conflicts with the ADR.

**Low:**
- `approved_on` is the recording time. It is 78 s *after* the run 477 write that V3-D7 authorizes. The authority is the operator's brief, which the `approval_record` block quotes. I cannot see the brief independently, so this is accepted as recorded.

### E.2 Step 4 approval gate (`offline_followup/step4_h12_dataset.py`)
I probed the gate with my own script (in-memory dictionaries and temporary files; no build of real data).

| Case | Result |
|---|---|
| Live file | `check_approvals()` returns `[]`. Gate passes. |
| Missing mandatory record; `status` "approved" (lowercase); wrong option; blank or None `approved_by`; None or garbage `approved_on`; empty file; `decisions` as a list | **Refused** (problem list, or an exception that fails closed) |
| Missing file; invalid JSON; empty `decisions` | **Refused** (`ApprovalMissing` / `JSONDecodeError`) |
| File sets `mandatory_for_build=false` on V3-D3 | Still gated. The gate uses its own `MANDATORY_FOR_BUILD` constant, so the file cannot bypass it. |
| `build_feature_table` with pending decisions | `ApprovalMissing` raised **before** any data is read. Output directory not created. |
| Naive `approved_on` ("2026-12-10") or a 2099 date | **Passes** (Low: the documented "with offset" rule is not enforced) |
| V3-D4 or S4-D4 reset to PENDING / NOT_AUTHORIZED | **Passes.** These decisions are not gated. |
| Training libraries imported by the module | None. The gate cannot trigger training. |

**Variant separation:**
- The primary table requires `primary_ge4_same_cycle` and `sign_restricted`.
- `v3.check_feature_codes` raises on MS4, MSL or an unknown code, so elevation cannot enter the primary features silently.
- The ge2 and GWL-only variants exist only as candidate *flags*:
  - `sensitivity_joint_manual_ge2_variant`;
  - `sensitivity_gwl_only_eligible_NOT_AUTHORIZED`. This name is now stale, because S4-D4 is APPROVED.
- `build` writes only `h12_feature_table_gwl_rf_primary.csv.gz`.
- **The variants are therefore separate, but neither is built nor gated** (Medium, Level 2 scope).

---

## F. Step 3 defect-correction verification

### F.1 H1 — groundwater elevation QA (`offline_followup/level1_gwl_robust_station_qa.py`)
- **Elevation:** the active QA path no longer uses a 500 m elevation cutoff. Elevation (MS4/MSL) uses `v2.validate_elevation_value`: sentinels and non-finite values are invalid, values below -10 m are invalid, and values above 6,000 m are invalid.
- **Depth:** depth (GGZ/HGZ) keeps the physical ceiling |v| > 500 m and rejects 0. Depth and elevation are separate.
- **The rule:** for each series (state, agency, mode, code, station), with n ≥ 10 plausible readings, a reading is flagged when it lies outside median ± 6·max(1.4826·MAD, 0.5 m). Quality-flagged rows are excluded.
- **Independent reproduction.** I wrote my own numpy implementation (scratchpad `robust_indep.py`) over all 44 pinned partitions:

| Quantity | Implementation | Mine |
|---|---:|---:|
| MS4 readings above 500 m | 369,069 | **369,069** |
| …of which robust-flagged (k=6) | 7,701 | **7,701** |
| MS4 Telemetric plausible / flagged | 1,163,723 / 21,809 | same |
| GGZ Telemetric plausible / flagged | 26,350,895 / 505,416 | same |
| GGZ Manual | 197,975 / 8,506 | same |
| HGZ Manual / Telemetric flagged | 675 / 85 | same |
| Quality-flagged GGZ rows excluded | 627 | 627 |

  Series counts differ only by definition: the implementation also lists series that have no plausible reading.
- **Use is restricted:**
  - the summary records `"use": "AUDIT_FLAGS_ONLY_NOT_APPLIED_TO_FEATURES"`;
  - Step 4 does not import the module;
  - the GWL export, Step 3 and Step 4 hashes are unchanged (§J.3);
  - the flags are not described as training exclusions anywhere.
- **Scientific caveat (Medium, for L1-D1).** The median and MAD are pooled over a multi-year series, with no trend or seasonal adjustment. Stations with strong secular decline, or a large seasonal amplitude, can be flagged at their extremes. GGZ Telemetric has 1.9% of readings flagged. **Before these flags affect eligibility, the method itself needs scientific review and an operator decision (proposed L1-D1).** It should not be adopted on the strength of the counts.

### F.2 H2 — rainfall duplicates (`stream_rain`, `RainfallDuplicateConflict`)
- **Detection:** every repeated (state, agency, station, rain_day) is detected. The key is recorded before any other filter runs.
- **No silent choice:** the run stops after the full pass, so neither value is used and the first one is not kept silently.
- **Identical versus conflicting:** both are refused. The report labels each key with `value_conflict` and gives per-key rows (value, tier, file). This is safe, not silent.
- **Upstream preservation:** v3 already excludes conflicting dual morning reports (4,307 station-days, per the v3 manifest) and preserves all their values in `rainfall_daily_exclusion_manifest.csv.gz`.
- **Real data:** my own scan of the v3 daily partitions found **0 duplicate station rain-days** in 1,096,160 rows. The tier counts are A 1,048,104 and B 48,056, equal to the v3 manifest. A Level 2 build is therefore not stopped by this check today. It would stop, safely, only if the input changed.
- **Tiers:** the Tier A / Tier B rules still hold: `primary_eligible`, the tier flag, the 08:30 period and verified-zero checks are unchanged. Only Tier A days count toward coverage.
- **Low:** the evidence for a Step 4 duplicate lives only in the exception text, truncated to 20 keys, and is not written to a file.

### F.3 H3 — leap year
- **Window:** `v3.h12_window(2025)` = 2023-04-01 to 2024-03-31. It contains 29 February 2024, so `window_days(2025)` = 366. Target years 2022–2024 have 365 days.
- **Thresholds:** `coverage_threshold_days` = ⌈0.9 × 366⌉ = **330** (it would be 329 for a 365-day year). The 80% and 95% thresholds are 293 and 348.
- **Actual dates:** `rain_station_features` counts actual accepted Tier A dates inside the window. Completeness is days / `window_days(t)`.
- **Tests:** the regression tests cover 2022–2025 lengths, 330 days passing and 329 failing for 2025, 329 passing for 2023, and 29 February.
- **Cutoff unchanged:** `cutoff(t)` is the window end, and the commit diff does not touch the cutoff or the label-availability code.
- **Superseded code:** the old M8 `level4_features` code still uses trailing 365-day windows. It is not on the ADR-0017 path (Low; do not reuse it).

### F.4 H4 — Rajasthan rainfall export
- **Static review:** `tools/level1_verify_rainfall_export.py` reads the backup checkpoint by default and checks bytes, SHA-256, complete gzip decompression, line count, the checkpoint total and leftover `.part` files.
- **Independent check:** I hashed, fully decompressed and counted the files myself:
  - 7 of 7 Rajasthan files match the manifest (bytes, SHA-256, rows);
  - the total is **17,258,005**, equal to the Rajasthan COMPLETE `pages.records` in the backup (§C.3 query);
  - no `.part` files remain;
  - all 35 export files match their manifest hashes. The total is 57,565,887 rows, equal to the checkpoint.
- **Lineage:**
  - MPS v2 was built from `data/checkpoints/rainfall.sqlite` (its `export_manifest.json` names `source_checkpoint`);
  - v3 daily was built from MPS v2 (23 of 23 input hashes match);
  - Step 4 uses v3 daily (23 of 23 match);
  - no code on this path references the truncated `data/processed/rainfall/collection/partitions.__building__`, which stays as evidence only.
- **Sufficiency:** proving the existing v2 export against its manifest and the checkpoint is sufficient for the Level 1 requirement. A re-export would create the same rows from the same checkpoint and adds no evidence.

---

## G. Regression-test verification
- **File:** `offline_followup/tests/test_level1_regressions.py` (SHA-256 `8cccef0f…808f`, as reported).
- **Re-run:** `.venv\Scripts\python.exe -B -m unittest offline_followup.tests.test_level1_regressions -v` gives **exit 0, Ran 22, OK**.
- **The tests exercise real behaviour.** Every test calls production functions on synthetic temporary fixtures:
  - robust summary and flagging;
  - stream exclusion;
  - `stream_rain` raising on conflicting and identical duplicates;
  - `rain_station_features` at 329 and 330 days;
  - `verify_state` against truncated gzip, wrong row totals and `.part` files;
  - `run_backup` on a real WAL database, with a source-unchanged check and corruption detection;
  - the lock-guard logic.

  Only the leap-year *length* assertions are hard-coded, and those are definitional.
- **Approval tests:** invalid and missing approvals are covered in `test_step4_h12_dataset.ApprovalGateTests` (pending, wrong option, empty `approved_by`, and the live file with a broken copy).
- **Gaps (Low):**
  - `test_dead_pid_is_not_an_owner` actually tests "no lock file", not a dead PID;
  - the run 477 `--apply` path is untested;
  - there is no test for an offset-less or future `approved_on`.

---

## H. All remaining test failures, classified individually

All commands use `.venv\Scripts\python.exe -B`. Logs are in my scratchpad, which is not part of the project.

| Suite | Command | Exit | Result |
|---|---|---|---|
| offline_followup | `-m unittest discover -s offline_followup/tests -t . -v` | 0 | Ran 155, OK |
| level2_rainfall | same pattern | 0 | Ran 27, OK |
| level3_evapotranspiration | discover, **excluding** `ProbeCliRefusalTests` (see note) | 0 | Ran 27, OK |
| level4_features | same pattern | 0 | Ran 33, OK (22 skipped: tests that need `.venv_geo`) |
| level4_geography | same pattern | 0 | Ran 35, OK |
| level4_labels | same pattern | 0 | Ran 63, OK |
| offline_preparation | same pattern | 0 | Ran 22, OK |
| level1_groundwater | `-m unittest discover -s level1_groundwater/tests -t . -v` | 1 | Ran 589 (1,094 s), **7 failures** |
| tools/tests | discover, **excluding** `CliRefusalTests` (see note) | 1 | Ran 118, **4 failures + 2 errors** |
| `tools/verify_m0.py` | | 1 | **17 PASS, 2 FAIL** |
| `tools/verify_m1.py` | (not run by the implementation) | 1 | **Crash:** `FileNotFoundError` on `E:\Aqua\…` |

**Two tests were not run, on purpose.** I did not run `level3…test_et_source_identity.ProbeCliRefusalTests` or `tools.tests.test_parallel_collection.CliRefusalTests`:
- both start the **real** `collect_et.py` / `collect_rainfall.py` from the project root, with the real queue configuration and `approved: true`;
- they rely on a later gate ("not accepted") to stop before any India-WRIS request;
- if that gate were broken, the run would send live requests, which this session must not do.

From static reading, both assert exit 2 or 8, "no request sent", and an unchanged checkpoint and lock. The implementation's logs show both passed on 2026-12-10. **Status: NOT VERIFIED by re-run.**

**Did each failure exist before `18cd5c0`?** Level 1 changed only the 15 files listed in §J.1. None of the tests below reads a file that Level 1 changed, except two:
- the tripwire test reads M3's status, which was IN PROGRESS both before and after the commit;
- the M0 structure check now also sees Level 1's `data_backup/`.

The register (`config/m3_authorizations.json`, mtime 2026-12-09 12:29), `collect_nationwide.py` (mtime 2026-12-10 12:06), the R01 revisit files (9 December), the network modules, `.venv_geo`, the remote (21:02 IST) and the `E:\Aqua` deletion (2026-12-03) all predate the session, which began at 21:30.

| # | Test | Failure | Existed before 18cd5c0? | Level 1 effect | Nature | Corrective action (not applied) |
|---|---|---|---|---|---|---|
| 1 | `level1_groundwater…test_g_workspace.NoLegacyCodeTests.test_source_has_no_subprocess_or_legacy_execution` | `'subprocess'` found in `level1_groundwater/collect_nationwide.py` | Yes (file from collection week) | None | Real policy conflict: a collection runner launches subprocesses, which the M2 workspace rule forbids | Review `collect_nationwide.py` in the M3 collection-week verification. Either document an ADR exception and narrow the test, or remove the subprocess use. |
| 2 | `…test_s_m3_safeguards.GateTests.test_register_file_rules_and_the_real_register_has_no_active_record` | `42 != 36 : unexpected number of ACTIVE M3 authorizations` | Yes | None | **Real governance signal.** 6 ACTIVE authorizations (ODISHA-C1, TAMIL-NADU-C1, RAJASTHAN-C1, MADHYA-PRADESH-C1, R01-PALAKKAD, R02-REVIEW) are outside the reviewed Phase A record. | Operator decision: set all collection authorizations to CLOSED (consistent with V3-D7 and "collection closed"), or review the six. Then update the pinned expectation in a reviewed change. |
| 3 | `…test_w_m3_integration.M2CollectorBarrierTests.test_tripwire_flag_and_m3_status_stay_closed_while_the_collector_bypass_exists` | Register list has 6 extra IDs (fails at line 352, `assert_recorded_phase_a_authorization`) | Yes (M3 was IN PROGRESS at `1d8e534` too) | Level 1 first set M3 to REVIEW PENDING and then restored it; net effect none | Same as #2. The test does **not** fail at the "M3 IN PROGRESS opens the unbounded M2 route" assertion, so the collector integration is applied and no bypass exists. | As #2 |
| 4 | `…test_w_m3_integration.OperatorCommandTests.test_the_project_phase_a_draft_revision_is_draft_and_matches_the_reviewed_scope` | Same register difference | Yes | None | Same as #2 | As #2 |
| 5 | `…test_x_m3_full_pipeline.RecoveryTests.test_revisit_plan_produces_a_valid_round_scope_or_nothing_due` | `'REFUSED' not found in ('NEW_ROUND','NOTHING_DUE')` | Yes | None | Real state inconsistency: `groundwater_revisit_R01.sqlite` and `data/raw/groundwater/revisit/R01` exist without a round record, so `revisit-plan` correctly refuses | Operator or M3 review: record round R01 (and R02) in the rounds file, or document them as orphaned. Do not alter the refusal. |
| 6 | `…test_y_transmission_boundary.StaticBoundaryTests.test_j_only_the_transport_module_imports_a_network_library` | Network imports in `.venv_geo/**` (pip, numpy, pyarrow, pyproj), `level2_rainfall/src/rainfall_client.py`, `level3_evapotranspiration/src/et_client.py`, `level_nwdp_bulk/download.py`, `level4_labels/src/official_sources.py`, `level4_labels/nationwide/download.py`, `level4_geography/src/official_boundary_sources.py` | Yes | None | Partly obsolete (the test predates the other collectors), partly environmental (`.venv_geo` sits inside the scanned tree). Real point: these modules have no common transmission boundary (ADR-0015). | Exclude `.venv_geo/` from the scan, or move `.venv_geo` out of the project tree with an ADR. Register the approved network modules in an allow-list, by a reviewed change. |
| 7 | `…test_y_transmission_boundary.StaticBoundaryTests.test_j_the_production_flag_and_register_are_the_recorded_phase_a_state` | Same register difference | Yes | None | Same as #2 | As #2 |
| 8 | `tools.tests.test_m1_audit.DeliverableTests.test_summary_geography_and_station_coverage` (asset RF14) | `FileNotFoundError: E:\Aqua\data\raw\agriculture_historical\rainfall_by_district.csv` | Yes (Step 4 reported it) | None | **Real:** the whole of `E:\Aqua` (and `E:\MODEL`) was moved to the Recycle Bin on 2026-12-03 18:10Z (`$IMDCGAO`, `$IIPEJUX` metadata). It is not just "missing files". | Operator decision: restore `E:\Aqua` and `E:\MODEL` from the Recycle Bin, or record their removal by ADR and mark the M1 evidence as no longer reproducible. Do not empty the Recycle Bin meanwhile. |
| 9 | same, asset GW20 | same cause | Yes | None | as #8 | as #8 |
| 10 | `tools.tests.test_m0_foundation.GitTests.test_repository_root_and_no_remotes` (and the verify_m0 FAIL "no git remotes") | `origin` present | Yes: repository and remote created 21:02 IST, first push 21:02:25, before Level 1 | Level 1 pushed under the operator's brief | Obsolete M0 expectation after an authorized remote | ADR recording the remote (and its authorization), then a reviewed verifier and test change |
| 11 | `…test_m0_foundation.StructureTests.test_no_collected_data_in_project` (and the verify_m0 FAIL "no collected data, checkpoints or model artifacts") | 240,926 unexpected files: `data/raw` 221,205, `data/interim` 16,857, `data/processed` 2,494, `.venv_geo` 144, `data/audit` 126, `logs` 39, `data/checkpoints` 24, **`data_backup/` 23** (Level 1), `Manual` 8, `data/coverage` 5, `models` 1 (`split_plan.json`, not a model) | Yes | **Level 1 added 23 entries** (the backup directories). The handoff omits this. | Obsolete M0-era invariant after authorized collection. It also makes M0 unable ever to pass. | ADR replacing the M0 invariant with a "data only in allowed, git-ignored locations" rule, with `data_backup/` and `.venv_geo/` named explicitly |
| 12 | `…test_m0_foundation.VerifierEndToEndTests.test_verify_m0_reports_pass` | verify_m0 overall FAIL | Yes | as #11 | Consequence of #10 and #11 | Resolved by those |
| 13 | `tools.tests.test_parallel_collection.ControllerTests.test_rainfall_and_et_run_concurrently_and_share_the_pacer` | `0.04999899864196777 not greater than or equal to 0.049999` | Yes (Step 4 recorded it as timing-flaky, "1 of 3 reruns passed"). **Not reported in the Level 1 handoff**, where it passed. | None (file untouched) | Flaky test: a 1 µs float/clock tolerance on spacing checked across processes. Not a pacing defect. | Widen the tolerance (for example 1e-4 s) or compare monotonic ticks |
| — | `tools/verify_m1.py` | Traceback, `FileNotFoundError` `E:\Aqua\Ground Water\…` | Yes | None (Level 1 did not run or report it) | as #8. The verifier should report FAIL, not crash. | as #8, plus handle missing sources gracefully |

**Answers to the specific questions in the brief:**
- **Legacy files under `E:\Aqua`:** real. The folder itself is gone (Recycle Bin, 2026-12-03).
- **"No remotes":** obsolete after the authorized GitHub configuration; needs an ADR.
- **`.venv_geo`:** contributes to #6 and #11. It is an environmental placement issue, not a code defect.
- **42 versus 36:** real, unreviewed register growth during the collection week; it contradicts the "collection closed" claims.
- **M0 expectations:** obsolete after collection.
- **New failures caused by Level 1:** none. Level 1 *worsened* #11 (23 more files) and did not report #13 or the `verify_m1` crash.

---

## I. Documentation and milestone consistency

| # | Check | Result |
|---|---|---|
| 1 | README no longer says data was not collected | PASS. "Data has been collected" section added; "Production-grade" replaced. |
| 2 | Stray line removed | PASS. The `# ML` line (UTF-16, NUL bytes, added by `1d8e534` at 21:10) is gone. README now has 0 NUL bytes and is valid UTF-8. |
| 3 | M0–M12 keep their definitions | PASS. Only status lines and dated "Level 1 status update" bullets were added; history is kept. |
| 4 | M3 IN PROGRESS | PASS |
| 5 | M4–M12 not falsely COMPLETED | PASS (none COMPLETED) |
| 6 | Progress reflects evidence | **CONDITIONAL.** M5 is set REVIEW PENDING although its acceptance criterion explicitly requires "a verified ET definition (actual or reference)", and MILESTONES itself says the ET meaning is unverified. M4/M5 objectives are *nationwide*, but five states were collected and 55 rainfall windows are REVIEW_REQUIRED. Applying the M3 reasoning, both should be IN PROGRESS, or the REVIEW PENDING should carry an explicit "criterion not met" note. |
| 7 | project.json valid and consistent | PASS. Parses. Milestone statuses equal the MILESTONES table for all 13 milestones. |
| 8 | Formatting change did not alter values | PASS. Semantic diff: only `current_milestone` M3→M8, M4–M7 → REVIEW PENDING, M8 → IN PROGRESS. |
| 9 | `collection_status` documented | PASS (documented). The value "NOT STARTED" is still false; it is kept for verify_m0 and recorded as an open item. `modules[].status` also still reads NOT STARTED for all four modules (Low, pre-existing). |
| 10 | Exclusions | PASS. `data/**`, `*.sqlite*`, `/data_backup/`, `/logs/**`, `/Manual/`, `.venv*`, secrets and `*.gz` are ignored. `git check-ignore` confirms for the backup, raw data, WAL, logs, `.venv_geo` and `Manual`. |

**Other documentation findings:**
- README §7 says "Collection is closed … no further collection is authorized". The register has 42 ACTIVE authorizations (§H #2) — **High**.
- README says "Collection is finished", while M3 stays IN PROGRESS. It cites both "551 groundwater windows" and "4,154 windows still pending" without explaining the scope difference. MILESTONES does explain it: 551 open gaps in the authorized queues against 3,598 + 556 windows in the checkpoint. Low.
- CLAUDE.md, AGENTS.md and `project.json` still describe `E:\Aqua` and `E:\MODEL` as existing read-only references. Only `E:\classification model` is recorded as in the Recycle Bin. High (pre-existing).
- The handoff quotes the robust-QA summary hash as `e68ea864…e7f1`; the actual hash is `…2d7f1`. The first 8 hex digits match and the mtime is unchanged since creation. Typo, Low.

---

## J. Git and source integrity

### J.1 Git
- **Commit:** `18cd5c0` exists (2026-12-10 22:26:57 +0530) with 15 files: 8 modified and 7 added. These are exactly the files the handoff lists (§2/§3), plus the two handoffs.
- **Tree:** 500 files. None is a `*.sqlite`, WAL/SHM, backup, raw data, `.env`, key or archive.
- **Data paths:** the tree's `data/` entries are only `.gitkeep`, `README.md` and `*.schema.json`.
- **Largest file:** a 572 KB planning manifest.
- **Secret scan:** `git grep` for key, token, password and bearer patterns found nothing.
- **Pre-existing:** `AquaViz_Classification_Model_Teammate_Handoff.docx` was added in `8a32809` (before Level 1).
- **Working tree:** clean, at the start and the end of this session.
- **Push:** `main` tracks `origin/main` at `18cd5c0`. `.git/logs/refs/remotes/origin/main` records "update by push" at 22:27:16 IST, after 4 earlier pushes from 21:02 IST. **This is local evidence only; I did not contact GitHub.**

### J.2 Raw data
- **File counts** (my own `os.walk`) equal the handoff: groundwater/collection 163,079; revisit 2,994; m2_sample 60; rainfall/collection 206,657; ET/collection 9,774; nwdp/groundwater 614; nwdp/rainfall 944.
- **No change:** **0 files** under `data/raw` were modified after 2026-12-10 09:53 IST. The newest is groundwater at 09:52:19, before Level 1 (21:30).

### J.3 Releases and audit outputs
Re-hashed against their own manifests:

| Item | Result |
|---|---|
| Step 4 inputs (`provenance_manifest.json`, 50 files: pinned GWL export 22, Step 3 v3 rainfall 23, GWL eligibility v3 2, Step 2 v2 labels 1, block/state polygons 2) | 50 of 50 match |
| Step 4 audit outputs | 12 of 12 match |
| Step 4 code | **Differs** from `code_sha256` (expected: Level 1 changed `stream_rain`). The published Step 4 audit was produced by the earlier code. The implementation's rerun shows 11 of 12 identical and 1 differing only in its timestamp; I did not repeat it, and my duplicate scan (§F.2) supports it. |
| Rainfall export v2 | 35 of 35 match |
| Rainfall v3 daily | 21 of 21 outputs and 23 of 23 inputs (MPS v2) match |
| Files under `data/processed`, `data/audit`, `data/interim`, `data/coverage`, `config` changed after 21:30 IST | Only the two Level 1 robust-QA outputs and the two authorized config files |

**Checkpoints:**
- Rainfall: the main file (`fb1a41c8…`) and WAL (`959b59d4…`, 4,140,632 B) are unchanged.
- Groundwater: changed only in `runs` row 477, as authorized (§C.2, §D).
- Every other checkpoint main file and WAL equals the manifest fingerprint.

**Not completed:**
- I did not re-hash the full `data/raw` contents (about 41 GiB, 385,000+ files). I compared counts and modification times only, because no prior per-file hash manifest of `data/raw` exists to compare against.
- I did not repeat the Step 4 `qa` rerun.

---

## K. Unresolved findings by severity

**Critical:** none.

**High**
- **H-1. No independent physical or cloud copy** of the checkpoint backup or `data/raw`. One NVMe disk holds C:, D: and E: (§C.5).
- **H-2. 42 ACTIVE M3 authorizations.** This includes run 477's `M3-D-NAT-26-RAJASTHAN-C1`, and six authorizations were never reviewed. It contradicts V3-D7 and the README's "no further collection is authorized". Four tests fail on it (§H #2–4, #7).
- **H-3. Legacy references `E:\Aqua` and `E:\MODEL` are in the Recycle Bin** (2026-12-03 18:10Z) and are undocumented in the governance files. The M1 evidence is not reproducible, and `verify_m1.py` crashes. Pre-existing.

**Medium**
- **M-1.** M5 (and M4) are REVIEW PENDING although their acceptance criteria are unmet (§I #6).
- **M-2.** The Step 4 builder does not build the approved V3-D4 and S4-D4 variants. Its gate does not check those decisions, and a stale `…_NOT_AUTHORIZED` column name remains (§E.2).
- **M-3.** The robust GWL QA method (pooled multi-year median and MAD) needs scientific review before any use as an exclusion (L1-D1) (§F.1).
- **M-4.** The handoff's test classification is incomplete. It omits the `data_backup/` contribution to the M0 failure, the flaky pacer failure and the `verify_m1` crash, and it calls the `E:\Aqua` issue "missing files".
- **M-5.** The M0 invariants (`collection_status`, no collected data, no remotes) can no longer pass, so `verify_m0` gives no foundation signal until they are replaced by ADR.
- **M-6.** Step 4 has no independent verification yet, and its code has changed since its audit release.
- **M-7.** The orphaned revisit rounds R01/R02 have no round record (§H #5). `collect_nationwide.py` uses subprocess against the workspace rule (§H #1).

**Low**
- **L-1.** `approved_on` is a recording time (78 s after the run 477 write). Naive or future timestamps pass the gate.
- **L-2.** The abandon tool opens a write-capable connection in `--dry-run`. Its backup check does not bind to a fingerprint, and the apply path is untested. `test_dead_pid…` is misnamed.
- **L-3.** Step 4 duplicate evidence exists only in an exception message (20 keys).
- **L-4.** The handoff has a hash typo (`e7f1`).
- **L-5.** README collection wording and the 551 versus 4,154 window figures.
- **L-6.** The stale `project.json` `modules[].status`.
- **L-7.** Flaky pacer tolerance (§H #13).
- **L-8.** `.venv_geo/` inside the project tree trips the M0 and transport scans.
- **L-9.** The old `level4_features` 365-day trailing windows (superseded; must not be reused).
- **L-10.** Read-only (`mode=ro`) opens update `-shm` timestamps (benign; seen 21:36–21:37 and on `groundwater_labels.sqlite-shm` at 22:10).

---

## L. Exact remediation requirements

### 1. Must fix before Level 2
1. **Make the external copy (operator; H-1).**
   - Copy `data_backup\20261210T213657+0530\` and `data\raw\` to a separate physical device or cloud storage.
   - Then confirm the copy with `python -B tools\level1_backup_checkpoints.py --verify <copy path>` and a file-count comparison of `data\raw`.
2. **Close the collection authorizations, or decide on them (operator decision; H-2).**
   - Record CLOSED for `M3-D-NAT-26-RAJASTHAN-C1` at least.
   - Preferably close all 42, because the operator states collection is closed.
   - Then update the pinned register expectation in tests #2–4 and #7 by a reviewed change.
   - This is not a scientific blocker for an offline build, but without it the "no new collection" decision rests on procedure alone.
3. **Complete the Step 4 independent verification before the Level 2 build is accepted (M-6).**
   - Include the Level 1 change to `stream_rain`.
   - Re-run `qa` into a scratch directory to confirm the outputs match the published audit apart from timestamps.

### 2. Can remain open with documented acceptance
- M-1: change M4/M5 to IN PROGRESS, or annotate their unmet criteria.
- M-4: amend the handoff's failure classification (documentation only).
- M-5: an ADR replacing the M0 invariants and the "no remotes" rule; then fix `collection_status`.
- L-1 to L-10.
- Test #13: widen the tolerance.
- Test #6: scope the scan to exclude `.venv_geo` and allow-list the registered network clients.

### 3. Belongs to a later level (Level 2)
- M-2: implement the V3-D4 two-reading Manual variant and the S4-D4 GWL-only sensitivity as **separate** outputs, and gate each on its decision record. Rename the `…_NOT_AUTHORIZED` column.
- Write Step 4 duplicate evidence to a file, if one is ever raised (L-3).
- Enforce a timezone offset in `approved_on` (L-1).

### 4. Requires a separate operator decision
- **L1-D1:** whether, and how, robust GWL flags affect eligibility. Requires the scientific review of M-3 first.
- **V3-D2, S4-D1, V3-D8:** still PENDING (defaults apply to V3-D2 and S4-D1).
- **H-3:** restore `E:\Aqua` and `E:\MODEL` from the Recycle Bin, or record their removal. Do not empty the Recycle Bin.
- **M3:** record the 3,598 PENDING, 556 RETRY_PENDING, 1 IN_PROGRESS and 1 PARTIAL windows as not collected (or authorize collection). Resolve the orphaned revisit rounds R01/R02.
- **Aborted backup:** whether to delete `data_backup/20261210T213609+0530_ABORTED_INCOMPLETE/`. I verified it is not used.

---

## M. Level 2 readiness

**CONDITIONALLY READY**

**Satisfied:**
- the checkpoint state is captured in a validated, logically complete backup (including the WAL-only records);
- run 477 is closed with a proven one-row change;
- all seven build-mandatory approvals, plus V3-D4 and S4-D4, are recorded and accepted by the gate, which still refuses invalid records;
- the four Step 3 defects are corrected or proven, and the key figures reproduce independently;
- the pinned GWL export, the Step 2 v2 labels, Step 3 v3 rainfall and the Step 4 audit inputs are hash-identical to their manifests;
- no raw observation changed;
- no model was trained.

**Unmet conditions** (§L.1):
1. no independent physical copy exists;
2. ACTIVE collection authorizations contradict the "collection closed" decision;
3. Step 4 has not been independently verified and its code has changed since its audit;
4. the approved variants are not yet built or gated (Level 2 work).

Level 2 should start only on the operator's explicit authorization, after items 1–3 of §L.1. **This report does not authorize Level 2.**

---

## 2. Files created
| Path | Purpose |
|---|---|
| `docs/milestone_reports/LEVEL1_VERIFICATION.md` | This report |

Scratch files (outside the project, not authoritative) went to the session scratchpad on C:. The temporary checkpoint byte copies were deleted after use.

## 3. Files modified
None.

## 4. Files removed
None in the project.

## 5. Commands executed (key)
```text
fp.py (SHA-256 of every checkpoint main/-wal/lock, start and end)            -> exit 0; 21 files identical start=end
verify_backup.py (backup sha vs manifest, integrity_check, counts vs source copies)  -> exit 0; 13/13 ok
diff_all.py (row-level EXCEPT, backup vs source copy, every table)            -> exit 0; only groundwater runs row 477
run477.py / kerala.py (run 477 columns, windows, Kerala WAL records)           -> exit 0
robust_indep.py (own numpy re-implementation of the robust GWL QA)             -> exit 0; counts equal
raj.py (Rajasthan hashes, gzip, rows)                                          -> exit 0; 17,258,005
gate_probe.py (approval gate, adversarial cases, no build)                     -> exit 0
integrity.py (Step 4 / v3 / export manifests)                                  -> exit 0
unittest suites (§H table)                                                     -> exits as tabled
tools/verify_m0.py -> exit 1 (17 PASS, 2 FAIL); tools/verify_m1.py -> exit 1 (traceback)
Get-PhysicalDisk / Get-Partition; Recycle Bin $I metadata read (no restore, no change)
```

## 6. Tests performed and actual results
See §G and §H. Two collector-launching tests were deliberately **NOT RUN** (§H note).

## 7. Blockers
§L.1.

## 8. Pending tasks
- User decision on this report and on §L.
- Step 4 independent verification.

## 9. Next recommended action
1. Make the external copy.
2. Close the ACTIVE M3 authorizations.
3. Run the Step 4 independent verification.
4. Then decide on Level 2.

## 10. Changes requiring independent review
None. This is a verification report.
