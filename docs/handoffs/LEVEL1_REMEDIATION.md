# Handoff Report — Level 1 remediation (ADR-0018)

## 1. Summary
- **Milestone ID:** Level 1 follow-up: the ADR-0018 remediation.
- **Responsible session:**
  - **Implemented** on 2026-12-10, about 23:00–23:50 IST, by a Claude Code implementation session that wrote no handoff. File times run from 23:22 to 23:49.
  - **This handoff** was written on 2026-12-11 by the Level 7A implementation session. The operator's Level 7A brief, step 1, made it the owner: "commit the ADR-0018 remediation with its missing handoff".
  - The writer did not implement the remediation. It reconstructs it from the files, ADR-0018 and the independent round 2 verification (`docs/milestone_reports/LEVEL1_VERIFICATION.md`).
- **Role:** implementation (handoff written after the fact, by the new owner).
- **Status: REVIEW PENDING.** It was verified as part of Level 1 round 2 (CONDITIONAL PASS, check #14 PASS, #17 CONDITIONAL). This handoff closes finding H-1.
- **Authorization:** the operator's four decisions of 2026-12-10, recorded in ADR-0018, and the Level 7A brief of 2026-12-11, which authorized the commit.

## 2. What the remediation did (ADR-0018 §Decisions)
1. **Closed every ACTIVE M3 authorization.**
   - Tool: `tools/level1_close_m3_authorizations.py --apply` (new). It refuses while a groundwater runner holds the lock or a run is RUNNING. It first copies the register to `logs/level1/m3_authorizations_before_close_20261210T232227.json.log`.
   - **Result:**
     - 45 records: before, 42 ACTIVE and 3 CLOSED; after, **45 CLOSED**. Verification §F.4.
     - Only `status` and `record_sha256` changed. Each new hash equals `m3_gate.record_sha256`.
     - `M3-D-NAT-26-RAJASTHAN-C1` (run 477) is CLOSED.
   - **Register SHA-256:** `HEAD` (`18cd5c0`) `ae779b59…ed4c` → after `11dbf2dc…a661`.
2. **Restored `E:\Aqua` and `E:\MODEL`** from the Recycle Bin, unchanged. After the restore, `verify_m1.py` reproduced the M1 inventory (verification §F.2). `E:\classification model` (`$RKM3CNG`) stayed in the Recycle Bin. It later vanished on 2026-12-11 between about 09:25 and 10:09, from outside these sessions.
3. **Post-collection foundation rules** in `tools/verify_m0.py` and `tools/verify_m1.py`:
   - `collection_status` and the stage statuses are derived from M3–M5;
   - collected data is allowed in the git-ignored `data/`, `logs/`, `data_backup/` and `Manual/`;
   - the git remote rule allows one https `origin`, with no credentials;
   - new git-ignore probes.
4. **Test corrections:**
   - group G (`test_g_workspace.py`): `subprocess.run` is pinned to two functions;
   - group W (`test_w_m3_integration.py`): no ACTIVE record allowed;
   - group X (`test_x_m3_full_pipeline.py`): runs in its own workspace, plus an orphaned-round test;
   - group Y (`test_y_transmission_boundary.py`): `.venv_geo` skipped, plus an exact network-module allow-list;
   - pacer logging at full precision (`tools/tests/pipeline_fake_collector.py`);
   - M0 tests (`tools/tests/test_m0_foundation.py`).
5. **`config/project.json`:**
   - `collection_status` NOT STARTED → IN PROGRESS;
   - stage statuses: groundwater IN PROGRESS; rainfall, ET and GEC labels REVIEW PENDING;
   - nothing else.
6. **`README.md`** (3 lines): the authorizations are closed; the OneDrive copy of the checkpoint backup.
7. **Undocumented until now (H-4):** `level3_evapotranspiration/discover_state.py`. The only change is a docstring backslash escape (`\` → `\\`), which removes an invalid-escape warning. There is no behaviour change.

## 3. Files
| File | Change |
|---|---|
| `docs/decisions/ADR-0018-level1-remediation-and-post-collection-foundation-rules.md` | new |
| `tools/level1_close_m3_authorizations.py` | new |
| `config/m3_authorizations.json` | 42 records CLOSED |
| `config/project.json` | collection and stage statuses |
| `tools/verify_m0.py`, `tools/verify_m1.py` | post-collection rules |
| `tools/tests/test_m0_foundation.py`, `tools/tests/pipeline_fake_collector.py` | tests |
| `level1_groundwater/tests/test_g_workspace.py`, `test_w_m3_integration.py`, `test_x_m3_full_pipeline.py`, `test_y_transmission_boundary.py` | tests |
| `level3_evapotranspiration/discover_state.py` | docstring escape only |
| `README.md` | 3 status lines |

## 4. Tests and checks (from the round 2 verification, re-run under the network guard)
- **All test suites passed:** level1_groundwater 590, tools 128, the others OK (§F.1).
- **Verifiers passed:** `verify_m0` and `verify_m1 --full` both PASS at that time (§F.2).
- **Later failures, fixed in Level 7A:**
  - `verify_m0` began failing in Level 3 because of `.venv_ml`;
  - `verify_m1` began failing when `$RKM3CNG` vanished.
- **Re-run in Level 7A, after this commit:** see `docs/handoffs/LEVEL7A_CLEANUP_AND_RULES.md`.

## 5. Findings from the verification, and their state
| Finding | State |
|---|---|
| H-1 missing handoff | **Closed** by this file |
| H-2 uncommitted | **Closed**: committed in Level 7A on the operator's instruction |
| H-3 wrong ADR filename in the close tool's docstring | Fixed in the Level 7A follow-up commit |
| H-4 undocumented `discover_state.py` change | Documented here (§2.7) |
| H-5 README "verified copy … OneDrive" | Reworded in the Level 7A follow-up commit: "local OneDrive folder; cloud sync to be confirmed" |
| F3-1 group W checks the four C1 records only by ID | **Open** (implementation owner) |
| F3-2 dead `== 36` assertion | Fixed in the Level 7A follow-up commit |

## 6. Next recommended action
- Fix F3-1.
- ADR-0018 stays PROPOSED until the operator authorizes it.
