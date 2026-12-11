# Independent Verification Report — Level 1 (Secure and Unblock) and its ADR-0018 remediation — Round 2

## 1. Summary
- **Milestone ID:** Level 1. Covers:
  - commit `18cd5c0`;
  - the uncommitted ADR-0018 remediation in the working tree: 12 modified files, plus `tools/level1_close_m3_authorizations.py` and ADR-0018.
- **Responsible session:** a separate Claude Code verification session. It did not implement Level 1 or the remediation.
- **Role:** verification (ADR-0013). Read-only, except for this report and the preserved copy listed in §2.
- **Date and time:** 2026-12-11, 09:14–09:48 IST (+05:30). Correction: an earlier draft said 10:45. All end-of-session checks (fingerprint, changed-file scan) ran before 09:48.
- **Concurrency note:** a separate Level 2 implementation session then edited `offline_followup/step4_h12_dataset.py` and other files (09:59–10:27 IST, commit `275a226`). This report describes the tree as it stood up to 09:48. It does not cover Level 2.
- **Inputs:**
  - CLAUDE.md, ADR-0017 and ADR-0018;
  - `docs/handoffs/LEVEL1_SECURE_AND_UNBLOCK.md` and `docs/handoffs/LEVEL1_RUN_477_ABANDONED.md`;
  - the round 1 verification (preserved as `LEVEL1_VERIFICATION_ROUND1_20261210.md`);
  - `git diff HEAD`;
  - the checkpoints, the backup, the exports and the audit outputs themselves.
- **Method:** no number in the handoff was accepted as given. Every listed command and every touched test suite was re-run, and the key counts were recomputed with my own code.
- **Network safety method:**
  - Every Python process I started ran with a `sitecustomize.py` network guard, loaded through `PYTHONPATH` and therefore inherited by child processes.
  - The guard refuses and logs any non-loopback connect or DNS lookup. I tested it: it blocked `example.com`.
- **Checkpoint safety method:** live checkpoints were never opened with SQLite. I byte-copied them and queried the copies; backups were opened `mode=ro&immutable=1`.
- **Resulting status:** no status file edited. This report recommends; the user authorizes.

---

## A. Verdict: **CONDITIONAL PASS**

Level 1 and its remediation do what they claim:
- every number I recomputed matches its source file;
- every test suite passes;
- `verify_m0` and `verify_m1 --full` pass;
- no network request was made;
- no raw observation or checkpoint changed beyond the authorized run 477 row;
- no model was trained, and no forbidden feature, district overlap or chronological leak exists in any split.

It is not a full PASS for three reasons:
1. `data\raw\` (about 41 GB) still has no copy off this physical disk. The checkpoint backup's OneDrive copy is verified locally, but whether it has uploaded cannot be confirmed from here.
2. The remediation has no implementation handoff. ADR-0018 cites `docs/handoffs/LEVEL1_REMEDIATION.md`, which does not exist. The remediation is also uncommitted.
3. One test rewrite is weaker than its ADR describes (§F.3).

## B. Check table

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | No network calls made by Level 1 or the remediation | **PASS** | §C.1 |
| 2 | `data/raw` not modified | **PASS** (count and mtime level; no prior per-file hash baseline exists) | §C.2 |
| 3 | `data/checkpoints` not modified, except the authorized run 477 row | **PASS** | §C.3 |
| 4 | Backup complete, intact and logically equal to the sources | **PASS** | §C.4 |
| 5 | Copy off the physical disk | **FAIL** (partly remediated) | §C.5 |
| 6 | Run 477 change exactly as stated | **PASS** | §C.6 |
| 7 | Operator decisions as recorded | **PASS** | §D.1 |
| 8 | Defects 1–4 numbers reproduce | **PASS** | §D.2 |
| 9 | No forbidden feature (`official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, `future_*`) used | **PASS** | §E.1 |
| 10 | No district in both train and test | **PASS** | §E.2 |
| 11 | 2025 test set opened only where allowed | **PASS** (with a protocol gap, §E.3) | §E.3 |
| 12 | Every test suite touched passes | **PASS** | §F.1 |
| 13 | `verify_m0`, `verify_m1` (and `--full`) | **PASS** | §F.2 |
| 14 | Remediation: 42 authorizations closed correctly | **PASS** | §F.4 |
| 15 | Remediation: test and verifier changes keep their intent | **CONDITIONAL PASS** | §F.3 |
| 16 | Every reported number matches its source file | **PASS** (one known hash typo) | §G |
| 17 | Documentation and governance of the remediation | **CONDITIONAL PASS** | §H |

**Totals:** 13 PASS, 3 CONDITIONAL PASS, 1 FAIL.

---

## C. Data safety

### C.1 No network (PASS)
- **Last recorded request in each checkpoint** (queried from byte copies):

  | Checkpoint | Last request |
  |---|---|
  | rainfall `requests` | 2026-12-10T03:45:18Z (09:15 IST) |
  | groundwater `attempts` | 2026-12-10T04:22:20Z (09:52 IST) |
  | evapotranspiration `requests` | 2026-12-06T14:46:20Z |

  - All of these predate Level 1, which began at 21:30 IST on 2026-12-10.
  - No groundwater run started after 05:00Z. The highest `run_id` is 477.
  - The other checkpoints are byte-identical to the backup fingerprint (§C.3).
- **Static check:** group Y (`test_j_only_the_transport_module_imports_a_network_library`) scans the whole project, including `tools/`. It passes with the exact allow-list. None of the Level 1 tools (`tools/level1_*.py`, `offline_followup/level1_gwl_robust_station_qa.py`) imports a network module.
- **My own runs:**
  - The guard loaded in every process, including the collector-launching tests: `level3…ProbeCliRefusalTests` and `tools…CliRefusalTests`.
  - It logged **0 blocked attempts** over all suites, both verifiers, both backup verifications, the export check and both QA re-runs.
  - Round 1 had skipped these two CLI tests for safety. With the guard in place they were run, and both pass.

### C.2 Raw data (PASS)
- **Method:** my own `os.walk` over `data/raw`: 387,342 files.

| Folder | Files (mine = handoff) | Newest mtime |
|---|---:|---|
| groundwater/collection | 163,079 | 2026-12-10 09:52:19 |
| groundwater/revisit | 2,994 | 2026-12-09 14:07:59 |
| groundwater/m2_sample | 60 | 2026-12-02 |
| rainfall/collection | 206,657 | 2026-12-10 09:15:19 |
| evapotranspiration/collection | 9,774 | 2026-12-06 |
| nwdp/groundwater | 614 | 2026-12-04 |
| nwdp/rainfall | 944 | 2026-12-04 |

- **No changes:** 0 files under `data/raw` were modified after 2026-12-10 09:53 IST.
- **Sizes:** the handoff's "GB" figures are GiB. For example, 23.31×10⁹ B = 21.7 GiB.
- **Limitation:** no per-file hash manifest of `data/raw` exists, so content identity rests on mtimes, counts and the export manifests (§D.2).

### C.3 Checkpoints (PASS)
- **Fingerprints:** SHA-256, size and mtime of all 29 files in `data/checkpoints` (main, `-wal`, `-shm`, lock), taken at the start and at the end of this session.
- **Start versus backup manifest** (`source_fingerprint_before`):
  - 12 of 13 main files and WALs are identical;
  - `groundwater.sqlite` differs, `c78020b2…` → `a1b0286c…`, which is run 477 (§C.6);
  - the rainfall WAL is preserved: `959b59d4…`, 4,140,632 B.
- **Start versus end:** all 29 files have identical hashes and sizes.
  - Only `groundwater_labels.sqlite-shm` has a newer mtime. Its content hash is unchanged.
  - That is a read-only SQLite open by a test (benign; round 1 L-10).
- **Labels database:** `labels_nationwide.sqlite` has no `-wal`/`-shm`, which matches the handoff's cleanup.

### C.4 Backup (PASS)
- **Tool's own check:** `tools\level1_backup_checkpoints.py --verify data_backup\20261210T213657+0530` exits 0 ("hashes, integrity and row counts OK").
- **My independent check** (scratch `verify_backup.py`), for all 13 databases:
  - backup SHA-256 equals the manifest;
  - `integrity_check` is `ok`;
  - `journal_mode` is `delete`;
  - backup table counts equal the manifest;
  - live (copy) counts equal the backup counts;
  - the schema is equal.
- **Row totals:** 11,110 / 872 / 1,786 / 330,422 / 12,642 / 248 / 13 / 7,029 / 56,840 / 62 / 2,440 / 779 / 350,117. These match the handoff.
- **Row-level diff:** `EXCEPT` in both directions, every table, live copy against backup. Result: **0 differences**, except `groundwater.runs`, which has 1 row each way.
- **WAL-only rainfall records:** `sum(pages.records)` over COMPLETE windows:

  | Read | Total | Kerala |
  |---|---:|---:|
  | Main file only | 57,559,045 | 4,749,534 |
  | Backup | 57,565,887 | 4,756,376 |
  | Live main + WAL | 57,565,887 | 4,756,376 |

  The difference is **6,842, all Kerala**, as claimed.

### C.5 Copy off the physical disk (FAIL, partly remediated)
- **Checkpoint backup:**
  - `C:\Users\Jaswanth\OneDrive\AquaViz_backup\20261210T213657+0530\` exists: 15 files, 429,614,642 B. That is the 13 databases plus the two manifests.
  - 13 of 13 hashes equal the manifest, and both manifests are identical.
  - `--verify` on that path exits 0.
  - The files are fully local (attribute `Archive`, no cloud placeholders). The OneDrive client is running.
  - **Not verifiable here:** whether the upload to the cloud has completed. This session does not contact the service.
  - The local OneDrive folder is on C:, the same physical NVMe disk as D: and E:. It protects against disk loss only once uploaded.
  - C: has only about 0.3 GB free (observed this session), which can stall syncing.
- **Raw data:** `data\raw\` (387,342 files, about 41 GiB) has **no** off-disk copy. README says so.
- **Fix (operator):**
  1. Confirm in the OneDrive client or web UI that `AquaViz_backup` shows "synced / available online".
  2. Copy `data\raw\` to a separate physical device or to cloud storage.
  3. Then verify with a file-count and size comparison, ideally against a per-file SHA-256 manifest generated once from `data\raw`.
  4. Free space on C:.

### C.6 Run 477 (PASS)
- **Columns changed against the backup row:** `status` RUNNING → ABANDONED; `ended_utc` NULL → `2026-12-10T16:08:41.714280Z`; `notes` (the decision text). No other column changed.
- **Windows, live = backup:** IN_PROGRESS 1, PARTIAL 1, PENDING 3,598, RETRY_PENDING 556, REVIEW_REQUIRED 4, SPLIT 5,219, VERIFIED_COMPLETE 24,311, VERIFIED_EMPTY 10,454.
- **Runs:** ABANDONED 1, BUDGET_EXHAUSTED 401, CIRCUIT_OPEN 23, COMPLETED 16, FAILED_WORK_REMAINS 31, INTERRUPTED 5. No run is RUNNING.
- **Lock file:** unchanged.
- **Not re-run:** the abandon tool's `--dry-run`, which opens the live checkpoint with a write-capable connection (round 1 L-2). The proof above comes from byte copies.

---

## D. Level 1 deliverables

### D.1 Operator decisions (PASS)
- **File:** `config/step4_h12_operator_decisions.json`, SHA-256 `24231655…71d3` = handoff. Unchanged since `18cd5c0`.
- **Approved:** 9 records — V3-D1, V3-D3, V3-D4, V3-D5, V3-D6, V3-D7, S4-D2, S4-D3, S4-D4.
  - Each has `approved_option` equal to its `recommended_option`.
  - Each has `approved_by` "Jaswanth (operator)" and `approved_on` `2026-12-10T21:39:59+05:30`.
- **Pending:** 3 records (V3-D2, V3-D8, S4-D1), as reported.

### D.2 Defects 1–4 reproduced (PASS)
- **Defect 1, robust GWL QA.** I re-ran `python -B -m offline_followup.level1_gwl_robust_station_qa --out <temp>`.
  - The station CSV is **byte-identical**: `b0dcd191…a327`, 33,003 series.
  - The summary JSON differs only in `created_utc`.
  - Round 1 also reproduced the counts (369,069 / 7,701 and others) with independent numpy code. My byte-identical output confirms the published file was not altered since.
- **Defect 2, rainfall duplicates.** I re-ran `python -B -m offline_followup.step4_h12_dataset qa --out <temp>`.
  - 11 of 12 outputs are byte-identical to the published `data/audit/step4_h12_20261210/`.
  - `step4_qa_summary.json` differs only in `generated_utc`.
  - `inputs_unchanged: true`.
  - `provenance_manifest.json` differs only in `code_sha256` (expected: Level 1 changed `stream_rain`), in the two run timestamps, and in the summary's hash.
- **Defect 3, leap year:** the regression tests pass (§F.1). Round 1's analysis (366 days, threshold 330) stands. Nothing changed since.
- **Defect 4, Rajasthan export.**
  - `tools\level1_verify_rainfall_export.py --state Rajasthan` exits 0, with export 17,258,005 = checkpoint 17,258,005.
  - **Independently:** all 35 files of `export_v2_20261210` match their manifest in bytes and SHA-256.
  - I fully decompressed and line-counted the Rajasthan files: 17,258,005 rows.
  - The per-state totals (Kerala 4,756,376; Madhya Pradesh 9,441,356; Odisha 9,655,151; Rajasthan 17,258,005; Tamil Nadu 16,454,999; total 57,565,887) equal my own checkpoint query (§C.4).
  - No `.part` files remain.

---

## E. Leakage, split and test-set checks

**Context:** Level 1 and the remediation trained nothing and built no split.
- `config/m9_training_approval.json` does not exist.
- `models/experimental_baseline/` contains only `split_plan.json` (2026-12-04, before Level 1). `metrics.json` and `predictions.csv` do not exist, so `train_baseline.py --train` never ran.
- No model artifact exists anywhere outside the virtual environments, and `verify_m0` agrees.
- I checked the two artifacts that do define splits or features: the M8 experimental plan and the ADR-0017 Step 4 builder.

### E.1 Forbidden features (PASS)
- **Step 4 (the ADR-0017 path):**
  - `feature_dictionary()` has 16 FEATURE columns (`gwl_{manual,telemetric}_*` and `rf_*`). All pass `check_predictor_columns`.
  - The guard matches the ADR-0017 patterns as prefix **or substring**, plus extra audit patterns.
  - I probed it with 12 forbidden names. All 12 were refused: `official_category`, `stage_of_extraction`, `extraction_pct`, `resource_total`, `recharge_annual`, `category_prior`, `label_year`, `future_gwl`, `gwl_recharge_x`, `baseline_persistence_prior_category`, `fit_eligible_when_heldout_2025`, and an MS4 column.
- **M8 experimental schema** (`data/processed/ml_features/real/real_feature_schema.json`):
  - It has 12 features, and no feature *starts* with a forbidden pattern.
  - `never_predictors` = `official_category`, `stage_of_extraction_pct`, `category_original`.
  - `train_baseline.py` refuses overlap between features and never-predictors.
  - **Note:** the feature `gwl_recharge_fluctuation_m` (a post-minus-pre-monsoon GWL difference, not an official recharge figure) contains "recharge". The Step 4 substring guard would refuse it. Do not carry that name into ADR-0017 work.

### E.2 District overlap (PASS)
- **Method:** recomputed from `training_examples.csv`, whose SHA-256 equals the plan's `dataset_sha256`.
- **Result:** **0 districts** (`district_lgd_code`) in both train and test, in all 17 geographic splits:
  - Tier A: spatial folds 0–4 and leave-state-out for 3 states;
  - Tier B: spatial folds 0–4 and leave-state-out for 4 states.
- **Blank district codes:** none.
- **Step 4:** it declares `district_lgd_code` as the GROUP key and builds no split yet.

### E.3 2025 test set (PASS, protocol gap)
- **Rule (ADR-0017 §7):** fit rows for held-out T* must have availability ≤ C(T*).
- **Step 4 candidate manifest** (3,757 rows): 1,090 rows are `fit_eligible_when_heldout_2025`.
  - All have `earliest_verified_availability` ≤ 2024-03-31 and target year < 2025: **0 violations**.
  - For 2023 and 2024 the fit-eligible count is 0, which is why 2025 is the only usable test year.
  - `baseline_persistence_prior_year` is earlier than the target year in all 547 rows that have one.
  - The joint rows are 233 (2022: 35, 2023: 46, 2024: 100, 2025: 52), covering 130 blocks in 62 districts, the same as the Step 4 handoff.
- **Where 2025 labels were read:**
  - Only in the Step 4 `qa` (my re-run and the implementation's). It counts class support, which ADR-0017 §2.4 requires.
  - And in the Dec-4 M8 `--plan`.
  - No model saw them.
- **Gap (Medium, before any training):**
  1. No written "sealed 2025 test" protocol exists. Class counts of the 2025 test set are already published in audit files.
  2. `train_baseline.py`'s temporal splits do **not** apply the ADR-0017 `label_posted ≤ C(T*)` restriction. That script must not be used for ADR-0017 evaluation.

---

## F. Tests, verifiers and remediation

### F.1 Test suites (PASS)
All runs used `.venv\Scripts\python.exe -B -m unittest discover -s <suite> -t . -v` under the network guard.

| Suite | Exit | Result | Round 1 |
|---|---|---|---|
| level1_groundwater | 0 | **Ran 590, OK** (927 s) | 589, 7 failures |
| tools/tests (including `CliRefusalTests`) | 0 | **Ran 123, OK** | 118 run, 4 failures + 2 errors |
| offline_followup | 0 | Ran 155, OK | same |
| level2_rainfall | 0 | Ran 27, OK | same |
| level3_evapotranspiration (including `ProbeCliRefusalTests`) | 0 | Ran 28, OK | 27 (1 skipped by choice) |
| level4_features | 0 | Ran 33, OK (22 skipped, `.venv_geo` only) | same |
| level4_geography | 0 | Ran 35, OK | same |
| level4_labels | 0 | Ran 63, OK | same |
| offline_preparation | 0 | Ran 22, OK | same |
| gec_labels, model3_classification | 1 | not importable (empty test folders, pre-existing) | same |

- **Pacer test:** the previously flaky `test_rainfall_and_et_run_concurrently_and_share_the_pacer` passed in the full run and in 3 of 3 separate re-runs.
- **Regression tests:** the Level 1 regression tests (22) are inside `offline_followup` and pass.

### F.2 Verifiers (PASS)
- `tools\verify_m0.py`: exit 0, **19 of 19 PASS**, including:
  - "collected data only in allowed git-ignored areas";
  - "git remotes: only the recorded https origin".
- `tools\verify_m1.py`: exit 0, 13 of 13 PASS. Round 1 had a crash here.
- `tools\verify_m1.py --full`: exit 0, PASS, with "legacy roots unchanged since the M1 snapshot {added 0, removed 0, modified 0}, missing_roots=[]".
  - `E:\Aqua` and `E:\MODEL` exist again.
  - ADR-0018's restore claim is confirmed.

### F.3 Remediation test and verifier changes (CONDITIONAL PASS)
These changes keep their intent:
- **verify_m0 and the M0 tests:**
  - `collection_status` is now derived from M3–M5;
  - each stage status must equal its milestone's status;
  - post-collection data is allowed only in `data/`, `logs/`, `data_backup/` and `Manual/`;
  - model artifacts, executables and stray data files are still flagged;
  - the strict M0 behaviour is kept when config says collection has not started;
  - the remote rule (one https `origin`, no credentials, same fetch and push URL) is tested with both positive and negative fixtures.
- **Group G:** `subprocess.run` is pinned by AST to exactly the two named functions, with literal command checks and no `shell=True`.
- **Group Y:** an exact path → module allow-list. Within `level1_groundwater/`, only `transport.py` may import network modules.
- **Group X:** the test runs against its own workspace, and a new test pins the refusal of orphaned rounds.
- **Pacer:** full-precision logging.

Defects:
- **F3-1 (Medium) Group W weakened beyond ADR-0018's wording.**
  - ADR-0018 says each record must "match its draft or its continuation handoff".
  - In `test_w_m3_integration.assert_recorded_phase_a_authorization`, the four C1 records (`M3-D-NAT-23-ODISHA-C1`, `-27-TAMIL-NADU-C1`, `-26-RAJASTHAN-C1`, `-18-MADHYA-PRADESH-C1`) pass if their **ID string merely occurs** in `GROUNDWATER_CONTINUATION_AUTHORIZATIONS_20261205.md`.
  - Their scope, budget and other fields are never compared with anything.
  - **Fix:** extract each C1 record's reviewed fields (scope_id or task-ID manifest, `max_requests`, `per_run_limit`, phase) from the continuation handoff, or from a draft JSON committed for them. Then assert field equality, except the activation fields, as is done for the other records.
- **F3-2 (Low) Dead assertion.**
  - `test_s_m3_safeguards.py:250-256` still asserts `real["active"] == 36` inside `if real["active"]:`. With 0 ACTIVE it never runs, so the test passes vacuously on that point.
  - **Fix:** replace the block with `self.assertEqual(real["active"], 0)` and a reference to ADR-0018.

### F.4 Authorization closure (PASS)
- **Parsed comparison** of `HEAD:config/m3_authorizations.json` against the working file:
  - 45 records with the same IDs;
  - before: 42 ACTIVE and 3 CLOSED; after: **45 CLOSED**;
  - exactly 42 records changed, and only in `{status, record_sha256}`;
  - top-level fields are unchanged.
  - `M3-D-NAT-26-RAJASTHAN-C1` (run 477's authorization) is CLOSED.
- **Hashes:** every new `record_sha256` equals `m3_gate.record_sha256`. It also equals my own canonical-JSON SHA-256, computed without the project code. Every old hash was also valid.
- **Register health:** `gate.load_register` reports no problems, and there are 0 invalid records.
- **Pre-close copy:** `logs/level1/m3_authorizations_before_close_20261210T232227.json.log` parses equal to HEAD. The byte difference is only CRLF line endings.

---

## G. Reported numbers against their sources (PASS)
- **Matched exactly:** every handoff number re-derived above matches its source file:
  - the 13 row totals;
  - the 6,842 Kerala records;
  - the 17,258,005 Rajasthan rows;
  - the 33,003 series;
  - the window counts;
  - the decision hash;
  - the raw file counts;
  - the 155/27/28/33/35/63/22 test counts;
  - the tool and test file hash prefixes (`f9e540c1`, `b2c6a0d2`, `51298aad`, `2f31a2b5`, `8cccef0f`, `3846a7c1`).
- **Known typo (Low):** the handoff quotes the robust summary hash as `e68ea864…e7f1`; the actual hash is `e68ea864…2d7f1` (round 1 L-4, still not corrected).
- **Superseded:** the handoff's §6 failure list no longer reflects the tree. Every failure it lists is now resolved (§F.1).

## H. Documentation and governance (CONDITIONAL PASS)
- **H-1 (Medium) Missing remediation handoff.**
  - ADR-0018 cites `docs/handoffs/LEVEL1_REMEDIATION.md`. It does not exist.
  - CLAUDE.md requires an implementation handoff for every change set. The register change, the legacy-folder restore, the verifier rewrite and the six test rewrites are recorded only in the ADR.
  - **Fix:** the implementation session writes it with `HANDOFF_TEMPLATE.md`. It should list files changed, commands with exit codes (including the `--apply` output and its register SHA-256 before and after), tests run, and the restore evidence.
- **H-2 (Medium) Remediation uncommitted.**
  - The 12 modified files, ADR-0018, the close tool and the round 1 report are uncommitted, while `main` = `origin/main` = `18cd5c0`.
  - **Fix:** commit after the user's authorization (with this report and the round 1 copy). Do not push without explicit authorization.
- **H-3 (Low) Wrong ADR filename** in the close tool's docstring: `tools/level1_close_m3_authorizations.py:9` names `ADR-0018-level1-remediation-closures-and-m0-rules.md`. **Fix:** use `ADR-0018-level1-remediation-and-post-collection-foundation-rules.md`.
- **H-4 (Low) Undocumented change** to `level3_evapotranspiration/discover_state.py`.
  - The only change is a docstring escape (`\` → `\\`, which removes an invalid-escape warning).
  - It is harmless but undocumented, and it touches an M5 collector file.
  - **Fix:** list it in the remediation handoff.
- **H-5 (Low) README wording.** README says "A verified copy of that backup is in the user's OneDrive folder". Locally that is true (§C.5); cloud upload is unconfirmed. **Fix:** say "local OneDrive folder; cloud sync to be confirmed", until the user confirms.
- **H-6 (Info) Statuses consistent.** ADR-0018 is PROPOSED. MILESTONES.md is unchanged, and its 13 statuses equal `config/project.json`. `collection_status` IN PROGRESS and the stage statuses (M3 IN PROGRESS; M4/M5/M6 REVIEW PENDING) are consistent with ADR-0018.

## I. Round 1 findings: status now

| Round 1 | Now |
|---|---|
| H-1 no off-disk copy | **Partly fixed:** checkpoint backup in local OneDrive (cloud sync unconfirmed); `data\raw` still not copied (§C.5) |
| H-2 42 ACTIVE authorizations | **Fixed** (§F.4) |
| H-3 `E:\Aqua`, `E:\MODEL` in the Recycle Bin; `verify_m1` crash | **Fixed** (§F.2) |
| M-1 M4/M5 REVIEW PENDING with unmet criteria | Open (unchanged) |
| M-2 Step 4 variants not built or gated | Open (Level 2 scope) |
| M-3 robust QA method needs scientific review (L1-D1) | Open |
| M-4 handoff's failure classification incomplete | Superseded (all pass now) |
| M-5 M0 invariants obsolete | **Fixed** by ADR-0018 (§F.3) |
| M-6 Step 4 not independently verified | **Open:** no Step 4 verification report exists |
| M-7 orphaned R01/R02 rounds; subprocess use | subprocess: documented and pinned; R01/R02 still orphaned (now hidden from the real-project test, pinned by fixture) |
| L-4 hash typo; L-7 flaky pacer | L-4 open; L-7 fixed |

## J. Exact fixes needed
**Before Level 2:**
1. **Operator:**
   - confirm the OneDrive cloud sync of `AquaViz_backup`;
   - copy `data\raw\` off this disk and verify it (§C.5);
   - free space on C:.
2. **Implementation session:** write `docs/handoffs/LEVEL1_REMEDIATION.md` (H-1).
3. **Implementation session:** strengthen group W for the four C1 records (F3-1), and replace the dead `== 36` block (F3-2).
4. **User:** authorize the commit of the remediation (H-2).
5. **Separate session:** run the independent Step 4 verification (round 1 M-6). It is still missing.

**Before any training (M9):**
6. Write a sealed-test protocol for held-out 2025, covering who may compute what on 2025 rows, and when.
7. Retire `model3_classification/experiments/train_baseline.py`, or make it apply `label_posted ≤ C(T*)` (§E.3).

**Documentation (Low):**
8. H-3, H-4 and H-5.
9. The handoff hash typo `e7f1` → `2d7f1`.

**Operator decisions still open:**
- L1-D1;
- V3-D2, V3-D8 and S4-D1;
- the M3 open windows and the orphaned R01/R02 rounds;
- deleting `data_backup/20261210T213609+0530_ABORTED_INCOMPLETE/`.

**This report does not authorize Level 2.**

---

## 2. Files created
| Path | Purpose |
|---|---|
| `docs/milestone_reports/LEVEL1_VERIFICATION.md` | This report (round 2). It replaces the round 1 text at this path. |
| `docs/milestone_reports/LEVEL1_VERIFICATION_ROUND1_20261210.md` | Byte-identical copy of the round 1 report (SHA-256 `f66d5233…16fd1`), preserved because it was untracked |

**Temporary files:**
- The checkpoint byte copies and QA re-run outputs were written to `logs/l1v_tmp/` (git-ignored), because C: had about 0.1–0.3 GB free.
- `logs/l1v_tmp/` was deleted before the end fingerprint.
- Scratch scripts and logs are in the session scratchpad on C: and are not authoritative.

## 3. Files modified
None. Only the timestamp of `groundwater_labels.sqlite-shm` was touched by a read-only open; its content hash is unchanged.

## 4. Files removed
None in the project, apart from my own temporary `logs/l1v_tmp/`.

## 5. Commands executed (key; all under the network guard)
```text
fp.py data/checkpoints (start, end)                              -> 29 files; hashes and sizes equal
verify_backup.py (hash, integrity, counts, EXCEPT diff on copies) -> 13/13; only groundwater.runs row 477
tools\level1_backup_checkpoints.py --verify data_backup\...      -> exit 0
tools\level1_backup_checkpoints.py --verify <OneDrive copy>      -> exit 0
tools\level1_verify_rainfall_export.py --state Rajasthan         -> exit 0 (17,258,005 = 17,258,005)
own export check (35 files hash, Rajasthan gunzip line count)    -> 35/35; 57,565,887
-m offline_followup.level1_gwl_robust_station_qa --out <temp>    -> exit 0; CSV byte-identical
-m offline_followup.step4_h12_dataset qa --out <temp>            -> exit 0; 11/12 identical, 1 timestamp-only
unittest discover (10 suites, see F.1)                           -> all OK; 2 empty folders not importable
tools\verify_m0.py -> exit 0 (19/19); tools\verify_m1.py -> exit 0; tools\verify_m1.py --full -> exit 0
split/leakage scripts (district overlap, chronological rule, guard probes) -> 0 violations
```

## 6. Tests performed and actual results
See §F.1. Nothing was skipped deliberately.

## 7. Blockers
§J items 1–5.

## 8. Pending tasks
- User decision on this report.
- Remediation handoff.
- Step 4 verification.

## 9. Next recommended action
1. Complete §J items 1–4.
2. Run the Step 4 verification.
3. Then decide on Level 2.

## 10. Changes requiring independent review
None. This is a verification report.
