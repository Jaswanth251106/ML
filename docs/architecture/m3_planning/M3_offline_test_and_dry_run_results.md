# M3 Offline Planning: Test and Dry-Run Results

- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex.
- **Network:** none. No India-WRIS request was sent.
  - The planning code imports no transport or client (`test_planning_code_has_no_network_path`).
  - The collector suite's socket guard is active.
- **Working directory:** `E:\classification`; interpreter `.venv\Scripts\python.exe` (Python 3.13).

## 0. Current results: pre-collection safeguards (2026-12-03, 10:02–10:18 IST)
This section supersedes §1–§3 for the current code: ADR-0009 modules, groups S and T, and the
extended manifest. §1 onwards is kept as the record of the ADR-0007 planning run.

**Concurrency check before the run.**
- No file under `level1_groundwater/src` or `tests` had changed since 00:03 IST.
- No collector or test process was running.
- During the run, OpenAI Codex ran a read-only combined preliminary audit, from 10:08 to 10:14 IST
  (`docs/milestone_reports/M0_M1_M2_preliminary_combined_20261203043859.md`). It wrote only its own
  report and `logs/combined_20261203043859/`.

Logs: `logs/m3_offline/run_2026-12-03/`, with each command's exit code in `summary.txt`.

| Check | Command | Exit | Result |
|---|---|---|---|
| M3 groups Q, S, T | `.venv\Scripts\python.exe -m unittest level1_groundwater.tests.test_q_m3_planning level1_groundwater.tests.test_s_m3_safeguards level1_groundwater.tests.test_t_m3_discovery_revisit -v` | 0 | **101 passed**: Q 41, S 38, T 22. 0 failed, 0 errors, 0 skipped, 0 warnings |
| Collector suite (run 1, 10:03) | `.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t . -v` | 0 | **428 passed**, 0 failed, 0 errors, 0 skipped, 0 warnings |
| Collector suite (run 2, 10:14) | same | 0 | **428 passed**, same result |
| Tools suite (first run) | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v` | **1** | 61/63. Two failures (see below) |
| M0 foundation (first run) | `.venv\Scripts\python.exe tools\verify_m0.py` | **1** | FAIL on "no collected data": 6 files under `logs/m3_offline/` |
| M1 full (first run) | `.venv\Scripts\python.exe tools\verify_m1.py --full` | **1** | the same check failed; checked=11765, mismatches=[] |
| Tools suite (rerun) | same | 0 | **63 passed**, 0 skipped |
| M0 foundation (rerun, and again after collector run 2) | same | 0 | RESULT: PASS |
| M1 full (rerun) | same | 0 | RESULT: PASS, checked=11765, mismatches=[] |
| M2 sample verify | `.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile sample` | 0 | PASS: 30 attempts, 0 issues, 0 warnings, `requests_used` 30 of 30 |
| M3 dry run | `.venv\Scripts\python.exe level1_groundwater\plan_m3.py --today 2026-12-02 --out …` | 0 | DONE, `NO_NATIONWIDE_CLAIM`, 0 requests sent, checkpoint unchanged |
| M3 dry run (today) | same with `--today 2026-12-03` | 0 | identical except the recorded planning date; the end is still 2026-11-30 |

**Why the first tools, M0 and M1 runs failed.**
- The cause was **M3 output**, not a code defect. The previous M3 session left
  `logs/m3_offline/collector_suite.start` and `logs/m3_offline/dry_run_check/*.json|.md` (5 files).
  Only `.log` and `.txt` are allowed under `logs/`.
- Codex's combined audit independently reported the same six paths.
- **Corrected by relocation, not deletion.** All checksums were verified before and after:
  - `logs/m3_offline/dry_run_check/` was moved to `docs/architecture/m3_planning/dry_run_rev2/`. It is
    byte-identical to today's `--today 2026-12-02` output and is now the documented current dry run.
  - `collector_suite.start` became `collector_suite.start.log`. Its content (`18:32:26 / 18:33:43`)
    is unchanged.
- The duplicate outputs from my own dry runs were removed from `logs/`.
- **Operating rule:** dry-run output goes under `docs/architecture/m3_planning/`, never `logs/`.
- No test, verifier or allowance was weakened.

**Data integrity.**
- SHA-256 of all 156 files under `data/` is identical before and after every command. This includes
  the sample checkpoint `ed1730a8…5ae7`.
- `data/audit/m3` does not exist.
- No `logs/m2test_*` temporary folder is left behind.
- `config/m3_authorizations.json` does not exist, so no authorization is ACTIVE.

**415 versus 419: reproduced and explained.**
- The planner still generates exactly **415** monthly windows for the partial registry: 5 request
  triples from 2020-01 to 2026-11 (`origin_counts.PLAN = 415`).
- The manifest also lists **4** windows already in the sample checkpoint (`EXISTING`), for
  **419** rows: 8 DONE_VERIFIED and 411 PLAN_REQUIRED.
- Since ADR-0009, `plan_m3.py` prints the manifest row count (`"windows": 419`) where it used to print
  the planner count (415). The original `dry_run/` (23:36) already contained the same 419 rows.
- Between `dry_run/` and `dry_run_rev2/`:
  - the 419 `manifest_id`s are identical, and so is the `scope_id` (`44ca6f11…7e0c`);
  - no pre-existing field changed value in any row;
  - the only changes are the ADR-0009 D9 fields (`request_id`, `revisit_round`, `state_codes`,
    `district_source_names`, `acquisition_modes_observed`, `page_requirement`, `recovery_eligible`,
    `unresolved_reasons`, `attempt_uids`, `archived_provenance`, `budget_reference`).
- The report's "minimum 419 requests" counts the 8 verified rows too, so it is a conservative upper
  figure; 411 windows remain to register.
- **Determinism:** two runs on different days give byte-identical `discovery_tasks.json` and
  `coverage_matrix.json`. The manifest and summary differ only in the `today` fields.

**Discovery queue (dry_run_rev2):** 139 tasks.
- **State list:** 1, VERIFIED.
- **District lists:** 32 = 2 VERIFIED + 30 NOT_CHECKED.
- **Agency lists:** 106 = 3 VERIFIED + 103 NOT_CHECKED. There is one task per distinct district ID;
  same-name IDs are not merged.
- Agency tasks for the other 30 states are reported as `UNKNOWN` until their district lists exist.
  None is invented.

**Independent probes (outside the test suite, scratch only).**
- `m3_time` handles these cases correctly:
  - 2026-11-30 18:29 UTC → October, and 18:30 UTC (00:00 IST on December 1) → November;
  - 2027-01-01 → December 2026;
  - 2024-03-01 → February 1–29, and 2100-03-01 → February 1–28;
  - a naive clock or a string clock is refused;
  - an end inside the running month or in the future is refused, not clamped.
- `m3_gate.evaluate` on the real project state refuses `max_requests` of `None`, 0, −1, `True`, 1.5
  and `"35"`. Even 35 and 10⁹ are refused, with 4 or more reasons including
  `BLOCKED_BY_M2_INTEGRATION`. The M2 sample profile and checkpoint are refused. No checkpoint file was
  created.

## 1. Full verification run (17:35:26–17:38:05 UTC)
The run started only after the other session's M2 Revision 5 files had not changed for 5 minutes
(23:00–23:05 local). The SHA-256 of every `level1_groundwater/src` and `tests` file was identical
before and after the run (`SOURCE_STABLE_DURING_RUN`).

| Check | Command | Exit | Result |
|---|---|---|---|
| Collector suite | `.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t . -v` | 0 | **351 passed**, 0 failed, 0 errors, 0 skipped |
| Tools suite | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v` | 0 | **63 passed**, 0 failed, 0 skipped |
| M0 foundation | `.venv\Scripts\python.exe tools\verify_m0.py` | 0 | RESULT: PASS |
| M1 full | `.venv\Scripts\python.exe tools\verify_m1.py --full` | 0 | RESULT: PASS, checked=11765, mismatches=[] |
| Sample verify | `.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile sample` | 0 | PASS, 0 issues, 0 warnings, ledger 30 of 30 |

The 351 collector tests include:
- group Q (this work): **26/26 passed**;
- groups A–P;
- the other session's new group R (Revision 5) and its changes to groups M and P.

Groups A–P and R are M2 work and are not claimed or reviewed here.

## 2. Group Q tests (`level1_groundwater/tests/test_q_m3_planning.py`)
| Class | Tests | Covers |
|---|---|---|
| `DiscoveryTaskTests` | 5 | ledger-derived statuses (VERIFIED, FAILED, UNCHECKED, SOURCE_EMPTY_UNCONFIRMED, then CONFIRMED after a second response); durable task IDs and exact payloads; unknown agency tasks reported, not invented; UNCERTAIN, CONFLICTING, INCONSISTENT and RECOVERED rules |
| `ManifestTests` | 7 | manifest IDs equal the window IDs `cmd_plan` registers, and eligibility moves from PLAN_REQUIRED to RESUME_ELIGIBLE; unknown, unresolved, failed and unchecked geography never planned; shared-name IDs on one request; legacy rows counted, never planned; 2020-01..2026-11 = 83 windows with leap Februaries and inclusive end dates, contiguous, none open-ended; end policies and bounds; mode not a request dimension; case variants kept unless a VERIFIED alias applies (an UNVERIFIED alias suppresses nothing) |
| `CoverageTests` | 5 | partial registry → `NO_NATIONWIDE_CLAIM` with reasons; month classes from real collected and confirmed-empty windows; FAILED, NEEDS_REVIEW, PENDING, NOT_PLANNED and CONFLICT day classes and provisional days; a fully verified listing gives only `COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY`, with the caveat; provisional qualification |
| `BudgetTests` | 4 | phase A and B caps from pending tasks; used count from the durable ledger, discovery included; no authorization, the sample checkpoint or a malformed authorization allows 0; estimate arithmetic |
| `RevisitTests` | 1 | CURRENT_PERIOD, WAITING, DUE_FINAL_REVISIT and FINAL |
| `SafetyTests` | 4 | checkpoint bytes and directory listing unchanged, and no request reaches the fake server; missing or foreign checkpoints refused; no network imports; the CLI writes only its output folder and refuses `data/`, outside and legacy paths (resolved against a stand-in project root in the test's temporary folder) |

**Mutation check.** The scratch script re-introduced 12 defects into `m3_planning.py` and
`plan_m3.py`, ran group Q and restored the source, checked by SHA-256. Each mutation was killed:
1. the claim ignores blocking reasons;
2. one empty response confirms;
3. unknown districts are treated as discovered;
4. unverified registry rows are planned;
5. the bulk end includes the current month;
6. data-versus-empty conflicts are hidden;
7. the sample budget is reusable;
8. the ledger used count is ignored;
9. output under `data/` is allowed;
10. unresolved spellings are dropped silently;
11. provisional days are not tracked;
12. INCONSISTENT is treated as VERIFIED.

The first round killed 11 of 12. The surviving mutation ("unverified registry rows planned") led to
the legacy-rows test. A later round wrote into the real `data/audit/m3/`, because a test passed a real
relative path while the guard was disabled. The files were removed and the test was changed; see the
handoff §4.

## 3. Dry run on the M2 sample checkpoint (the only local evidence)
```text
.venv\Scripts\python.exe level1_groundwater\plan_m3.py --today 2026-12-02   ->  exit 0
{"status": "DONE", "claim": "NO_NATIONWIDE_CLAIM", "windows": 415, "network_requests_sent": 0, "checkpoint_unchanged": true}
```
- **Checkpoint digest:** SHA-256 `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7` before and
  after. The sample evidence digests (checkpoint, raw archive, processed, sample audit) are identical
  to the M2 Revision 4 baseline.
- **Reproducibility:** run twice, byte-identical summary.
- **Output:** `dry_run/`:

| File | SHA-256 |
|---|---|
| `dry_run_summary.json` | `103b298f14341e7b0e788c0391cb7220b60ec963787d21001acccf1bbf1dc393` |
| `discovery_tasks.json` | `44a3a6a68f14ddda1f8ce8bc84d359010f498fee850fc351bbcdc7ba08fd0fa4` |
| `collection_manifest.json` | `2eb7d924731a8c56a90d61baf08fb1d68b005403041bc82913fa9de3ecb0135f` |
| `coverage_matrix.json` | `673170abc79a4a238920080aa60622da471389ba9f88f90be3434be53f913117` |
| `dry_run_report.md` | `07c9d5b783b3dcb9e1c161a67d0337a91452491624a6bab25fdfbd9cc45a715c` |

### Key results
**Discovery tasks:**

| Task kind | Verified | Unchecked |
|---|---|---|
| State list | 1 | — |
| District lists | 2 | 30 |
| Agency lists | 3 | 103 |

Agency tasks for the districts of 30 states cannot be enumerated yet (UNKNOWN).

**State geography:** 30 `DISTRICTS_UNDISCOVERED` and 2 `AGENCIES_PARTIALLY_DISCOVERED` (Tamil Nadu,
Rajasthan).

**Claim:** **NO_NATIONWIDE_CLAIM**. Blocking reasons:
- 32 states not fully discovered;
- 12,506 triple-days NOT_PLANNED.

**Manifest:** 2020-01-01..2026-11-30 (LAST_COMPLETE_MONTH).
- 5 request triples and 415 windows.
- Eligibility: 4 `DONE_VERIFIED` and 411 `PLAN_REQUIRED`. The 4 are sample windows with the same
  monthly identity. M3 uses a new checkpoint, so for M3 they are evidence of the method, not M3
  coverage.
- 103 districts excluded as UNKNOWN geography.
- 0 unresolved spellings.
- 1 unverified case-variant group kept: Rajasthan, JAIPUR/Jaipur, CGWB.

**Triple-days over the range:** COLLECTED 61; SOURCE_CONFIRMED_EMPTY 63; NOT_PLANNED 12,506.

**Request estimate for these 415 windows (assumptions):**
- minimum 415;
- ceiling without splits 8,300;
- sample-like scenario 2,127 (about 1.2 h at 0.5 requests per second).

**Discovery budget proposal:**
- phase A: base 31, cap **35**;
- phase B (agency lists known now): base 103, cap 137, to be recomputed after phase A.

**Budget ledger:** no M3 authorization, so **0 requests allowed**.

**Revisit schedule (sample windows):** 8 FINAL, all completed long after their periods.

## 4. Files created or changed by tests
- Group Q uses temporary folders under `logs/`, removed on cleanup. 0 `logs/m2test_*` folders remain.
- After the run, `data/` holds only:
  - `audit/m1`;
  - `audit/m2`;
  - `checkpoints/groundwater_m2_sample.sqlite`;
  - `raw/groundwater/m2_sample`;
  - processed `m2_sample`.
- No M3 collection path exists.
