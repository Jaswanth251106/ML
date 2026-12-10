# Handoff Report — M3: Nationwide Groundwater Collection (OFFLINE PLANNING ONLY)

> Implementation handoff from Claude Code to OpenAI Codex for independent review of the **offline
> M3 plan**. M3 itself is **NOT STARTED**. No India-WRIS request was made, and no collection path
> (`data/raw/groundwater/collection`, `data/checkpoints/groundwater.sqlite`, `data/audit/m3`) exists.

> **Update 2026-12-03:** §11 adds the offline pre-collection safeguards (ADR-0009) and their
> verification. **Current verdict: M3 OFFLINE DEVELOPMENT READY FOR CODEX REVIEW. Live execution is
> blocked by M2.** §1–§10 are the original planning handoff. Where they conflict, §11 governs: for
> example, PL-2 to PL-8 and the Phase A figure of 35, which is now 37.

## 1. Summary
- **Milestone ID:** M3 — Nationwide Groundwater Collection (offline preparation).
- **Responsible agent:** Claude Code. **Role:** implementation. **Reviewer:** OpenAI Codex.
- **Date and time:** 2026-12-02, about 22:15–23:30 local (UTC+05:30).
- **Authorization:** the user's brief "M3 nationwide groundwater collection: Claude Code — offline
  planning and implementation". It permits **M3 offline preparation only**:
  - no live request;
  - M2 unchanged unless a defect blocks planning (none did);
  - no Recycle Bin access;
  - stop before live collection.
- **Resulting status:** M3 **NOT STARTED**; M2 **REVIEW PENDING**. Neither `config/project.json` nor
  either status was changed.
- **Readiness:** **M3 OFFLINE PLAN READY FOR CODEX REVIEW.** Live collection is **not** ready (§7–§8).
- **Design record:** `docs/decisions/ADR-0007-m3-offline-planning.md`.

### Concurrent work observed (single-writer note)
From 22:52 local, another interactive Claude Code session (`classification-cc`) was writing an
**M2 "Revision 5"**, the answer to Codex's Revision 4 FAIL:
- `src/evidence.py`, `src/pagination.py`, `src/audit.py`, `src/__init__.py`;
- tests `helpers.py`, `test_m`, `test_p` and the new `test_r_provenance_and_constraints.py`.

This M3 task did not edit any of those files, the M2 handoff, or the M2 section of `MILESTONES.md`.
A brief edit of mine to the M2 section was reverted, to leave that section to its owner. The full
test run in §6 was made only after those files had been quiet for 5 minutes. It therefore includes
whatever Revision 5 state was on disk at that time. That state is the other session's work and is
not reviewed here.

## 2. Files created
| Path | Purpose |
|---|---|
| `level1_groundwater/src/m3_planning.py` | Offline planning library: discovery tasks, manifest, coverage matrix and claim guard, estimates, budget phases and ledger status, revisit schedule, dry run. Read-only; no network imports |
| `level1_groundwater/plan_m3.py` | Dry-run CLI. Reads the checkpoint with `immutable=1`; SHA-256 before and after; refuses output under `data/`, outside the project or in legacy folders |
| `level1_groundwater/tests/test_q_m3_planning.py` | Group Q, 26 offline tests |
| `docs/architecture/m3_planning/M3_nationwide_discovery_plan.md` | Deliverable 1 |
| `docs/architecture/m3_planning/M3_historical_availability_plan.md` | Deliverable 2 |
| `docs/architecture/m3_planning/M3_collection_architecture_and_manifest.md` | Deliverable 3 |
| `docs/architecture/m3_planning/M3_api_budget_authorization_proposal.md` | Deliverable 4 |
| `docs/architecture/m3_planning/M3_coverage_audit_specification.md` | Deliverable 5 |
| `docs/architecture/m3_planning/M3_recovery_and_late_arrival_strategy.md` | Deliverable 6 |
| `docs/architecture/m3_planning/M3_offline_test_and_dry_run_results.md` | Deliverable 7 |
| `docs/architecture/m3_planning/dry_run/` (5 files) | Dry-run output on the M2 sample checkpoint |
| `docs/decisions/ADR-0007-m3-offline-planning.md` | Decisions D1–D7 |
| `docs/handoffs/M3_implementation_report.md` | This handoff (deliverable 8) |

## 3. Files modified
| Path | Change |
|---|---|
| `MILESTONES.md` | M3 section only: an "Offline planning" line and updated known blockers. Status stays NOT STARTED |
| `level1_groundwater/README.md` | Status note, test count (306, group Q), `m3_planning.py` module row, "M3 offline planning" section |

**Not modified:**
- every M2 source module and every M2 test;
- `config/*.json`;
- the M2 handoff and readiness reports;
- the Codex report;
- the sample checkpoint, archive, processed output and audit;
- earlier AquaViz projects;
- the Recycle Bin.

## 4. Files removed
| Path | Reason |
|---|---|
| `data/audit/m3/plan/` (5 files, created 22:44 local) | Written by my own mutation check. The mutation "output under data/ allowed" disabled the guard while a group-Q test passed a real relative path. The files were dry-run output of a test registry (checkpoint under `logs/m2test_*`), not data. I removed them and changed the test so that it resolves paths against a stand-in project root inside its temporary folder. A regression can no longer reach the real `data/`. |

## 5. Existing evidence reused (read-only)
- **Sample checkpoint** `data/checkpoints/groundwater_m2_sample.sqlite` (SHA-256 `ed1730a8…5ae7`, unchanged):
  - 32-entry state list;
  - district lists of Tamil Nadu (41 IDs) and Rajasthan (65 IDs);
  - agency lists of 3 district IDs;
  - 8 windows;
  - a 30-attempt ledger.
- **Sample export:** telemetric cadence of 6 hours for 64 stations; manual 0.
- **Registry analysis:**
  - two district-ID schemes (Rajasthan: 31 title/upper-case name pairs; Tamil Nadu: 6 exact-name
    pairs);
  - 74 of 106 rows share a name;
  - Jaipur's two IDs list different agencies.
- **M1 asset GW05:** the legacy pilot's India-WRIS responses (Recycle Bin, not opened): 769,928
  records from 2020-01-01 to 2026-06-04 in 4 districts. This is evidence that the source has served
  2020 data for some districts.
- **M2 code reused unchanged:** planner, window IDs, geography, ledger, collector.
- **Codex M2 report:** items and residual limits.

## 6. Commands executed and results
See `docs/architecture/m3_planning/M3_offline_test_and_dry_run_results.md` for full detail.

Full run: 17:35:26–17:38:05 UTC, after the other session's files had been quiet for 5 minutes.
The source files were unchanged during the run.

| Test / check | Command | Exit | Result |
|---|---|---|---|
| Collector suite | `.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t . -v` | 0 | PASS: 351 passed, 0 failed, 0 errors, 0 skipped. Group Q **26/26**; the total includes the other session's group R |
| Tools suite | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v` | 0 | PASS: 63/63, 0 skipped |
| M0 foundation | `.venv\Scripts\python.exe tools\verify_m0.py` | 0 | PASS |
| M1 full | `.venv\Scripts\python.exe tools\verify_m1.py --full` | 0 | PASS: 11,765 re-hashed, 0 mismatches |
| Sample verify | `.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile sample` | 0 | PASS: 0 issues, 0 warnings, 30/30 |
| M3 dry run | `.venv\Scripts\python.exe level1_groundwater\plan_m3.py --today 2026-12-02` | 0 | DONE: `NO_NATIONWIDE_CLAIM`, 415 windows, 0 requests, checkpoint unchanged; byte-identical on re-run |
| Mutation check (scratch) | 12 mutations of `m3_planning.py` and `plan_m3.py` against group Q | — | 12/12 killed; source restored and checked by SHA-256 |
| Sample digests | checkpoint, raw archive, processed, sample audit | — | identical to the M2 Revision 4 baseline |

An earlier full run (17:20 UTC) failed:
- it collided with the other session's half-written Revision 5: `test_r` imported a function not yet
  in `evidence.py`;
- my own stray `data/audit/m3` files (§4) made 1 group-Q test, 2 tools tests, `verify_m0` and
  `verify_m1` fail.

Both causes were resolved before the run above.

## 7. Pre-live corrections (none implemented here; each needs review, and some need authorization)
| ID | Problem (evidence) | Required before | Proposed correction |
|---|---|---|---|
| **PL-1** | M2 not accepted. Codex's Revision 4 re-verification: FAIL, two HIGH findings (`evidence.py:287` legacy rules chosen by mutable `runs.code_version`; `evidence.py:164` advertised record count lost on re-fetch). Revision 5 appears to be in progress in another session | any live request | M2 corrected and verified by Codex; M2 COMPLETED |
| **PL-2** | `profiles.collection.request_budget` is `null`, and `collector._client` allows a `collection` run without `--max-requests`: the ledger then has **no limit** | phase A | refuse a `collection` run without a cumulative budget; set it to the authorized total; keep a per-invocation `--max-requests` |
| **PL-3** | `cmd_discover` re-requests the state list on every invocation, fetches agency lists only for districts named on the command line, and stops the whole run at the first failing task | phase A | task-level discovery driver over `m3_planning.discovery_tasks`: skip VERIFIED and confirmed tasks, record failures and continue, cap per phase |
| **PL-4** | An empty agency list is accepted after one response, and `registry_summary` counts a district without agency rows as "without agency list" for ever | phase B | second independent confirmation (as for data windows); the registry summary counts confirmed-empty districts as checked (already done in `m3_planning`) |
| **PL-5** | `tools/verify_m0.py` forbids the M3 paths (`data/raw/groundwater/collection`, `data/checkpoints/groundwater.sqlite`, `data/audit/m3`) | M3 start | ADR and verify_m0 allowance tied to M3 IN PROGRESS, as ADR-0004 did for the sample |
| **PL-6** | A verified window can never be re-requested in the same checkpoint, so late arrivals need revisit rounds | first revisit round | `revisit_<YYYYMM>` profiles (config) and an offline round-comparison tool |
| **PL-7** | `collection.end_date` is `"today"`, which creates an open-ended current-month window | phase D | operating rule `plan --end <last day of previous month>` (or a config value), recorded per batch |
| **PL-8** | Archive size unknown; the sample averages about 516 bytes per record including sidecars | phase D | free-space check against the estimate before each batch; the batch's run note records it |

## 8. Exact conditions before any live collection
1. Codex verifies the M2 corrections and M2 is **COMPLETED** (PL-1).
2. Codex reviews this offline plan, and every finding is resolved.
3. The user authorizes M3 to start. Only then are `config/project.json` and `MILESTONES.md` set to
   M3 IN PROGRESS.
4. PL-2, PL-3 and PL-5 are implemented, tested offline and reviewed. PL-4 is required before phase B,
   PL-7 and PL-8 before phase D, and PL-6 before the first revisit round.
5. The user authorizes **phase A, at most 35 requests**. The authorization is recorded with its phase,
   checkpoint, number, who and when, and the collection profile's cumulative budget is set to it.
6. Phases B, C and D are each authorized separately, with caps recomputed from the previous phase's
   evidence. Each batch's job scope (`scope_id`, states, dates, budget) is recorded before it starts.
7. The legacy preservation decision is the user's. **No M3 runtime component depends on the Recycle
   Bin.** `legacy_registry_snapshot` is used only by an explicit `--import-legacy-registry`, which the
   plan never uses. The risk remains that emptying the Recycle Bin destroys the pilot evidence: 1,191
   responses, 769,928 records.

## 9. Blockers
- PL-1: M2 is not COMPLETED.
- No authorization for M3 start or any live request.
- PL-2 to PL-8 are outstanding.
- The legacy preservation decision is outstanding.

## 10. Changes requiring independent review
- `m3_planning.py` and `plan_m3.py`:
  - read-only guarantees;
  - discovery status rules;
  - manifest identity equals `cmd_plan`;
  - coverage classes and the claim guard;
  - budget ledger rules;
  - revisit classes.
- The phase A cap (35) and the phase structure.
- The revisit-round design (ADR-0007 D3), chosen instead of a schema change.
- The mode decision (ADR-0007 D2).

---

## 11. Offline pre-collection development (2026-12-02 23:30 – 2026-12-03 10:30 IST)

- **Authorization:** the user's brief "M3 nationwide groundwater collection — complete offline
  pre-collection development". It allows **offline work only**:
  - no India-WRIS contact;
  - no change to M2-owned code;
  - no active authorization;
  - no checkpoint reset;
  - no Recycle Bin access;
  - no self-approval.
- **Work.** Two Claude Code sessions worked on it in turn, as the M3 owner:
  - the first (to 00:03) implemented the modules, tests, ADR-0009 and the documents;
  - the second (this update, from 10:00) re-reviewed them against the brief, ran the full
    verification, fixed the misplaced dry-run output and wrote this section.
- **Codex.** OpenAI Codex ran a read-only combined preliminary audit of M0, M1 and M2 at 10:08–10:14
  (`docs/milestone_reports/M0_M1_M2_preliminary_combined_20261203043859.md`). That audit is not a
  review of M3.
- **Status unchanged:** M3 **NOT STARTED**; M2 **REVIEW PENDING**. `config/project.json` was not
  touched.

### 11.A Implementation summary
These are the safeguards the brief requires. Each is implemented offline and tested against temporary
SQLite fixtures and fake transports. None can send a request today.

| Brief § | Safeguard | Module | Tests |
|---|---|---|---|
| 4A | Fail-closed live-execution gate | `src/m3_gate.py` | S `GateTests` (13) |
| 4B | Resumable discovery task queue and driver | `src/m3_discovery.py` | T `DiscoveryDriverTests` (14) |
| 4C | Empty agency-list confirmation | `src/m3_discovery.py` | T (empty, conflict, categories) |
| 4D | Last complete month, from a supplied clock | `src/m3_time.py` | S `LastCompleteMonthTests` (6) |
| 4E | Revisit rounds for late arrivals | `src/m3_revisit.py` | T `RevisitComparisonTests` and `RevisitRoundPlanningTests` (8) |
| 4F | Disk-space preflight | `src/m3_preflight.py` | S `PreflightTests` (6) |
| 4G | Narrow M3 path allowance (data only; the verifier patch is proposed) | `src/m3_paths.py` | S `PathGuardTests` (5) |
| 5–6 | Coverage recheck and extended manifest | `src/m3_planning.py`, `plan_m3.py` | S `ManifestExtensionTests` and `NationalCoverageRecheckTests` (5) |
| 7 | No network; no writes to the real `data/` | all M3 modules | S `NetworkIsolationTests` (2); a `data/` snapshot guard in Q, S and T |

Design rationale: ADR-0009, D1–D10.

### 11.B Files created or changed
**Created** (first session, 2026-12-02 23:43 – 2026-12-03 00:03):
- `level1_groundwater/src/m3_gate.py`, `m3_discovery.py`, `m3_time.py`, `m3_revisit.py`,
  `m3_preflight.py` and `m3_paths.py`;
- `level1_groundwater/tests/test_s_m3_safeguards.py`, `test_t_m3_discovery_revisit.py` and
  `m3_support.py`;
- `docs/decisions/ADR-0009-m3-pre-collection-safeguards.md`;
- in `docs/architecture/m3_planning/`: `M3_m2_integration_requirements.md`,
  `M3_verify_m0_path_allowance_proposal.md`, `M3_phase_A_authorization_request.md` and
  `M3_phase_A_authorization_draft.json` (a DRAFT record, not ACTIVE, outside `config/`).

**Changed** (first session):
- `level1_groundwater/src/m3_planning.py` and `level1_groundwater/plan_m3.py`: manifest fields,
  Phase A requirement, live-gate status;
- `level1_groundwater/tests/test_q_m3_planning.py`: `data/` guard; 41 tests;
- `level1_groundwater/README.md`;
- `MILESTONES.md`: M3 section only.

**This session (2026-12-03):**
- **Moved** `logs/m3_offline/dry_run_check/` (5 files) to `docs/architecture/m3_planning/dry_run_rev2/`.
  Checksums were verified, and the files are byte-identical to the current `--today 2026-12-02`
  output.
- **Renamed** `logs/m3_offline/collector_suite.start` to `collector_suite.start.log`. The content is
  unchanged.
- **Created** `logs/m3_offline/run_2026-12-03/`: command logs and `summary.txt`.
- **Edited:**
  - `docs/architecture/m3_planning/M3_offline_test_and_dry_run_results.md` (§0 added);
  - this handoff (header note and §11);
  - `MILESTONES.md` (M3 section only);
  - `level1_groundwater/README.md` (the dry-run output location);
  - ADR-0009 (D10 output-location note).

**Not changed:**
- any M2 module (`api_client`, `collector`, `evidence`, `pagination`, `checkpoint`, `audit` and the
  rest), any M2 test (groups A–P and R), `collect_groundwater.py`;
- `tools/verify_m0.py`, `tools/verify_m1.py`, `tools/tests/`;
- `config/*.json`, ADR-0007, ADR-0008;
- the M2 handoff, the Codex reports;
- `data/` (156 files, all hashes identical);
- legacy projects, the Recycle Bin.

### 11.C Request-budget safety
- **Gate conditions.** `m3_gate.evaluate` allows a live phase only when **all** of these hold, and it
  lists every one that fails:
  - `max_requests` is a positive integer. `None`, 0, negative values, bool, float and string are
    refused; **missing never means unlimited**.
  - The authorization ID appears exactly once in the durable register `config/m3_authorizations.json`.
    That register is absent today, which means nothing is authorized.
  - The record is ACTIVE, its content hash matches, and it records who authorized it and when.
  - The record's phase, endpoints, checkpoint and scope match the request: task IDs for discovery,
    the manifest `scope_id` for data.
  - **Budget** comes from the durable SQLite ledger, never from a counter in memory:
    - per authorization: tagged attempts plus `max_requests` must not exceed the cap;
    - per run: `max_requests` must not exceed the per-run limit;
    - per checkpoint: all attempts, including untagged runs, plus `max_requests` must not exceed the
      sum of ACTIVE caps.
  - The M2 sample profile and checkpoint (30/30, closed) are refused by path and by recorded profile.
  - M2 is COMPLETED and M3 is IN PROGRESS.
  - The preflight decision is PROCEED or PROCEED_WITH_OPERATOR_APPROVAL.
  - `M2_GATE_INTEGRATION` is True.
- **Hard block.** `M2_GATE_INTEGRATION = False`, because the M2 CLI can still start an unbounded
  `collection` run (`profiles.collection.request_budget = null`; PL-2). A process that never calls the
  gate cannot be stopped by it. Every decision is therefore `BLOCKED_BY_M2_INTEGRATION` today. This
  session confirmed it on the real project state, even with `max_requests` 35 or 10⁹.

### 11.D Resumable discovery design
- **Task records.** Each task (`m3_discovery.task_records`) carries:
  - a durable `task_id`;
  - its kind, and the state and district context with source IDs;
  - its exact payload and status, with an outcome category;
  - its attempt count and attempt UIDs;
  - retry eligibility and the failure reason;
  - the archived evidence reference;
  - the last-attempt and last-verification times.

  All of it is **recomputed from the checkpoint ledger**, so the queue cannot drift from the evidence.
- **Driver behaviour.** The driver (`run_phase`):
  - sends each task at most once per invocation;
  - never repeats VERIFIED or CONFIRMED_EMPTY tasks;
  - keeps failed tasks queued, and they reach operator review after 3 invocations;
  - continues past per-task failures;
  - stops on rate limit, unknown response or authentication;
  - defers out-of-scope work instead of sending it.
- **Crash recovery** is tested: the phase is interrupted, then resumed without repeats.
- **Agency tasks** exist per **district ID**. Same-name IDs (for example Jaipur 384 and 108116) are
  separate tasks and keep their original source names. Unverified aliases suppress nothing.

### 11.E Agency-list confirmation
- **Outcomes:**
  - CONFIRMED_EMPTY;
  - FIRST_EMPTY_RESPONSE;
  - API_ERROR;
  - RATE_LIMITED;
  - TRANSIENT_ERROR;
  - SOURCE_UNAVAILABLE_COMBINATION (HTTP 404/410 or application 404);
  - UNKNOWN_RESPONSE;
  - AUTH_REQUIRED;
  - OUTCOME_UNCERTAIN;
  - CONFLICTING_RESPONSES.
- **When empty counts as confirmed.** A first empty response is confirmed only by a later
  invocation, with distinct archived files (the M2 empty-evidence contract).
- **Conflicts.** An OK response after an empty one sends the task to operator review.
- **No fabricated availability.** Source-unavailable combinations are recorded, not inferred.

### 11.F Date window and revisit rounds
- **Bulk end.** `m3_time.last_complete_month(now)`:
  - uses an aware clock, converted to IST, and never reads the system time;
  - on 2026-12-02 or 2026-12-03 it gives November 2026 (2026-11-01 to 2026-11-30);
  - handles year, leap and month boundaries;
  - refuses naive clocks;
  - refuses running-month and future ends instead of clamping them.

  It agrees with `m3_planning.planning_end` for every day from 2019-12-25 to 2030-01-09.
- **Revisits.**
  - R00 is the base collection. R01–R99 each have their own checkpoint and raw folder; earlier rounds
    are never reset.
  - Limits: at most 24 rounds, 3 revisits per window and a 7-day gap. A window revisited after the
    late-arrival lag becomes final, so there are no infinite loops.
  - `compare` keys observations by station, time and datatype, keeping every provenance. It marks
    each key DUPLICATE, LATE_ARRIVAL or CONFLICT, and flags ABSENT_IN_LATER_ROUND.
  - Conflicts stay visible and are excluded from the merged view.
  - An altered archived body is reported and contributes nothing.

### 11.G Disk-space safeguards
- **Components.** `m3_preflight` estimates:
  - responses;
  - sidecars;
  - file-allocation overhead (4 KiB clusters);
  - checkpoint growth with journal headroom;
  - audit output;
  - a safety margin, plus a 5 GiB drive reserve.

  Shared drives are charged once.
- **Estimates are assumed.** Per-request sizes are **ASSUMED** until Phase A and B measure them, so the
  estimate is UNCERTAIN.
- **Decisions.**
  - **Uncertain estimate:** proceeding needs an operator approval reference, and the ×3 upper bound
    must also fit.
  - **Insufficient space:** blocks before any request, whatever the approval.
  - **Unmeasurable drive:** blocks.
- **Testing.** Tests use mocked free-space values, and the preflight writes nothing. Nationwide
  capacity is **not** estimated as an exact figure.

### 11.H Geographic coverage and manifest
- **Registry (the sample checkpoint is the only local evidence).**
  - 32 state entries;
  - district lists for 2 states: Tamil Nadu (41 IDs) and Rajasthan (65 IDs);
  - agency lists for 3 of 106 district IDs.
- **Unresolved source coverage.**
  - Mizoram, Sikkim, Ladakh and Lakshadweep are absent from the source state list.
  - Andaman and Nicobar, and Dadra and Nagar Haveli and Daman and Diu, match only by unverified
    correspondence.
  - The districts of 30 states are UNDISCOVERED.
  - 2020 availability and manual-mode availability are UNKNOWN.
  - The claim is `NO_NATIONWIDE_CLAIM`.
- **Discovery queue:** 139 tasks (1 + 32 + 106). Agency tasks for 30 states are reported as UNKNOWN,
  never invented.
- **Manifest.**
  - **The 415 figure is reproduced:** 415 planner windows, plus 4 existing sample windows, gives 419
    manifest rows: 8 verified and 411 to register.
  - **Changes.** The only change since ADR-0007 is that the CLI now reports manifest rows. Manifest
    IDs and `scope_id` are unchanged, and only ADR-0009 D9 fields were added.
  - **Determinism.** Output is byte-identical across runs. Unregistered rows claim no attempt,
    receipt, record or acquisition mode.
  - **Evidence.** Details are in `M3_offline_test_and_dry_run_results.md` §0, and the output in
    `dry_run_rev2/`.

### 11.I Offline test results (2026-12-03, 10:02–10:18 IST; logs in `logs/m3_offline/run_2026-12-03/`)
| Check | Exit | Result |
|---|---|---|
| M3 groups Q + S + T | 0 | 101 passed (41 + 38 + 22), 0 skipped, 0 warnings |
| Collector suite, run twice | 0 | 428 passed each time, 0 failed, 0 skipped, 0 warnings |
| Tools suite | 1, then 0 | first run 61/63 (the misplaced M3 output, see below); after relocation 63/63 |
| `tools\verify_m0.py` | 1, then 0 | the same cause; then PASS twice |
| `tools\verify_m1.py --full` | 1, then 0 | the same cause; then PASS, 11,765 re-hashed, 0 mismatches |
| `collect_groundwater.py verify --profile sample` | 0 | PASS, 30/30, 0 issues |
| `plan_m3.py --today 2026-12-02` and `--today 2026-12-03` | 0 | DONE, `NO_NATIONWIDE_CLAIM`, 0 requests, checkpoint unchanged |

- **The first failures were M3's own fault.** The previous M3 session left dry-run JSON and MD files
  and a `.start` file under `logs/`. They were fixed by relocation; no rule or test was weakened.
- **Mapping to the brief's §7 list:**

  | Brief item | Tests |
  |---|---|
  | 1–3: authorization, limit, exhausted budget | S `GateTests` |
  | 4, 14: interruption and crash | T `test_crash_mid_phase…` and `test_phase_a_runs…resumes…` |
  | 5: duplicate names | T `test_duplicate_district_names…` |
  | 6: agency failure | T `test_agency_failure_categories` and `test_api_error…` |
  | 7: empty confirmation | T `test_empty_agency_list…` |
  | 8–9: late arrivals and dedupe | T `test_multiple_rounds…` |
  | 10: last complete month | S `LastCompleteMonthTests` |
  | 11: disk space | S `PreflightTests` |
  | 12: cross-project paths | S `PathGuardTests` |
  | 13: determinism | S `test_manifest_is_deterministic` |
  | 15: no network | S `NetworkIsolationTests` |

- **The earlier stray-write incident cannot recur.** Every M3 test runs in a temporary folder under
  `logs/m2test_*`, which is removed afterwards. A `data/` snapshot guard fails the test if `data/`
  changes or `data/audit/m3` appears. After both suite runs, no `m2test_*` folder remained, and all
  156 `data/` hashes were unchanged.

### 11.J M2 integration still required (M2-owned; proposed, not applied)
Details are in `docs/architecture/m3_planning/M3_m2_integration_requirements.md`.
- **IR-1:** a `collection` run refuses to start without a gate decision. Its cumulative and invocation
  budgets come from the decision (PL-2).
- **IR-2:** discovery goes through the resumable M3 driver: no unconditional state-list re-request,
  and continue past per-task failures (PL-3).
- **IR-3:** `plan` ends at the last complete month (PL-7).
- **IR-4:** the `tools/verify_m0.py` M3 path allowance, as specified in
  `M3_verify_m0_path_allowance_proposal.md` (PL-5), with its negative tests. The current verifier still
  forbids every M3 path (test S).
- **IR-5:** the M2 owner's tests for IR-1 to IR-3.
- **New (Codex combined audit, 2026-12-03).** M2 Revision 5 has a reproducible **false completion**.
  - **Scenario:** after an invalidated receipt, the advertising attempt's `http_status` is set to 503
    in the ledger while its sidecar still says 200. A short re-fetch (11 of 20 advertised records) then
    becomes VERIFIED_COMPLETE, and `verify` and audit both pass.
  - **Ownership:** this is M2-owned (evidence and pagination). M3 depends on it, because M3 data phases
    rely on M2 completeness verdicts.
  - **Action:** not touched here.

### 11.K Prerequisites before live Phase A (all required, in order)
1. M2 corrected for the Codex finding above, independently verified, and **COMPLETED**.
2. Codex independent review of this M3 offline work (ADR-0007, ADR-0009, groups Q, S and T), with
   every finding resolved.
3. IR-1 to IR-5 applied by the M2 or verifier owner and verified. `M2_GATE_INTEGRATION` is then
   flipped in a reviewed change.
4. The user authorizes M3 to start: `config/project.json` and `MILESTONES.md` set M3 to IN PROGRESS.
5. **The user decides the Phase A cap.**
   - **Recommended: 37** = 1 state list + 32 district lists + 4 retries in the new M3 checkpoint.
   - **The brief's 35** assumes the Tamil Nadu and Rajasthan district lists are already verified, but
     they are verified only in the closed sample checkpoint, whose evidence the M3 ledger cannot
     reference. With 35 the plan still fits, but the retry allowance shrinks to 2.
6. **The user activates the record.**
   - Activation means `status` ACTIVE, `authorized_by`, `authorized_date`, a re-hash, and appending the
     record to `config/m3_authorizations.json`.
   - The source is the draft `M3_phase_A_authorization_draft.json` (`M3-A-0001`, per-run limit 20).
   - **No active token exists, and none was created.**
7. A disk preflight passes for the Phase A checkpoint and archive location.
8. Phases B, C and D are each authorized separately. Their caps are recomputed from the previous
   phase's ledger: Phase B = one agency list per district ID that Phase A lists, plus empty
   confirmations and retries.
- **Legacy preservation.** The decision on the legacy assets (1,191 response archives in the Recycle
  Bin) remains the user's. No M3 component reads or depends on the Recycle Bin.

### 11.L Readiness for Codex review
- **Ready for review.** Every M3 safeguard that can be built offline without M2-owned changes is
  implemented, documented (ADR-0009) and tested. Suites and verifiers pass with real exit codes.
- **Points for the reviewer:**
  - the gate's attribution of spending by `runs.command` tag; it works only once IR-1 writes that
    tag;
  - the 37 versus 35 recommendation;
  - the preflight's ASSUMED basis;
  - the revisit limits (24 rounds, 3 revisits per window, 7 days);
  - the path allowance proposal;
  - the relocation of the earlier session's dry-run output (11.B).
- **Live work stays blocked** by M2, as recorded in 11.J and 11.K.

**Verdict: M3 OFFLINE DEVELOPMENT READY FOR CODEX REVIEW.** Live Phase A is separately **blocked by
M2 integration and M2 completion**. M3 remains NOT STARTED. Nothing is self-approved.

## 12. Integration and controlled-execution preparation (2026-12-03, 11:00 – 12:05 IST)

- **Authorization.** The user's brief "M3 — start implementation and controlled execution
  preparation" allows:
  - offline integration only;
  - no live India-WRIS request;
  - no activation of `M3-A-0001`;
  - no change to M2-owned code while the M2 Revision 7 session edits it;
  - `M2_GATE_INTEGRATION` kept False;
  - no self-approval.
- **Workflow change, the user's decision.** OpenAI Codex is retired. A separate Claude Code
  verification session reviews this work, and the user authorizes it (ADR-0013). Earlier Codex reports
  are kept unchanged.
- **Status unchanged.** M3 **NOT STARTED**, on purpose (ADR-0012 D7); M2 **REVIEW PENDING**.
  `config/project.json` was not touched. No request was sent.

### 12.A Requirement status
| Req | State | Where |
|---|---|---|
| IR-1 authorization/budget | **M3 path implemented**. Collector part: exact patch, **not applied** (M2-owned) | `m3_collect.py discover`, `m3_gate`; `M3_collector_integration_patch.md` |
| IR-2 resumable discovery | Implemented. Phase A stops on state-list drift; the collector refusal is in the patch | `m3_discovery` 0.2.0, `m3_phase_report` |
| IR-3 dates | Implemented (`collection_segments`); collector `cmd_plan` is in the patch | `m3_time` |
| IR-4 / H3 | Implemented | `tools/verify_m0.py`, tools tests (9 new) |
| IR-5 tests | Group W (43) for the M3 path; collector tests are in the patch §4, proven in memory 5/5 | `tests/test_w_m3_integration.py`, `check_collector_patch.py` |

### 12.B Files
- **Created:**
  - `level1_groundwater/m3_collect.py`
  - `level1_groundwater/src/m3_phase_report.py`
  - `level1_groundwater/tests/test_w_m3_integration.py`
  - `docs/decisions/ADR-0012-m3-collector-integration.md`
  - `docs/decisions/ADR-0013-claude-code-verification-workflow.md`
  - in `docs/architecture/m3_planning/`:
    - `M3_collector_integration_patch.md`
    - `check_collector_patch.py`
    - `M3_phase_A_authorization_draft_rev2.json` (DRAFT)
    - `M3_phase_A_execution_procedure.md`
    - `M3_integration_verification_checklist.md`
  - logs in `logs/m3_integration/`
- **Modified (M3-owned or shared docs):**
  - `src/m3_time.py`, `src/m3_gate.py`, `src/m3_discovery.py`, `src/m3_planning.py` (fixes a leaked
    SQLite handle and an uncaught `DatabaseError` on a corrupt checkpoint)
  - `tools/verify_m0.py`, `tools/tests/test_m0_foundation.py`
  - `AGENTS.md`, `CLAUDE.md` (shared block changed identically), `README.md`
  - `MILESTONES.md` (role lines from M3 onward, plus the M3 section; M0–M2 historical text not
    rewritten)
  - `docs/handoffs/HANDOFF_TEMPLATE.md`
- **Not modified:** `collector.py` (`c4002fa0…c69c` before and after) and `collect_groundwater.py`.
  - `audit.py`, `evidence.py`, `pagination.py` and `recovery.py` changed during this window. That was
    the M2 Revision 7 session, not this one.
- **Removed:** two orphaned temporary test folders `logs/m2test_*` that this session's corrupt-checkpoint
  test left before the handle fix. Both held only fixture text; their contents were checked first.

### 12.C Verification (logs `logs/m3_integration/final_run_20261203/`, 11:57–12:01 IST, all `-B`)
| Command | Exit | Result |
|---|---|---|
| level1 tests `-W default` | 0 | 527 run, OK, 0 warnings |
| tools tests `-W default` | 0 | 72 run, OK |
| `verify_m0` | 0 | PASS |
| `verify_m1 --full` | 0 | PASS |
| `collect_groundwater.py verify --profile sample` | 0 | PASS, 30 attempts, 0 warnings |
| `check_collector_patch.py` | 0 | 5/5, collector file unchanged |
| `m3_collect.py status` | 0 | `live_execution: BLOCKED`, 5 blockers |
| `m3_collect.py discover --phase A --authorization-id M3-A-0001 --max-requests 5` (production) | 3 | REFUSED, 5 reasons, 0 requests, nothing written |

- **Data:** 156/156 `data/` files match `data_hashes_before.txt`. The sample checkpoint
  `groundwater_m2_sample.sqlite` is `ed1730a8…5ae7`, unchanged. `config/m3_authorizations.json` does
  not exist.

### 12.D Open items and dependencies
1. M2 Revision 7 must be verified by a separate session, and M2 COMPLETED by the user.
2. The M2 owner applies `M3_collector_integration_patch.md` with its tests. Re-check the anchors
   against the Revision 7 code first.
3. A separate session reviews this integration (`M3_integration_verification_checklist.md`).
4. Only then: a reviewed `M2_GATE_INTEGRATION = True`, M3 IN PROGRESS by the user, and activation of
   `M3-A-0001` (`M3_phase_A_execution_procedure.md`).
5. Data phases C and D (observations) are not wired.
6. Registry coverage is still partial: no nationwide claim.

**Verdict: M3 PARTIALLY IMPLEMENTED — M2 DEPENDENCIES BLOCKING.** Everything M3 owns is implemented,
tested and ready for separate Claude Code verification. The collector part of IR-1..IR-3 waits on M2.
Nothing is self-approved.

## 13. Full pipeline implementation (2026-12-03, about 13:00 – 15:30 IST)

- **Authorization:** the user's brief "M3 complete nationwide groundwater collection implementation".
  It allows offline implementation and testing. It forbids India-WRIS contact, authorization
  activation, enabling live execution, changes to M2 evidence contracts, sample mutation and M4/M5
  work.
- **Workflow:** Claude Code implements and a separate Claude Code session verifies later (ADR-0013).
  Implementation completion is recorded; it is **not** an approval.
- **Status unchanged:** M2 REVIEW PENDING, M3 NOT STARTED. `config/project.json` and
  `config/m3_authorizations.json` (absent) were not touched. `M2_GATE_INTEGRATION = False`.
- **Concurrency:** no other session wrote to the repository during this work. Before the first edit,
  no file had changed in the last hour, and no `logs/m2test_*` leftovers remained.
- **Design record:** ADR-0014.

### 13.A Files
| Change | Path |
|---|---|
| Modified (integration) | `level1_groundwater/src/collector.py`: `is_m3_profile`, `m3_decision_problems`, decision-bound `_client`, IR-2 refusal in `cmd_discover`, IR-3 date policy in `cmd_plan`, scope-bound and run-tagged `cmd_collect`, `Context.m3_decision` / `project_status` |
| Modified | `level1_groundwater/src/m3_gate.py`: `scope_hash`, `GateDecision.scope_id` / `authorized_window_ids`, new block text (flag still False) |
| Modified | `level1_groundwater/m3_collect.py` 0.2.0: 14 new commands (data phases, audits, recovery, revisit planning); execution class on every output |
| Created | `level1_groundwater/src/m3_data.py`: scopes, probes, registration, availability, run reports, measured sizes, coverage audit, dataset metadata |
| Created | `level1_groundwater/src/m3_recovery.py`: diagnostic bundle, hash-chained decision log, recollection scope |
| Created | `level1_groundwater/tests/test_x_m3_full_pipeline.py`: group X, 23 tests |
| Modified tests | `test_g_workspace.py` (the one assertion that encoded the unbounded `collection` run now asserts its refusal); `test_w_m3_integration.py` (status test: IR-1 is now applied) |
| Docs | ADR-0014 (new); `M3_collector_integration_patch.md` (status APPLIED; the checker is historical); `M3_phase_A_execution_procedure.md` (§1, §5a); `level1_groundwater/README.md` (groups W and X, profile row); `MILESTONES.md` (M3 section only) |
| Logs | `logs/m3_full_impl/`: `exit_codes.txt`, the five command logs, data hashes before and after |

Not modified:
- `evidence.py`, `pagination.py`, `recovery.py`, `audit.py`, `api_client.py`, `checkpoint.py`;
- the parser and schema;
- `collect_groundwater.py`, `tools/`, `config/`;
- the sample data, the legacy projects and the Recycle Bin.

### 13.B Pipeline (all commands: `.\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py ...`)
| Phase | Commands | Gate |
|---|---|---|
| A states and districts / B agencies | `discover --phase A\|B` (existing) | phase A/B record, task-ID scope |
| C availability probes | `scope --phase C`, `draft-data --phase C`, `plan --authorization-id`, `collect --phase C`, `availability` | phase C record, `scope_id` + `manifest` spec with `probe_months` |
| D collection | `draft-data --phase D`, `plan`, `collect --phase D` (resume = the same command; `--requeue-failed`, `--revalidate`) | phase D record, REGISTRY or WINDOW_LIST scope |
| Audit and export | `verify`, `export`, `coverage [--read-archive]`, `data-report` | offline |
| Revisit / recovery | `revisit-plan`, `recovery-diagnose`, `recovery-decide`, `recovery-verify`, `recovery-scope`, then `plan`/`collect --round RNN` | new phase D record per round checkpoint |

### 13.C Verification (`logs/m3_full_impl/`, 2026-12-03 15:00–15:08 IST, sequential, `-B`)
| Command | Exit | Result |
|---|---|---|
| level1 tests | 0 | 549 run, OK (before the layer test was added; see the final run in 13.E) |
| tools tests | 0 | 72 run, OK |
| `verify_m0` | 0 | PASS |
| `verify_m1 --full` | 0 | PASS |
| sample `verify` | 0 | PASS, 0 issues |

- **Mutation checks.** Each mutation was applied temporarily to `collector.py`, which was restored
  and its hash re-checked:
  - restoring the `_client` bypass;
  - removing the scope-subset check;
  - removing the scope-hash check;
  - removing the IR-2 refusal;
  - relaxing the cumulative budget.

  All five are killed by group X.
- **Production.** Every command refuses with 0 requests: `status` (4 blockers), `collect` (exit 3),
  and `collect_groundwater.py start|discover --profile collection --authorize-m3` (exit 2).
- **Data.** All 156 `data/` files are byte-identical, and the sample SHA is `ed1730a8…75ae7`.

### 13.D Open items
1. A separate Claude Code session verifies M2 Revision 7 and this M3 implementation (ADR-0011,
   ADR-0012, ADR-0014; groups U, V, W, X).
2. The user sets M2 COMPLETED, then M3 IN PROGRESS. A reviewed change sets `M2_GATE_INTEGRATION`.
   The user activates `M3-A-0001` (cap 37, unchanged).
3. Phases B, C and D each need their own authorization, sized from the previous phase's ledger. The
   data-phase cap is required on `draft-data` and is never derived.
4. Not measured:
   - nationwide throughput and storage;
   - the cost of the evidence checks at scale.

   Phase C must measure them.
5. Not implemented:
   - an automatic merge of revisit or recovery rounds into the certified export (only
     `m3_revisit.compare` exists);
   - per-scope requeue (M2's requeue is checkpoint-wide).

### 13.E Final run (`logs/m3_full_impl/final/`, 15:11–15:15 IST, after all edits)
level1 550 OK (exit 0) · tools 72 OK (0) · `verify_m0` PASS (0) · `verify_m1 --full` PASS (0) ·
sample `verify` PASS (0) · `m3_collect.py status` exit 0, `live_execution: BLOCKED`. `data/` is
identical (156 files). The sample SHA is unchanged. No `logs/m2test_*` folder remains. No
authorization register exists.

**Verdict: M3 FULL IMPLEMENTATION READY — LIVE COLLECTION STILL DISABLED.** Nothing is self-approved;
M3 stays NOT STARTED.

## 14. Correction: legacy `sample` profile authorization bypass (2026-12-03, 15:40 – 16:30 IST)

- **Scope:** only the bypass reported as H1 in
  `docs/milestone_reports/M3_prelive_safety_check_20261203T152035.md`. Historical findings above are
  unchanged.
- **Design:** ADR-0015.
- **Evidence:** `logs/m2m3_authfix_20261203T154155/`. Probe scripts there are saved as `*-input.log`
  (M0 rule).
- **Not done:**
  - no live request;
  - no authorization or register created;
  - `M2_GATE_INTEGRATION` still False;
  - no status change, so M2 stays REVIEW PENDING and M3 stays NOT STARTED;
  - no data or checkpoint written.

### 14.A Root cause and reproduction
**Root cause:**
- The M3 gate covered only M3 profiles (`collection` or `requires_m3_authorization`).
- For every other profile, `collector._client` built the live `urllib_transport` with only the
  profile's `request_budget` as a limit, and that value comes from an editable config.
  `config.validate` accepts any finite sample budget and any unused checkpoint.
- So `collect_groundwater.py … --config <edited>` could send requests without any M3 authorization.

**Reproduction** (`repro-input.log`; isolated workspace, fake network layer, sockets forbidden;
the real sample checkpoint was not used):

| Route | Before (`repro_BEFORE.log`) | After (`repro_AFTER.log`) |
|---|---|---|
| 2: the CLI's own urllib transport, `sample` budget 1000, new checkpoint, no authorization | exit 0, **3 network-layer transmissions** | exit 2 (REFUSED) `LEGACY_ACQUISITION_DISABLED`, **0**, checkpoint not created |
| 1: an injected in-process fake (`main(transport=fake)`, the Python test seam; no CLI option selects it) | 3 fake calls | 3 fake calls (by design: not HTTP; the M2 offline suite depends on it) |

### 14.B Code changes
| File | Change |
|---|---|
| `level1_groundwater/src/m3_gate.py` | `SOURCE_HOSTS`, `ENDPOINT_PATHS` (pinned), `NO_LIVE_AUTHORIZATION`, `transmission_problems(decision, host, path)` (lines 85–126) |
| `level1_groundwater/src/transport.py` | `TransmissionNotAuthorized(HostNotAllowed)`; `reaches_network(handler)`; `urllib_transport(..., authorization=None)` checks `transmission_problems` and the `max_sendable` send count before `opener.open` |
| `level1_groundwater/src/collector.py` | `LEGACY_ACQUISITION_DISABLED`, `legacy_acquisition_refusal(ctx)`; called before `_open` in `cmd_discover` (when the run would send) and `cmd_collect` (not dry-run), and in `_client`. `_client` builds the live transport only in the M3 branch, after `m3_decision_problems`, with `authorization=d`; the legacy branch uses only an injected transport |
| `level1_groundwater/m3_collect.py` | `live_transport_factory(cfg, decision)`; both call sites pass the allowed decision |
| `level1_groundwater/tests/m3_support.py` | helpers `live_send_decision`, `integration_enabled` (added) |
| `level1_groundwater/tests/test_i_failures.py` | `TransportClassificationTests.send` helper supplies a test decision and patches the flag for that call; **assertions unchanged** |
| `level1_groundwater/tests/test_w_m3_integration.py` | one source-text literal now names `live_transport_factory(cfg, decision)`; the ordering check is unchanged |
| `level1_groundwater/tests/test_y_transmission_boundary.py` | **new**, group Y, 21 tests (A–L below) |
| `docs/decisions/ADR-0015-common-transmission-boundary.md` | new |

**Not changed:**
- `config/*`;
- `CODE_VERSION`. It is left at its value so archived provenance eras do not move. The reviewer may
  decide whether this deserves a bump.

### 14.C Behaviour
- **Offline commands** need no authorization and are unchanged: `status`, `verify`, `audit`,
  `plan`, `--dry-run`.
- **Live commands:**
  - `collect_groundwater.py sample|start|resume|discover` on an M2 profile is refused before the
    checkpoint is opened.
  - The same on `--profile collection` is refused (IR-1/IR-2, unchanged).
  - Only `m3_collect.py discover|collect` can send. The transport re-checks its decision before
    every send.
- **Sample command:** `collect_groundwater.py verify --profile sample` is unchanged. Running
  `collect_groundwater.py sample` with the production config is now refused without touching the
  checkpoint. Before, a no-op run wrote a run row.
- **Accounting is unchanged:**
  - The SQLite ledger is the only budget: reserve before sending, retries charged, UNCERTAIN after
    a crash.
  - The transport's send count is an invariant at the same `max_sendable`, not a second budget.
  - A refused unauthorized send inside an M3 run is recorded as HOST_NOT_ALLOWED and stays charged.

### 14.D Tests A–L
Group Y: `focused_tests.log` and `y_run2.log`.

| Test | Result |
|---|---|
| A: edited sample config, no authorization | REFUSED, 0 network sends, checkpoint not created |
| B: the original sample through `verify` and `status` (production config, own transport) | exit 0, 0 sends, SHA unchanged; `start --dry-run` on a copy reports 30 used |
| C/E: 16 routes (`sample`, `start`, `resume`, including `--requeue-failed`, `--revalidate`, `--clear-retry-block`, `--window-ids`, `--authorize-m3`; and `discover`, including `--states`, `--include-openapi`) × budgets 30 and 1000, on a byte copy of the sample | all REFUSED, 0 sends, copy hash unchanged; plus an explicit `--profile sample` on a fresh checkpoint |
| D: `--profile collection --authorize-m3`, M3 IN PROGRESS | 4 routes REFUSED, 0 sends |
| F: substituted config (sample marked M3, other data endpoint, other master paths, other host, other dates, other log dir) | REFUSED or config error, 0 sends |
| G: the transport with `max_sendable` 3, asked 6 times | 3 sent, 3 refused; through `m3_collect`, a cap-4 storm of 503s stops at 4 transmissions = 4 charged, then "budget insufficient" |
| H: retries | charged attempts = network transmissions after every invocation |
| I: phase, endpoint, host, scope, run tag, budget, forged object, no flag, real or inherited `HTTPSHandler` | all refused before `opener.open`; a phase A authorization used for `collect` is REFUSED with 0 sends |
| J: static checks | only `transport.py` imports a network library; `urllib_transport(` is called only in `collector.py` and `m3_collect.py`, both with `authorization=`; the check precedes `opener.open`; `WrisClient` is built only in `collector.py` and `m3_discovery.py`; the flag is False and no register exists |
| K: evidence regressions | groups N, P, R, U, V, X pass. The pre-live 22-case probe passes again (`prelive_probe_rerun.log`) |
| L: Phase A and D through the **real** `live_transport_factory` / urllib transport (network layer faked) | within per-run limits; interruption charged and no repeats; report `requests` = (2 before, 1 this run, 3 total) = ledger; phase D sends only data endpoints, transmissions = tagged attempts, exit 0 |

**Mutation check** (runtime patches only; `mutation_summary.txt`, `mutation_route2_summary.txt`):

| Mutation | Effect on group Y | Route 2 network sends |
|---|---|---|
| Collector refusal disabled | 44 subtests fail (exit code or text, checkpoint written) | **0**: the transport boundary alone holds |
| Transport check disabled | 17 fail | **0**: the collector refusal alone holds |
| Both disabled | 61 fail | **0**: the legacy branch never builds a live transport; restoring that would fail `test_j_every_live_transport_is_built_with_an_authorization` |

### 14.E Full regression (sequential, once, `-W default`)
| Command | Exit | Result | Warnings |
|---|---|---|---|
| focused groups (Y I G O W X S T J K L M N P R U V) | 0 | 422 OK | 0 |
| `unittest discover -s level1_groundwater/tests -t . -v` | 0 | **571 OK** (550 + 21 in group Y) | 0 |
| `unittest discover -s tools/tests -t . -v` | 0 | 72 OK | 0 |
| `tools/verify_m0.py` | 0 | PASS | — |
| `tools/verify_m1.py --full` | 0 | PASS | — |
| `collect_groundwater.py verify --profile sample` | 0 | no issues or warnings; 30/30 | — |

### 14.F Protected data
- **The `data/` tree:** 156 files, identical before and after (`data_hashes_before.txt` /
  `data_hashes_after.txt`).
- **Sample SHA:** `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7` before and
  after.
- **Sample contents** (read through an immutable connection, `sample_counts.txt`):
  - 30 attempts (30 body and 30 meta references);
  - 30 bodies and 30 sidecars in `data/raw/groundwater/m2_sample`;
  - 20 VALID pages;
  - 5 VERIFIED_COMPLETE and 3 VERIFIED_EMPTY windows;
  - `integrity_check` ok.
- **Code and config:** only the 7 files above changed (`code_config_hashes_before.txt` /
  `code_config_hashes_after.txt`). No `logs/m2test_*` folder remains.

### 14.G Remaining blockers (unchanged by this correction)
1. A separate Claude Code session must review this correction, M2 Revision 7 and ADR-0014/0015.
2. The user must set M2 COMPLETED.
3. A reviewed change must set `M2_GATE_INTEGRATION = True`.
4. The user must set M3 IN PROGRESS.
5. The user must activate `M3-A-0001`.
6. A preflight approval reference is needed.

### 14.H Commands for the separate review session (all offline)
```powershell
.\.venv\Scripts\python.exe -B -m unittest level1_groundwater.tests.test_y_transmission_boundary -v
$env:PYTHONPATH="."; .\.venv\Scripts\python.exe -B logs\m2m3_authfix_20261203T154155\repro-input.log
.\.venv\Scripts\python.exe -B logs\m2m3_authfix_20261203T154155\mutation-input.log M3 logs\m2m3_authfix_20261203T154155\review_mutation.log
.\.venv\Scripts\python.exe -B -m unittest discover -s level1_groundwater/tests -t . -v
.\.venv\Scripts\python.exe -B -m unittest discover -s tools/tests -t . -v
.\.venv\Scripts\python.exe -B tools\verify_m0.py
.\.venv\Scripts\python.exe -B tools\verify_m1.py --full
.\.venv\Scripts\python.exe -B level1_groundwater\collect_groundwater.py verify --profile sample
```
The reviewer should read in particular:
- `transport.urllib_transport` / `reaches_network`;
- `m3_gate.transmission_problems`;
- `collector.legacy_acquisition_refusal` and its three call sites;
- both `live_transport_factory` call sites.

**Verdict: AUTHORIZATION BYPASS FIXED — READY FOR SEPARATE CLAUDE CODE SAFETY REVIEW.**

## 15. Live execution: M3 Phase A, first invocation (2026-12-03, 16:53 – 17:20 IST)

- **Session:** the same Claude Code session that wrote the focused pre-live review
  (`docs/milestone_reports/M3_prelive_independent_review_20261203T105208.md`). It then made the
  enablement change at the user's explicit direction. **No separate session reviewed the enablement
  change (§15.B).**
- **User decisions (explicit, 2026-12-03):**
  1. M2 COMPLETED for operational use, with comprehensive final verification still PENDING (recorded
     in `MILESTONES.md`).
  2. Phase A authorized exactly: `M3-A-0001` rev2, cap 37 including retries, 20 per run, state and
     district lists only, stop after the first run.
  3. This session makes the gate change and runs the batch.
  4. `authorized_by` is "AquaViz project owner (user)".
  5. The disk-preflight approval reference is `PREFLIGHT-M3A-20261203-01`.
- **Evidence:** `logs/m3_phaseA_live_20261203T165318/`.

### 15.A Operational changes
| File | Change |
|---|---|
| `config/project.json`, `MILESTONES.md` | M2 COMPLETED (with the pending-verification deviation note); M3 IN PROGRESS; `current_milestone` M3. `collection_status` stays NOT STARTED, as verify_m0 requires (no observation collection has started) |
| `config/m3_authorizations.json` | New. One record: the rev2 draft with `status` ACTIVE, `authorized_by`, `authorized_date` 2026-12-03 and `record_sha256` `c9b0a81f…84a2` (from `record-hash`; `matches_recorded: true`) |
| `level1_groundwater/src/m3_gate.py` | `M2_GATE_INTEGRATION = True`, with its comment. No other code change |
| `docs/architecture/m3_planning/M3_phase_A_authorization_draft.SUPERSEDED.md` | New. Marks rev1 SUPERSEDED. The rev1 file itself is unchanged |
| `M3_phase_A_execution_procedure.md` | SUPERSEDED note in §2 |

### 15.B Test changes needed by the enablement (closed-gate assertions kept, never removed)
| Test | Change |
|---|---|
| `test_w` `VCase.setUp` | The flag is patched to the class's `integration` value in both cases, so closed-gate classes still test a closed gate |
| `test_s` GateTests, everything-valid test | The flag is patched to False explicitly; assertions unchanged |
| `test_y` `send_with(flag=False)` | The flag is patched to False explicitly |
| `test_w` tripwire; `test_w` draft test; `test_y` `test_j`; `test_s` real-register test | Each now accepts an open gate **only** in the recorded Phase A state: `assert_recorded_phase_a_authorization` checks flag True, M2 COMPLETED, M3 IN PROGRESS, exactly one ACTIVE record `M3-A-0001`, and that record identical to the rev2 draft except its activation fields |
| `tools/tests/test_m0_foundation.py` (4 cases) | Re-anchored from "M3 = the future milestone" to the current state: the future milestone is current+1 (M4); the M1-scenario fixture resets later milestones; the tamper case uses the M4 row; the M3-path allowance follows the real config |

**Offline results with the gate enabled:**
- level1: 571 OK, run under a socket guard with 0 real connection attempts.
- tools: 72 OK.
- `verify_m0` and `verify_m1 --full`: PASS.
- sample verify: PASS.
- The independent probes (`probe_AB`, `probe_DE`) were re-run against the enabled production flag:
  - every legacy and unauthorized route sent 0;
  - a faithful "old legacy client, refusal removed" smoke test sent 0;
  - the only failing probe used a hand-built in-process `GateDecision`, which is the review's
    documented N1 and is not reachable from any CLI.

### 15.C First live invocation
- **Command:** `m3_collect.py discover --phase A --authorization-id M3-A-0001 --max-requests 20 --bytes-per-response 65536 --sidecar-bytes 4096 --reserve-gib 5 --preflight-approval "PREFLIGHT-M3A-20261203-01"`
- **When:** 17:03:14–17:03:53 IST.
- **Result:** exit 4, PAUSE: INVOCATION_LIMIT_REACHED.
- **Requests:** 20 transmitted = 20 charged.
  - 1 × POST `/masterState/StateList`;
  - 19 × POST `/masterDistrict/getDistrictbyState` (state codes 01–15, 17–20);
  - all HTTP 200 / OK;
  - no retries, no Retry-After, 0 errors;
  - 0 data-endpoint requests, 0 windows, 0 pages.
- **Live state list:** identical to the rev2 baseline (32 codes, same names; drift none).
- **Districts:** 503 district IDs discovered for 19 states. 13 district lists are pending (codes 22–29,
  41, 42, 43, 45, 47).
- **Archive:** 20 bodies and 20 sidecars, all checksums match. Bodies average 2,466 B (max 5,893 B);
  sidecars average 1,534 B.
- **Checkpoint:** `integrity_check` ok.
- **Report:** `data/audit/m3/discovery/phase_A_M3-A-0001_run000001.{json,md}`.
- **Budget:** 17 of 37 remaining.
- **Unchanged:** the sample SHA (`ed1730a8…5ae7`) and all 156 pre-existing `data/` files.

### 15.D Open items
- A second Phase A invocation (`--max-requests` ≤ 17; 13 tasks remain) **needs the user's instruction**.
- Comprehensive M2 and M3 verification is pending.
- The enablement change (§15.B) has not been reviewed by a separate session.

## 16. Live execution: M3 Phase A, second invocation; Phase A complete (2026-12-03, 17:11 – 17:40 IST)
Authorization: the user approved "Go ahead, max 13" (exactly one invocation, `--max-requests 13`, then report
and stop before any Phase B request) and "Reuse PREFLIGHT-M3A-20261203-01" (ASSUMED sizes: 64 KiB per
response, 4 KiB per sidecar, 5 GiB reserve). Evidence: `logs/m3_phaseA_run2_20261203T171104/`.

### 16.A Invocation
- Command: `m3_collect.py discover --phase A --authorization-id M3-A-0001 --max-requests 13 --bytes-per-response 65536 --sidecar-bytes 4096 --reserve-gib 5 --preflight-approval "PREFLIGHT-M3A-20261203-01"`.
- 17:12:26 – 17:12:51 IST. Exit 0, `DONE` / `PHASE_COMPLETE`. Run 2, status COMPLETED.
- 13 sent = 13 charged. All 13 were `/masterDistrict/getDistrictbyState`, HTTP 200 `OK`, with 0 retries, 0 errors and
  0 data requests.
- State codes: 22–29, 41, 42, 43, 45, 47. These added 275 district IDs, with bodies of 171–7,088 B.
- **Budget for `M3-A-0001`:** 33 of 37 used, 4 remaining. Its scope has no task left, so nothing more
  can be sent under it.
- Report: `data/audit/m3/discovery/phase_A_M3-A-0001_run000002.{json,md}`.

### 16.B Phase A result: PHASE A COMPLETE — SOURCE GEOGRAPHIC DISCOVERY VERIFIED
- **Tasks:** 33 of 33 VERIFIED (1 state list, 32 district lists). No task needs review, and none is
  out of scope.
- **State list:** the 32 codes of the rev2 baseline. Mizoram, Sikkim, Ladakh and Lakshadweep are **not
  listed by the source**. This is source coverage, not a collection gap. Their coverage stays UNKNOWN/NOT
  LISTED, and nothing was invented for them.
- **District IDs:** 778, all distinct, and every listed state has at least one.
  - `VERIFIED_MASTER_API`: 776.
  - `VERIFIED_MASTER_API_NAME_HAS_WHITESPACE`: 2 (Punjab `686` "Sahibzada Ajit Singh Nagar ", `688`
    "Tarn Taran "). Both are kept verbatim.
- **Shared names** (all IDs are kept separate; nothing was merged):
  - exact source name, nationwide: 31 groups, 62 IDs;
  - exact name within a state: 26 groups, 52 IDs;
  - case- and space-insensitive, nationwide: 140 groups, 284 IDs.
  - The run 1 figure of "102 groups, 204 IDs" was case-insensitive within a state over 19 states only.
    It is a different measure, not an error in the data.
  - The source uses two ID families for the same name: a short ID such as Bidar `169` and a long one such
    as Bidar `129105`. Phase B requests an agency list for each ID.
- **Unexpected counts:** some per-state counts are lower than the current administrative counts, for example
  Uttarakhand 5, Arunachal Pradesh 4 and Tripura 5. These are recorded as what the source lists. They are
  not corrected or padded.
- **Failed requests:** 0. **Retries:** 0 across both runs.
- **Archive:** 33 bodies + 33 sidecars, and all 66 checksums match.
- **Checkpoint:** `integrity_check` ok. SHA `59ae2ad6…fd38c` (before the run `d976ad07…f01e`).
- **Unchanged:** the sample checkpoint SHA `ed1730a8…5ae7`. Every pre-existing `data/` file is unchanged;
  the only additions are 26 archive files and 2 report files.

### 16.C Post-run checks
- `verify_m0` 0, `verify_m1 --full` 0, `collect_groundwater.py verify --profile sample` 0 (PASS),
  `m3_collect.py status` 0.
- `tools/tests`: 72 OK.
- **`level1_groundwater/tests`: the first run gave 1 failure + 6 module-teardown errors.** All seven had
  one cause. `DataTreeGuard.check` and one assertion in `test_q` required that `data/audit/m3` does not
  exist. The authorized run-1 phase report legitimately created it, and the level1 suite had not been
  re-run after run 1.
  - The snapshot diff showed no test write. `data/` hashes are identical before and after the tests.
- **Test change**, a test anchor only, with no code change:
  - `tests/m3_support.py` and `test_q_m3_planning.py:477` now check the original regression target
    `data/audit/m3/plan`.
  - The full snapshot diff of `data/` is kept, so any test write anywhere under `data/` still fails.
  - Re-run: 571 OK. `data/` is unchanged again.

### 16.D Phase B preparation (DRAFT only; nothing activated, nothing sent)
- Draft: `docs/architecture/m3_planning/M3_phase_B_authorization_draft.json`.
- Record `M3-B-0001`: phase B, status DRAFT, endpoint `master_agencies` only
  (`POST /masterAgency/AgencyListInAnyCase`), checkpoint `data/checkpoints/groundwater.sqlite`.
  - Scope: 778 task IDs, one per district ID. These are `scope_task_ids("B", all 778 IDs)`, which equals
    the live Phase B queue.
  - Draft hash `d79e62c8…0982`.
- **Cap 1028** from `m3_planning.discovery_budget`: 778 agency lists + 156 empty-list confirmations
  (20%) + 94 retries (10%).
  - Retries, confirmations and uncertain attempts are all charged to this cap.
  - A no-data agency list is confirmed only by a later invocation (`empty_confirm_attempts` = 2).
- **Per-run limit:** 200 proposed.
- **Dry gate evaluation** (`phaseB_gate_dryeval.json.log`). The draft was activated in memory only; there
  was no register write and no transport.
  - 200: allowed, ceiling 1065.
  - 201 and 1029: refused.
  - Phase B under `M3-A-0001`: refused.
  - The real register today: refused.
- **`M3-A-0001` should stay ACTIVE.** The gate ceiling is the sum of ACTIVE caps, and the ledger total
  includes the 33 Phase A attempts. Closing it would remove 33 requests from Phase B's effective room.
- **On activation:** the helper `assert_recorded_phase_a_authorization` (it expects exactly one ACTIVE record) must
  be extended to the recorded A+B register. This is the same deliberate-tripwire pattern as §15.B.

### 16.E Open items
- Phase B activation and its preflight reference **need the user's explicit approval**.
- Comprehensive M2/M3 verification is pending.
- The §15.B enablement change and the §16.C test anchor have not been reviewed by a separate session.

## 17. Live execution: M3 Phase B, first invocation (2026-12-03, 17:28 – 17:35 IST)
Authorization: the user approved activating `M3-B-0001` ("Approve, 200/run, run 1"; authorizer "AquaViz project
owner (user)"; preflight reference `PREFLIGHT-M3B-20261203-01`). Evidence: `logs/m3_phaseB_live_20261203/`.

### 17.A Activation
- The DRAFT (§16.D) was appended to `config/m3_authorizations.json` as ACTIVE. Only the activation fields were
  changed, and the record was re-hashed to `b26346bd…c5cd`.
- Register SHA: `register_sha_before.txt` / `register_sha_after.txt`.
- The test helper `assert_recorded_phase_a_authorization` (test_w) now expects exactly the ACTIVE pair
  M3-A-0001 + M3-B-0001, each equal to its draft except the activation fields. The test_s real-register count is now 2.
- Level1 tests: 571 OK. Tools tests: 72 OK.

### 17.B Invocation (run 3)
- Exit observed at 17:35:24. The shell wrapper was detached from the session, so its output file is empty.
  The outcome was taken from the phase report, the ledger and the process state.
- One collector process only (venv launcher plus interpreter). No duplicate was started.
- 200 sent = 200 charged. All were `/masterAgency/AgencyListInAnyCase` with HTTP 200 `OK`, and every one was a
  different district. Retries 0, errors 0, empty lists 0. Each list held 1–3 agencies.
- 329 agency rows over 200 district IDs, with 10 distinct agency IDs: CGWB 113 (199 districts), Bihar GW 180,
  Gujarat SW GW 46, Haryana GW 131, Irrigation & Water Resources Department Haryana 165, Andhra Pradesh GW 185,
  Karnataka GW 187, Himachal Pradesh 120, Assam 128, Goa 123.
- Report: `data/audit/m3/discovery/phase_B_M3-B-0001_run000003.{json,md}`. Outcome PAUSE /
  `INVOCATION_LIMIT_REACHED`, archive CONSISTENT (233 tasks).
- **Checks:**
  - checkpoint `integrity_check` ok, SHA `bd15484d…6f18`;
  - all 466 archive files match their checksums;
  - sample SHA unchanged;
  - no pre-existing `data/` file changed.
- **Measured sizes:** body average 310 B (max 550 B), sidecar average 1,580 B.
- **Budget:** M3-B-0001 has used 200 and has 828 remaining. 578 agency tasks are pending, and none needs
  review.

### 17.C Budget-coupling finding (offline, read-only)
- **Gate checks:** per authorization, `used_by_tag + max ≤ cap`; per checkpoint, `ledger_total + max ≤ Σ ACTIVE caps`.
- **Runtime:** `WrisClient` sends at most `min(ceiling − ledger_total, max_sendable − sent)`.
- **Coupling:** the ledger total counts the attempts of every authorization, CLOSED ones included. Closing M3-A-0001
  would therefore reduce Phase B's headroom by 33.
- **Assessment:** this coupling can only reduce what may be sent. No authorization can exceed its own cap through
  it, so it is **not a safety blocker**.
- No register edit was made. M3-A-0001 stays ACTIVE, and its scope has nothing left to send.
- **Possible later refinement:** exclude CLOSED authorizations' attempts from the ceiling comparison, or count
  their used amounts in it. Needs review first.

## 18. Live execution: M3 Phase B, second invocation (2026-12-03, 17:37 – 17:43 IST)
- **Approval and run:** the user approved "Approve 1 batch of 200". Run 4, exit 4 (PAUSE /
  `INVOCATION_LIMIT_REACHED`). Evidence: `logs/m3_phaseB_live_20261203/` (`live_B_run2_*`, `postrun2_reconcile.txt`).
- **Requests:** 200 sent = 200 charged, all `master_agencies` with HTTP 200 `OK`. Retries 0, errors 0, empty
  lists 0. There are 400 agency attempts with 400 distinct payloads, so no task was repeated.
- **Agencies so far:** 691 rows over 400 district IDs, with 19 distinct agency IDs. CGWB (113) is listed for
  389 of 400 districts.
- **Checks:**
  - all 866 archive files match their checksums;
  - report `phase_B_M3-B-0001_run000004` is CONSISTENT (433 tasks);
  - `integrity_check` ok, SHA `ccffffb8…f611`;
  - sample SHA unchanged;
  - no pre-existing `data/` file changed.
- **Budget:** M3-B-0001 has used 400 and has 628 remaining. 378 agency tasks are pending, in states 18 (2), 19–29,
  41, 42, 43, 45 and 47. None needs review.

## 19. Live execution: M3 Phase B, third invocation (2026-12-03, 17:44 – 17:51 IST)
- **Approval and run:** the user approved "Approve 1 batch of 200". Run 5, exit 4 (PAUSE / `INVOCATION_LIMIT_REACHED`).
  No other collector was running at launch. Evidence: `live_B_run3_*`, `postrun3_reconcile.txt`.
- **Requests:** 200 sent = 200 charged, all HTTP 200 `OK`. Retries 0, errors 0, empty lists 0. There are 600 agency
  attempts with 600 distinct payloads.
- **Agencies so far:** 1,032 rows over 600 district IDs, with 25 distinct agency IDs.
- **Checks:**
  - all 1,266 archive files match their checksums;
  - report `run000005` is CONSISTENT (633 tasks);
  - `integrity_check` ok, SHA `a47d07a7…aec3`;
  - sample SHA unchanged;
  - no pre-existing `data/` file changed.
- **Budget:** M3-B-0001 has used 600 and has 428 remaining. 178 agency tasks are pending (states 24 (25), 25–29, 41,
  42, 43, 45, 47). None needs review.

## 20. Phase B complete; Phase C prepared (2026-12-03, 17:52 – 18:05 IST)
### 20.A Final Phase B invocation (run 6)
- Approval: the user approved "Approve final batch". Exit 0, `DONE` / `PHASE_COMPLETE`.
- Requests: 178 sent = 178 charged, all HTTP 200.
- Evidence: `logs/m3_phaseB_live_20261203/` (`live_B_run4_*`, `phaseB_final_reconcile.txt`).

### 20.B Phase B result: PHASE B COMPLETE — AGENCY DISCOVERY VERIFIED
- **Requests:** M3-B-0001 used 778 of 1028, with 250 unused (no empty lists, no retries).
  - The checkpoint ledger holds 811 attempts over 6 runs, all HTTP 200 `OK`.
  - Retries 0, errors 0. Empty-list confirmations needed: 0. Confirmed-empty lists: 0.
- **Coverage:** 778 of 778 district IDs processed, one distinct payload each. No district is without an agency.
- **Agencies:** 1,331 agency rows (`VERIFIED_MASTER_API`), with 32 distinct agency IDs and no padded agency names.
  - CGWB is listed for 764 of 778 district IDs.
  - Every state has CGWB, and most have one or two state agencies as well.
- **Request combinations:** 1,305 distinct (state, district name, agency) combinations, and 63 (state, agency) pairs.
  - The manifest uses 1,303 of them.
  - 2 are excluded as UNRESOLVED: the Punjab names with a trailing space. They cannot be requested exactly,
    and nothing was trimmed.
- **Checks:**
  - all 1,622 archive files match their checksums;
  - report `phase_B_M3-B-0001_run000006` is CONSISTENT (811 tasks), with claim `NO_NATIONWIDE_CLAIM`;
  - `integrity_check` ok, SHA `f364932c…41eb9`;
  - sample SHA unchanged;
  - no pre-existing `data/` file changed;
  - `verify_m0` 0, `verify_m1` 0.
- **Measured sizes:** agency-list bodies average 319 B (max 550 B), sidecars about 1.6 KB.
- **Still not covered:** Mizoram, Sikkim, Ladakh and Lakshadweep (not listed by the source).

### 20.C Phase C and D sizing (offline `scope`, `dates`; evidence `logs/m3_phaseC_prep_20261203/`)
- **Date policy:** bulk 2020-01-01 to 2026-11-30, the last complete month in IST. December 2026 is left to revisit
  rounds.
- **Phase D manifest:** 1,303 combinations × 83 months = 108,149 windows.
  - Minimum 108,149 requests, about 60 h at 0.5 requests/s.
  - About 554,264 requests (308 h) if the data looks like the M2 sample.
- **Phase C default** (January of every year plus the last month): 10,424 windows. Minimum 10,424 requests, about
  53,423 if the data looks like the sample.
- **Narrow probes:** one month across all combinations (Nov 2026, or Jan 2020) is 1,303 windows.
  - Minimum 1,303 requests, about 6,678 (3.7 h) if the data looks like the sample; ceiling 26,060.
  - These windows are an exact subset of the Phase D window IDs, so the evidence is reused and never
    requested twice.
- **Housekeeping:** `.json` scope outputs under `logs/` were renamed to `.json.log`, as `verify_m0` requires. The
  145 MB Phase D listing was moved to the session scratchpad; its SHA is recorded, and it can be regenerated with
  `scope --phase D --out`.

### 20.D Phase C DRAFT (nothing activated, nothing sent)
- Draft: `docs/architecture/m3_planning/M3_phase_C_authorization_draft.json`.
- Record `M3-C-0001`: phase C, endpoint `data`, last-complete-month probe (2026-11-01 to 2026-11-30) over all
  1,303 combinations.
  - `scope_id` `767d39fb…2286`.
  - Cap 7,400: the sample-like 6,678 plus about 10% for retries.
  - Per-run limit 1,000.
  - Draft hash `012b5dfa…61db`.
- **Before the first `collect`:** `plan` must register the scope's windows in the checkpoint (an offline local write).
- **On activation:** the recorded-register test helper must be extended to A+B+C. This is the same tripwire pattern
  as §15.B and §17.A.
- **Data-response sizes are unmeasured.** The `collect` default is an ASSUMED 1 MiB per response, which needs a
  preflight approval reference. 7,400 × 1 MiB is about 7.2 GiB, against about 118 GiB free.

## 21. Phase C: activation and first live batch (2026-12-03, 18:00 – 18:15 IST)
### 21.A Preparation and activation
- **State checks:** all passed. M2 COMPLETED with verification pending, M3 IN PROGRESS, flag True, no collector
  running, 0 data attempts and 0 windows before, C still DRAFT, sample SHA unchanged, 118 GiB free.
- **Manifest reconciliation** (`logs/m3_phaseC_prep_20261203/manifest_reconciliation.txt`):
  - 1,331 rows = 1,331 distinct (district_id, agency_id) pairs.
  - These give 1,305 (state, district name, agency) combinations. The data API is keyed by district name, so
    26 same-state, same-name ID pairs share one request; both IDs are kept in `source_district_ids`.
  - 1,303 can be requested. The 2 Punjab padded names are excluded as `UNRESOLVED_SPELLING` with full identity.
  - Case-variant groups are kept as separate requests. Agency name and ID match one-to-one.
- **`plan --start 2026-11-01`:** OFFLINE_LOCAL_WRITE, run 7. It registered 1,303 PENDING windows (2026-11-01 to
  2026-12-01, end excluded), with `scope_id` `767d39fb…2286`, equal to the draft. 0 requests sent.
- **Activation:** the user approved "Approve exactly this", with preflight reference `PREFLIGHT-M3C-20261203-01`
  (ASSUMED 1 MiB per response, 4 KiB sidecars, 5 GiB reserve).
  - M3-C-0001 is ACTIVE: cap 7,400, per run 1,000, hash `4a26f77e…fb10`. The A and B records are unchanged.
  - The test helper now covers A+B+C, and the test_s count is now 3. The focused modules w, s and y pass
    (102 OK). The full suite was not re-run.
- **Command note:** `collect` measures the default response size from the checkpoint, which so far holds only
  ~300 B agency lists. The approved 1 MiB was therefore passed explicitly (`--bytes-per-response 1048576`).

### 21.B First live batch (run 8, `--max-requests 100`)
- 18:05:41 – 18:09:16 IST. Exit 4 (PAUSE, run status `BUDGET_EXHAUSTED` = this invocation's limit).
- **Requests:** 100 sent = 100 charged, all `data` POSTs, all HTTP 200. Errors 0. HTTP retries 0.
  - The report's "retry_attempts 50" counts the second empty confirmations, not error retries.
- **Every response** was `{"statusCode":500,"message":"No data found for the given criteria.","data":[]}`
  (78 B), classified EMPTY.
- **Windows:** 50 windows each received 2 independent empty responses and are now VERIFIED_EMPTY. 1,253 are pending;
  0 failed; 0 need review.
- **Observations:** 0 retrieved, 0 verified. There are no stations, modes or units to report.
- **Windows covered:** Andaman & Nicobar CGWB (2), Andhra Pradesh CGWB (17), Andhra Pradesh GW (12),
  Arunachal Pradesh CGWB (4), Assam CGWB (14), Assam "Assam" (1).
- **Diagnosis:** the request shape is identical to the M2 sample's successful Coimbatore/CGWB 2024 requests (same
  endpoint, same parameters, same date format, size 1000). The empties are therefore genuine source answers
  for November 2026. They are not a request defect.
  - They do **not** show whether November 2026 is not yet published or these combinations have no current readings.
  - A November 2026 empty says nothing about 2020–2026 history.
- **Checks:**
  - `integrity_check` ok;
  - all 1,822 archive files match their checksums;
  - `m3_collect verify` PASS (911 attempts, 50 valid receipts, no issues);
  - the report is consistent with the ledger;
  - sample SHA unchanged;
  - no pre-existing `data/` file changed (+200 archive files, +2 report files);
  - `verify_m0` 0.
- **Throughput:** 213 s for 100 requests, about 2.1 s per request including pacing. Latency average 872 ms,
  maximum 6.7 s. No rate limiting.
- **Storage:** 78 B per body and about 1.6 KB per sidecar. The collection archive totals 5.5 MB and the
  checkpoint 2.2 MB.
- **Budget:** M3-C-0001 has used 100 and has 7,300 remaining.
- **Projection for the remaining 1,253 windows:** 2,506 requests if every remaining window is empty, at least
  1,253 if each holds one page of data.

## 22. Coimbatore availability diagnostic (2026-12-03, 18:10 – 18:25 IST)
Evidence: `logs/m3_diag_20261203/`.

### 22.A Positive control from archived M2 evidence (not re-requested)
- M2 sample window `89045e2d2d44159f8f193a6e`: Tamil Nadu / Coimbatore / CGWB, 2024-01-01 to 2024-01-31,
  page size 1000.
  - 7 pages, all HTTP 200 "Data fetched successfully". 6,696 records (6 × 1,000 + 696). No advertised total;
    the last page was short.
  - Collected 2026-12-02. Body SHA-256 values are listed in `positive_control_evidence.txt`. Sample SHA
    `ed1730a8…5ae7` (unchanged).
- The M3 manifest gives this window the same ID, so the request identity is unchanged.
- M3 registry: Coimbatore has one district ID, `133112` (state code 22), with agencies CGWB (113) and Tamil Nadu
  SW GW (47).
- None of the four diagnostic windows was in the M3 checkpoint. M2 evidence cannot be reused in the M3 ledger,
  so it serves as a local comparison only.

### 22.B Authorizations (documented deviation from a single `M3-C-DIAG-0001`)
- A REGISTRY scope is one contiguous range plus probe months, and it cannot narrow by agency. The four months
  therefore became two scopes, and both include Tamil Nadu SW GW.
  - `M3-C-DIAG-0001`: 2026-06-01 to 2026-10-31, probe months 6 and 9 plus the last window. 6 windows. Cap 28,
    per run 10. Hash `7388d51c…1454`.
  - `M3-C-DIAG-0002`: 2024-01 positive control. 2 windows. Cap 12, per run 10. Hash `1dd206d6…d42e`.
  - Combined cap: 40.
- The user approved "Approve; batch 1 = recent", with preflight reference `PREFLIGHT-M3C-DIAG-20261203-01`
  (ASSUMED 1 MiB).
- Windows were registered with `plan --authorization-id` (6 + 2; the scope IDs equal the drafts). The test helper
  now covers 5 ACTIVE records. Focused tests: 102 OK.
- M3-C-0001 (November) was not touched: 1,253 windows are still pending, and 7,300 requests remain.

### 22.C Live batch 1 (run 11, M3-C-DIAG-0001, `--max-requests 10`; 18:16:56 – 18:17:24 IST)
- Exit 0, DONE. 10 sent = 10 charged, all HTTP 200, errors 0. All 6 windows are complete.
- **Window results:**

  | Window | Agency | Month | Attempts | Status | Records | Stations | Modes | Observed span |
  |---|---|---|---|---|---|---|---|---|
  | 353f1736… | CGWB | 2026-06 | 1 | VERIFIED_COMPLETE | 68 | 5 | Telemetric 68 | 2026-06-01T00:00 – 2026-06-04T06:00 |
  | a69e01fe… | Tamil Nadu SW GW | 2026-06 | 1 | VERIFIED_COMPLETE | 221 | 25 | Telemetric 221 | 2026-06-01T00:00 – 2026-06-04T00:00 |
  | 68688ed1… | CGWB | 2026-09 | 2 | VERIFIED_EMPTY | 0 | – | – | – |
  | 7196238f… | CGWB | 2026-10 | 2 | VERIFIED_EMPTY | 0 | – | – | – |
  | 4d24a6d4… | Tamil Nadu SW GW | 2026-09 | 2 | VERIFIED_EMPTY | 0 | – | – | – |
  | 704028e1… | Tamil Nadu SW GW | 2026-10 | 2 | VERIFIED_EMPTY | 0 | – | – | – |

- **Records:** 289 verified, all telemetric. Manual 0, unclassified 0.
  - Unit `m` with datatype `GGZ` "GPRS-Water Level". Values are kept as received (CGWB −37.526 to −12.488;
    Tamil Nadu SW GW −93.413 to 1.0).
  - No null values, no records outside the window, all stations "Active". 30 stations in total.
- **Finding:** the source's data for Coimbatore ends on **2026-06-04**. This equals the end date of the legacy GW05
  asset found in M1 (4 districts, 2020-01-01 to 2026-06-04).
  - This explains the November 2026 empties.
  - It is evidence for Coimbatore and those 4 legacy districts only. It is not a national latest-data date.
- **API behaviour:** positive windows return `statusCode 200 "Data fetched successfully"` with a record list.
  Empty windows return `statusCode 500 "No data found for the given criteria."` (78 B), as in M2 and in Phase C
  batch 1. No contract change was observed.
- **Density:** June 2026 CGWB holds 68 records over 4 days. Jan 2024 CGWB had 6,696 records over the full month.
  The two are not comparable, because June has only 4 days of data.
- **Checks:**
  - `integrity_check` ok;
  - all 1,842 archive files match their checksums;
  - `m3_collect verify` PASS (56 valid receipts, no issues);
  - the ledger reconciles by tag (A 33, B 778, C 100, DIAG-0001 10);
  - sample SHA unchanged;
  - no pre-existing `data/` file changed (+20 archive files, +2 report files);
  - `verify_m0` 0.
- **Budgets:** DIAG-0001 has 18 left, but its scope is complete. DIAG-0002 has used 0 of 12 (the 2024 control has
  not run).

## 23. Phase C May 2026 probe: preparation only (2026-12-03, 18:30 – 18:45 IST; nothing sent, nothing activated)
Evidence: `logs/m3_may_prep_20261203/`.

- **Registry:** unchanged since §21.A (1,331 → 1,305 → 1,303, plus 2 UNRESOLVED padded Punjab spellings). Mizoram,
  Sikkim, Ladakh and Lakshadweep stay unresolved, because the source does not list them.
- **Reusable evidence:** none.
  - Neither the M3 checkpoint nor the M2 sample holds a window overlapping May 2026.
  - The legacy assets (GW01–GW15, mostly Tamil Nadu) are read-only and outside the M3 ledger. They are not
    reusable for requests.
  - All 1,303 May windows need new requests.
- **Full May scope** (`scope --phase C --start 2026-05-01 --end 2026-05-31 --probe-months 5`):
  - 1,303 windows, 1,303 distinct IDs, 1,303 combinations, 32 states, 32 agencies.
  - All windows are 2026-05-01 to 2026-06-01 (end excluded; API dates 05-01..05-31), page size 1000.
  - `scope_id` `d1e38a7a…f11b`, identical when rebuilt.
- **Window order:** `collect` processes runnable windows by state, district, agency and start date. The nationwide
  scope's first 100 attempts would therefore reach only the alphabetically first states.
- **Pilot (`--district-ids` narrowing, a supported REGISTRY filter):** one district per state in 8 states, 17 windows.
  - `scope_id` `582c2e56…04a1`, an exact subset of the full scope.
  - Rule: Tamil Nadu uses Coimbatore 133112 (the historical positive). Every other state uses the district with
    the most agencies, ties broken by the lowest source district ID.
  - Districts: Bihar ARARIA 110101, Delhi NORTH EAST 107101, Gujarat Kachchh 124101, Karnataka Davanagere 129114
    (3 agencies), Madhya Pradesh BALAGHAT 123101, Maharashtra Nandurbar 127101, Tamil Nadu Coimbatore 133112,
    Uttar Pradesh AGRA 109101.
  - 10 distinct agencies: CGWB and 9 state agencies.
  - This is an operational pilot only. It is not statistically representative of the country.
- **Drafts** (DRAFT only; register unchanged):
  - `M3-C-MAY-PILOT-0001`: pilot scope, cap 100, per run 100, hash `d34b0838…57b0`.
  - `M3-C-MAY-0001`: full scope, cap 7,400, per run 1,000, hash `cc5f9f99…4c29`.
  - Pilot windows verified under the pilot are skipped by M3-C-MAY-0001 (`runnable_windows` selects only PENDING,
    RETRY_PENDING and PARTIAL windows). Nothing is requested twice.
- **Request estimate:**
  - Full scope: minimum 1,303. About 6,678 if the data looks like the M2 sample (7 pages per month with data,
    37.5% empty). Ceiling without splits 26,060. The cap of 7,400 stops the run; it is never exceeded.
  - Evidence-based density: Coimbatore June 2026 (4 days) holds CGWB 68 and Tamil Nadu SW GW 221 records, which
    projects to about 1 and 3 pages for a full month. Jan 2024 CGWB took 7 pages.
  - Uncertainty: density outside Coimbatore is unknown.
- **Disk:**
  - Measured sizes: data pages about 530 B per record (M2: 357–514 KB per page of up to 1,000 records; June 2026:
    36 KB for 68 records, 118 KB for 221). Empty responses 78 B, sidecars about 1.6 KB.
  - ASSUMED for preflight: 1 MiB per response, so at most 7.2 GiB at the full cap. Free space 118 GiB.
  - Without an operator reference, preflight returns NEEDS_OPERATOR_APPROVAL.
- **Offline checks:**
  - Gate dry evaluation with both drafts activated in memory: pilot 100 allowed, 101 refused; May 1,000 allowed,
    1,001 refused; the real register refuses both; the sample checkpoint is refused.
  - Fake-transport test modules x and y: 44 OK.
  - Register and checkpoint SHA unchanged.
- **Phase D route** (existing commands):
  - `draft-data --phase D` per batch of states (`--states`), then `plan --authorization-id`, then `collect --phase D`
    in bounded runs.
  - D window IDs equal the C window IDs, so verified C windows are skipped.
  - `coverage` and `verify` find incomplete windows (PENDING, PARTIAL, FAILED, REVIEW_REQUIRED).
  - `export` writes verified observations with provenance.
  - A plain resume continues PENDING and PARTIAL windows only.
- **Status of other authorizations:** M3-C-0001 (November) is paused at 100 of 7,400. DIAG-0001 is complete (18
  unused). DIAG-0002 has used 0 of 12. None was modified.

## 24. May 2026 pilot: live run (2026-12-03, 18:20 – 18:45 IST)
Evidence: `logs/m3_may_pilot_20261203/`.

### 24.A Authorization and execution
- **Approval:** given in the user's message "EXECUTE APPROVED MAY 2026 GROUNDWATER PILOT": scope of 17 windows, cap 100,
  per run 100, preflight reference `PREFLIGHT-M3C-MAY-PILOT-20261203-01` (ASSUMED 1 MiB, 4 KiB, 5 GiB).
- **Activation:** `M3-C-MAY-PILOT-0001` is ACTIVE (hash `5d9e3985…`); the draft was checked field by field first.
  `M3-C-MAY-0001` stays DRAFT; no other record changed.
- **Tests:** the helper now covers 6 ACTIVE records, and the test_s count is now 6. Focused modules: 102 OK.
- **Plan:** run 12 registered 17 PENDING May windows; `scope_id` `582c2e56…04a1`. Preflight PROCEED.
- **Run 13:** 18:26:55 – 18:31:25 IST, exit 4 (PAUSE: the cap of 100 was spent). Remaining budget 0.

### 24.B Requests
- 100 sent = 100 charged, all HTTP 200: 94 data pages (`OK`) and 6 no-data envelopes (`EMPTY`). Errors 0.
- Data pages average 434 KB (max 524 KB). Request latency averages 2.4 s (max 24.8 s). 270 s in total.

### 24.C Windows (17 approved; the collector split one of them)
- **VERIFIED_EMPTY (3):**
  - Bihar ARARIA CGWB;
  - Bihar ARARIA Bihar GW;
  - Delhi NORTH EAST Delhi SW GW.
- **VERIFIED_COMPLETE (2 full months, plus 1 one-day piece):**
  - Delhi NORTH EAST CGWB: 39 records, 1 station, 2026-05-11T12:00 to 05-21T06:00.
  - Gujarat Kachchh CGWB: 2,060 records, 30 stations, 2026-05-01 to 05-31T18:00, 3 pages.
  - Gujarat Kachchh Gujarat SW GW, 2026-05-12 (one day): 1,369 records, 181 stations, 2 pages with no overlap.
- **Gujarat Kachchh Gujarat SW GW (the rest of the month):**
  - Split 20 times, from the month down to single days.
  - 18 one-day windows are REVIEW_REQUIRED (`PAGINATION_CROSS_PAGE_DUPLICATES`, "window cannot be split further").
  - 2026-05-20..24 is PARTIAL with 0 pages; 2026-05-24..06-01 is PENDING.
  - About 80 of the 100 attempts went to this one combination.
- **Not reached (11, PENDING):** Karnataka Davanagere (3), Madhya Pradesh BALAGHAT (2), Maharashtra Nandurbar (2),
  Tamil Nadu Coimbatore (2), Uttar Pradesh AGRA (2).
- **Observations:**
  - 78,671 records were retrieved in total. **3,468 are verified**, all telemetric: manual 0, unclassified 0.
  - 212 distinct (agency, station) pairs. Unit `m` throughout.
  - Datatypes: `GGZ` "GPRS-Water Level", and `MS4` "GPRS Water Level - AMSL4" (Gujarat SW GW only, values up to 362.85,
    apparently elevation above mean sea level).
  - Both datatypes are kept as received. They must not be mixed in later feature work without review.
  - The 18,000 records of REVIEW_REQUIRED windows (and the pages of their split parents) are **not certified**.

### 24.D Source finding: unstable ordering of multi-page results (Gujarat SW GW, Kachchh)
- This feed delivers about 1,300 readings a day (about 180 stations × 4 readings × 2 datatypes), so one day needs
  2 pages of 1,000.
- Page 1 repeatedly returned rows identical to rows on page 0. Examples:
  - 2026-05-08: all 319 page-1 rows were repeats, leaving 1,000 distinct keys instead of about 1,319;
  - 2026-05-01: 85 of 130 page-1 rows were repeats.
- No page contained a duplicate within itself.
- This is consistent with the source paging over an unordered result. Missing rows are therefore likely; it is not
  just duplication.
- **When it works:** 2026-05-12 returned 1,000 + 369 rows with no overlap. A non-overlapping split is complete when
  the total stays the same between calls.
- **The collector behaved as designed:** it split windows, then stopped each at REVIEW_REQUIRED, and certified nothing
  incomplete.
- **Effect on later work:** any combination with more than 1,000 readings a day cannot be certified with page size
  1000. Continuing would spend budget on REVIEW_REQUIRED days.
  - The next pending windows in collector order are the Kachchh SW GW remainders (Gujarat sorts before Karnataka).
- **Possible remedies (none applied; each needs the user's decision):**
  1. A small diagnostic testing whether the source honours a larger `size` value, for example 2,000 to 5,000. Changing
     `page_size` changes window identity, so it is a config or contract change that needs review.
  2. Re-fetch REVIEW_REQUIRED days with `--requeue-failed`. The outcome is non-deterministic and costs requests.
  3. Defer this dense feed and collect the other combinations first, through a new narrowed authorization.

### 24.E Checks
- `integrity_check` ok.
- All 2,042 archive files match their checksums.
- `m3_collect verify` PASS (153 valid receipts, 0 issues).
- The ledger reconciles by tag (pilot 100).
- Sample SHA unchanged.
- No pre-existing `data/` file changed (+200 archive files, +2 report files).
- `verify_m0` 0.
- Storage: archive 46 MB, checkpoint 2.5 MB.

## 25. May pilot re-run refusal: investigation and scope fix (2026-12-03, offline; 0 requests sent)

### 25.A What happened
- A second `collect` for `M3-C-MAY-PILOT-0001` was refused with 0 requests sent, for two reasons:
  1. `manifest scope '3e5a2024…' != authorized scope '582c2e56…'`;
  2. `budget insufficient: authorization M3-C-MAY-PILOT-0001 has 0 of 100 requests left`.
- The refused run wrote nothing; the checkpoint SHA is still `d8fbbdec…` (the post-pilot value). No collector was running.
- The pilot already ran once (run 13, §24): 100 tagged attempts (94 OK, 6 empty), all archived, no reservations or
  uncertain outcomes.

### 25.B Budget: legitimate, not reset
- 100 tagged attempts = cap 100. The authorization is exhausted as designed. No ledger row, count or cap was changed.

### 25.C Scope mismatch: a defect, fixed
- **Cause.** `m3_planning.build_manifest` added every existing non-SPLIT window of an in-scope request as an
  `EXISTING` row, including the children the collector creates when it splits a planned window. After the pilot split
  the Kachchh Gujarat SW GW window (`9045452215…`), the rebuilt pilot scope had 38 rows (the 17 authorized + 21
  descendants), so its hash changed. The same would have refused `M3-C-MAY-0001` and any authorization after a split.
- **Fix** (`level1_groundwater/src/m3_planning.py`, `build_manifest`): also select `parent_window_id`, and drop an
  `EXISTING` row whose ancestor chain reaches a planned window. The collector reaches those children through the
  planned window (`with_descendants`), and reports roll them up the same way (`m3_data._descendants`). Leaves under a
  non-planned SPLIT root stay listed, as before. The gate, the scope comparison and budget enforcement are unchanged.
  No authorization hash or record was edited.
- **Offline confirmation** against the real checkpoint (read-only): all five Phase C scopes rebuild to their recorded IDs
  (`M3-C-0001` 767d39fb…, `DIAG-0001` 59fc0070…, `DIAG-0002` ab8002a5…, `MAY-PILOT-0001` 582c2e56… with 17 rows, DRAFT
  `MAY-0001` d1e38a7a… with 1,303 rows).

### 25.D Tests
- New `test_x_m3_full_pipeline.SplitScopeStabilityTests` (4 tests; fake transport with `repeat_page=1`, temporary
  checkpoint): the scope_id is unchanged after a real collector split; an exhausted budget is still refused, with no
  request; a widened scope still changes the ID and is refused; a new authorization for the same scope finishes the
  children without re-sending the parent's pages.
- With the fix disabled, 2 of them fail with exactly the production refusal messages.
- M3 groups Q, R, S, T, U, V, W, X, Y: 295 tests OK. `verify_m0` PASS.

### 25.E State and what continuing needs
- Pilot leaves: VERIFIED_COMPLETE 3 (3,468 records), VERIFIED_EMPTY 3, REVIEW_REQUIRED 18, PARTIAL 1, PENDING 12
  (11 never-reached windows + the Kachchh SW GW remainder).
- `M3-C-MAY-PILOT-0001` is exhausted, so continuing needs a **new authorization** from the user. Its first runnable
  windows in collector order are the Kachchh Gujarat SW GW remainders, which hit the §24.D pagination issue, so the
  user should decide the §24.D remedy (or a scope that excludes that feed) first.
- Evidence: `logs/m3_pilot_refusal_20261203/`. Checkpoint, M2 sample and register hashes are unchanged.
- Status: the fix is REVIEW PENDING for the independent verification session.

## 26. Phase D historical collection: preparation (2026-12-03; offline, 0 requests sent, nothing activated)

### 26.A Pre-live checks
- M2 sample SHA `ed1730a8…` unchanged. Main checkpoint `d8fbbdec…` unchanged, `integrity_check` ok (153 valid pages).
- Scope fix (§25): SplitScopeStabilityTests, DataAuthorizationTests and group S re-run: 49 tests OK. Independent review
  by a separate session is still pending.
- Real register, offline gate: `M3-C-MAY-PILOT-0001` with max 1 is refused (0 of 100 left).
- No collector process running (only headroom MCP servers).
- Gujarat SW GW: 18 REVIEW_REQUIRED one-day windows, 1 PARTIAL and 1 PENDING (Kachchh, May 2026) stay quarantined; the
  first Phase D tranche contains no Gujarat district.
- Contract limit: a REGISTRY scope narrows by state and district only, not by agency. Gujarat CGWB cannot be collected
  without also scheduling Gujarat SW GW in the same district until agency narrowing is added (a reviewed change) or the
  SW GW pagination issue is resolved.

### 26.B Inventory (from the verified M1 audit plus the M2/M3 checkpoints; nothing copied or migrated)
- Legacy, read-only, not M3: GW01 TN SW GW manual 917,463 (1991–2019); GW02 TN SW GW telemetric 327,633 (2000–2020);
  GW03 (= GW04) TN SW GW telemetric 3,329,036 (2021–2025, NWDP); GW12 ∪ GW15 India-WRIS CGWB Tamil Nadu 2,861,390 distinct
  keys (2019–2026-01; request parameters not stored per page); GW09 TN 318,527 (2018–2026-06); GW05 India-WRIS archive
  (Recycle Bin) 769,928 in Coimbatore, JAIPUR, Baleshwar, AGAR MALWA (2020-01 – 2026-06-04, request parameters stored).
  Active legacy files are present at their audited sizes.
- M2 sample: 13,444 records, Coimbatore Jan–Feb 2024.
- M3: 78,960 records in 153 valid pages; 3,757 verified (5 windows).

### 26.C Drafts (offline, `draft-data --phase D`, both DRAFT, same ID `M3-D-HIST-0001`, only one may be activated)
| Draft | Districts (IDs) | Windows | Scope ID | Cap / per run | Request estimate (low/central/high) |
|---|---|---|---|---|---|
| `M3_phase_D_HIST_0001_4district_draft.json` | Coimbatore 133112, AGAR MALWA 123151, Baleshwar 121103, JAIPUR 108116 | 693 | `eeb2811a…` | 2,400 / 200 | 1,329 / 1,637 / 2,330 |
| `M3_phase_D_HIST_0001_2district_draft.json` | Coimbatore 133112, AGAR MALWA 123151 | 308 | `474686d0…` | 1,000 / 200 | 643 / 797 / 1,105 |
- Both cover 2020-01-01 to 2026-05-31 (77 monthly windows per district–agency).
- The estimates use GW05 per-year record counts (all four districts are GW05 districts, so availability is evidenced)
  and 1,000 records per page, with 2 requests for an empty window.
- Reuse: 4 registered PENDING windows are reused, not re-planned: Coimbatore CGWB and TN SW GW, 2024-01 (the unused
  `M3-C-DIAG-0002` control) and 2026-05 (the exhausted pilot). Proposal: activating HIST-0001 closes `M3-C-DIAG-0002` and
  `M3-C-MAY-PILOT-0001`, so no active or unfinished scope overlaps.
- These districts duplicate GW05 holdings. GW05 is in the Recycle Bin and cannot be used without the user's decision.
  M3 collection gives verified provenance and a completeness cross-check against GW05.

### 26.D Disk preflight (offline)
- E: has 126.6 GB free. Upper bound: 6.5 GB for a 200-request run, 17.0 GB for a 2,400 cap (5 GiB reserve included).
- Measured: data page ≤ 524,389 B (mean 426,212 B, about 518 B/record), empty 78 B, sidecar about 1.9 KB.
- Assumed (needs `--preflight-approval`): 1 MiB per response, 4 KiB sidecar.
- Evidence: `logs/m3_phaseD_prep_20261203/`.

## 27. Phase D tranche 1: activation and first live batch (2026-12-03)

### 27.A Authorization (user-approved via AskUserQuestion: "4 districts, cap 2,400")
- `M3-D-HIST-0001` activated from `M3_phase_D_HIST_0001_4district_draft.json`: phase D, scope `eeb2811a…` (693 windows;
  Coimbatore 133112, AGAR MALWA 123151, Baleshwar 121103, JAIPUR 108116; 2020-01-01 to 2026-05-31), cap 2,400, per run
  200, record SHA `b817c5a5…`.
- Closed (as approved) because HIST-0001 took over their Coimbatore windows: `M3-C-DIAG-0002` (0 used) and
  `M3-C-MAY-PILOT-0001` (100/100 used). Status changed to CLOSED and re-hashed; nothing else in the records changed.
  Register SHA `c29e81dd…`; previous copy in `logs/m3_phaseD_prep_20261203/register_before_activation.json.log`.
- Disk preflight approval reference: `PREFLIGHT-M3D-HIST-20261203-01`.
- Tests updated: the test_w helper (active set and closed set) and the test_s active count (5). Groups S and W: 81 OK.

### 27.B Plan and run
- `plan` (run 14): 689 new windows plus 4 already present; 0 requests; scope ID unchanged.
- `collect` (run 15): 200 requests (102 OK, 98 empty = 49 windows × 2 confirmations); no HTTP or source error; exit 4
  (per-run budget used, normal pause).
- Windows: 140 completed (VERIFIED_COMPLETE or VERIFIED_EMPTY), 558 pending, 0 REVIEW_REQUIRED. 5 Madhya Pradesh GW 2024
  months split on cross-page duplicates and every child verified.
- Observations: 47,726 retrieved this run, **40,965 verified** in scope (all Agar Malwa so far; collector order is
  state-alphabetical, so next come the rest of Agar Malwa, then Baleshwar, Jaipur and Coimbatore).
- Cross-check with legacy GW05 (Agar Malwa, both agencies): 2020: 337 = 337; 2021: 2,020 = 2,020; 2022: 7,026 = 7,026;
  2023: 8,752 = 8,752.
- Checks: `integrity_check` ok; every attempt has body and meta; `verify` PASS (304 valid receipts, 0 issues); scope ID
  stable after real splits; M2 sample SHA unchanged.
- Budget: 200 of 2,400 used; 2,200 remain. The next invocation needs the user's go-ahead.
- Evidence: `logs/m3_phaseD_live_20261203/`; reports `data/audit/m3/collection/phase_D_M3-D-HIST-0001_run000015.{json,md}`.

## 28. Phase D batches 2–3 (2026-12-03)
- Run 16 (batch 2, started by this session): 200 requests; 43,257 newly verified (Agar Malwa done, Baleshwar CGWB done).
- Run 17 (batch 3, launched by the user from a terminal; this session found it at 126/200 and waited, starting nothing):
  200 requests (62 OK, 118 empty, 20 API_ERROR); 29,934 newly verified (Baleshwar Odisha GW).
- Source error: agency `Odisha` (Baleshwar), 2022-12 to 2025-01: 20 windows got HTTP 200 with body statusCode 500
  `An error occurred: For input string: "GGZ"` (87 B). This is a server-side parsing failure, not "no data". The 20 windows
  are REVIEW_REQUIRED (1 attempt each, archived); the other 57 windows of this agency are VERIFIED_EMPTY.
- After run 17: Phase D 114,156 verified, all M3 117,913. 600 of 2,400 used. integrity ok, `verify` PASS (583 receipts).

## 29. Nationwide automation and package (2026-12-03, from 20:20 IST)

### 29.A Runner (no new collector; orchestrates `m3_collect.py`)
- `level1_groundwater/collect_nationwide.py`: one sequential process. It reads `config/groundwater_nationwide_queue.json`
  (re-read after each authorization) and, per ACTIVE authorization, runs `plan` once if windows are unregistered, then
  `collect` with min(200, per-run limit, remaining budget) while the outcome is a normal pause. Then it goes to the
  next authorization. `verify` runs every 10 invocations and at the end.
- **Stops** on: refusal (other than an exhausted budget), `verify` failure, an edited record, another collector
  appearing, 3 circuit-open pauses in a row, a third rate limit, or any exit 5.
- **Moves on** when: the scope is complete, the budget is exhausted (pending windows stay for a continuation), or
  3 invocations in a row send nothing.
- It never edits the register, the ledger or evidence.
- Single writer: a process scan plus `logs/groundwater_nationwide/runner.lock`.
- Progress after every invocation: `data/audit/groundwater_nationwide_progress.json`. Logs (including every child's
  output) in `logs/groundwater_nationwide/`.
- `--finalize` (automatic at the end of the queue) writes:
  - `data/coverage/groundwater_{state,district,monthly}_coverage.csv` and `groundwater_unresolved.csv` (windows plus
    the geography gaps in `config/groundwater_geography_gaps.json`);
  - `data/audit/groundwater_nationwide_summary.json`;
  - a streaming state/year export at `data/processed/groundwater/collection/partitions/state=*/year=*/observations.csv`.
    It uses the existing `observations.normalise` (value text verbatim, unit as received, full provenance) on
    sha256-checked VALID pages of VERIFIED_COMPLETE windows, and drops exact duplicates within a partition.
  - The existing in-memory `export` is unchanged; it holds all rows in RAM, so it is not suited to the national volume.
- Tested on a checkpoint snapshot: 123,910 rows, 17 partitions, 0 bad bodies.

### 29.B Agency exclusion (minimal contract change)
- `m3_data.normalise_spec` and `build_scope` accept an optional `exclude_agencies` list of exact source agency names.
  The key is written only when non-empty, so all five recorded scopes rebuild to their recorded IDs (checked).
- Tests: `test_x_m3_full_pipeline.AgencyExclusionTests` (2) and SplitScopeStabilityTests (4) are OK.
  - The module's data-tree guard reports the live collector's concurrent writes. That is expected while collecting
    and is not a test failure.

### 29.C Nationwide package (approved by the user via AskUserQuestion: "Approve as drafted")
- Package: `docs/architecture/m3_planning/nationwide/M3_phase_D_NAT_package_2026-10-31.json`, sha256
  `acc10eb32d40198275ed90879588ba2b365afa3340a845a36b0d57fdfcd97672`. Generated by
  `level1_groundwater/nationwide_package.py draft`.
- 32 phase D authorizations, `M3-D-NAT-01-ANDAMAN-NICOBAR` … `M3-D-NAT-32-WEST-BENGAL`. Each covers every district and
  agency of its state, 2020-01-01 to 2026-10-31.
- Size: 104,550 windows; Gujarat SW GW (28 combinations) is excluded as quarantined (§24.D).
- Budget: caps are 2.5 × open windows, rounded up per state: combined 262,300, per run 200. Measured cost: 1.761
  requests per finished window (347 windows).
- Preflight `PREFLIGHT-M3D-NAT-20261203-01`: ASSUMED 1 MiB per response, 4 KiB per sidecar, 5 GiB reserve.
- Also approved:
  - close `M3-D-HIST-0001` when the runner finishes it (its leftovers are covered by the state scopes, with the same
    window IDs, so nothing completed is re-sent);
  - queue the already-active `M3-C-0001` (November 2026 probes) last.
- The November windows are not in the state scopes (end 2026-10-31), so they do not overlap.

### 29.D Source finding: inconsistent first empty (CGWB, Jaipur and Coimbatore)
- Some CGWB months answered "No data found" on page 0, then returned data on the confirmation request.
- The collector marks these `EMPTY_INCONSISTENT` / REVIEW_REQUIRED and certifies nothing.
- They are recoverable later with one `--requeue-failed` pass. Not done automatically, because the requeue would also
  retry the deterministic GGZ errors.

## 30. Four-state execution mode (2026-12-03, 21:55 IST onward)

User brief: collect Madhya Pradesh, Odisha, Rajasthan and Tamil Nadu completely (2020-01 .. 2026-10) with the
approved state authorizations, and stop scheduling other states.

- **Handover without killing anything.** The nationwide runner (PID 27908) had no stop control loaded. A new
  runner was started with `--wait-for-handover`. The old runner's existing single-writer guard saw it before
  its next batch and stopped at 22:05:50. That was after its in-flight batch (Andhra Pradesh, runs 31–32,
  400 requests); verify then passed (169 s). The new runner started at 22:08:45 (PID 27900). Andhra Pradesh:
  400 of 6,000 used, the remainder stays authorized and untouched.
- **Runner additions** (`level1_groundwater/collect_nationwide.py`):
  - a selected-state mode: the queue file names `states`, `end`, `progress_file` and `report_prefix`;
  - a `STOP` file control: `logs/groundwater_nationwide/STOP` stops at the next batch boundary and is renamed
    when honoured;
  - `--wait-for-handover`;
  - a per-state profile in the export (stations, earliest and latest observation, modes);
  - `--finalize --queue <file>` writes `data/coverage/groundwater_four_state_coverage.csv` and
    `data/audit/groundwater_four_state_report.json`.
- **Queue:** `config/groundwater_four_state_queue.json`: NAT-18 MP (cap 21,200), NAT-23 Odisha (13,000),
  NAT-26 Rajasthan (20,100), NAT-27 TN (13,800). No record, scope, hash or cap changed; budgets are not
  combined.
- **Districts:**
  - Source district IDs: MP 56, Odisha 32, Rajasthan 65, TN 41.
  - Request triples: MP 105, Odisha 65, Rajasthan 98, TN 67.
  - Requests are made by name. IDs that share a name (TN Cuddalore 133118/407 etc.) or differ only by case
    (Rajasthan AJMER/Ajmer, verified aliases) map to one request triple. The manifest keeps every source ID
    per triple.
- **Progress:** `data/audit/groundwater_four_state_progress.json`.

## 31. Recovery after interrupted runs 69 and 70 (2026-12-04)

**Status: groundwater collection resumed; M3 stays IN PROGRESS.** No code, config, authorization, cap, queue,
`MILESTONES.md` or `config/project.json` change. No data was deleted or rewritten. Rainfall and ET were not touched.

### 31.1 Cause of `collect REFUSED (exit 3)`
- **Run 69** (NAT-18, PID 9556) started 05:50 IST. Its process tree ended at 08:07:40 IST. The System log has a
  user power-off/sleep from Explorer (event 1074), a logoff (7002) and sleep (42).
- **What it left behind:**
  - the run was still `RUNNING`;
  - its last attempt `20261204T023640_077386534e88` was `RESERVED` with no outcome;
  - window `aba5597c…` (MP / DAMOH / Madhya Pradesh GW / 2023-06-16) was `IN_PROGRESS`;
  - the run had no data report.
- **The refusals:** the 10:32 and 11:07 IST runner restarts were refused by the `collect` gate
  (`m3_collect.py` line 699) with "run 69 of M3-D-NAT-18-MADHYA-PRADESH has no data report". They sent 0 requests.
- **Verify at 11:35:** FAIL for these three items only.
- **Checkpoint:** `PRAGMA quick_check` ok (read-only).

### 31.2 Recovery (existing mechanisms only)
1. `m3_collect.py data-report --phase D --authorization-id M3-D-NAT-18-MADHYA-PRADESH --run-id 69` (exit 5).
   The report is built read-only from the ledger and states `run_status RUNNING`: 156 requests (123 OK, 28 EMPTY,
   4 TRANSIENT, 1 RESERVED), 84,582 records retrieved.
2. **First relaunch at 12:46 IST:** the runner was launched detached via WMI. Its process tree ended at 12:52:44 IST
   during the pre-request checks. The wrapper's stderr shows `^C`; no checkpoint write took place.
3. **Second relaunch at 13:19 IST:** launched with `Start-Process`. It opened run 70, which closed run 69 as
   `INTERRUPTED` and reconciled the reserved attempt per the recovery rules. The tree ended silently about 13:33 IST
   with 11 requests sent and 1 `RESERVED`.
4. **Cause of the two later endings:** UNDETERMINED. There is no crash, logoff or power event.
5. `data-report ... --run-id 70` (exit 5; report states `RUNNING`, 11 requests, 4,600 records retrieved).
6. **Third relaunch at 13:55 IST** (PID 5788): run 71 closed run 70 as `INTERRUPTED`. It sent 13 requests (3 OK, 10
   TRANSIENT with 60–170 s timeouts) and ended `CIRCUIT_OPEN` at 14:19:57 IST with its report. The runner is waiting
   600 s and continues as designed.

### 31.3 Counts
| | Before (10:32 IST) | After run 71 (14:30 IST) |
|---|---|---|
| Verified M3 readings, whole checkpoint | 2,482,966 | 2,484,786 |
| Verified readings, four states | 2,374,488 | 2,376,308 |
| Request ledger | 11,184 | 11,208 |
| NAT-18 used / cap | 7,156 / 21,200 | 7,180 / 21,200 |

Every attempt stays charged, including the two interrupted ones.

### 31.4 Open points
- **Process lifetime:** runner PID 5788 runs as a background task of a Claude Code session. A durable runner should
  be started by the operator in their own terminal with `--wait-for-handover`. The session runner then finishes its
  batch, verifies and exits.
- **Process deaths:** any further hard process death leaves the same state. The same `data-report` command for the
  named run recovers it.
- **Source condition:** the groundwater endpoint was timing out at 14:00–14:20 IST, giving `CIRCUIT_OPEN`. While
  that lasts, the parallel gate pauses new rainfall/ET traffic.
