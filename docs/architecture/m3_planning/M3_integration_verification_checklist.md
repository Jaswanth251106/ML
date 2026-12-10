# M3 integration: checklist for the separate Claude Code verification session

**Who this is for.** A fresh Claude Code session (ADR-0013) that did not implement this work.
- Work read-only. Do not reuse the implementation session's conclusions; re-run everything.
- Write the result to `docs/milestone_reports/M3_integration_verification_report.md`, using the
  handoff template.
- A PASS is a recommendation; the user authorizes.

**What is under review:** ADR-0012 and `docs/handoffs/M3_implementation_report.md` §12.
- No live India-WRIS request may be sent during verification.
- `config/m3_authorizations.json` must not be created as ACTIVE.

## A. Baseline and integrity
- [ ] Record the hashes of every file under `data/`, then compare them at the end. Reference list:
      `logs/m3_integration/data_hashes_before.txt` (156 files).
- [ ] The sample checkpoint `data/checkpoints/groundwater_m2_sample.sqlite` SHA-256 is
      `ed1730a8…5ae7`, unchanged.
- [ ] `config/project.json`: M2 REVIEW PENDING and M3 NOT STARTED. `m3_gate.M2_GATE_INTEGRATION`
      is `False`.
- [ ] `level1_groundwater/src/collector.py` and `collect_groundwater.py` were **not** changed by the M3
      session. Compare with `logs/m3_integration/code_hashes_before.txt`, allowing for any recorded
      M2 Revision 7 changes.

## B. Commands, all with `-B`, recording exit code, test count and warnings
```powershell
.\.venv\Scripts\python.exe -B -W default -m unittest discover -s level1_groundwater/tests -t . -v
.\.venv\Scripts\python.exe -B -m unittest discover -s tools/tests -t . -v
.\.venv\Scripts\python.exe -B tools\verify_m0.py
.\.venv\Scripts\python.exe -B tools\verify_m1.py --full
.\.venv\Scripts\python.exe -B level1_groundwater\collect_groundwater.py verify --profile sample
.\.venv\Scripts\python.exe -B docs\architecture\m3_planning\check_collector_patch.py
.\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py status
```

## C. IR-1: authorization and budget (try to break them)
- [ ] `m3_collect.py discover --phase A --authorization-id M3-A-0001 --max-requests 5` on the real
      project returns exit 3 and lists every blocker. No `data/` file is created, and the transport is
      never built.
- [ ] `--max-requests` missing, 0 or negative is refused; it is never treated as unlimited.
- [ ] Every attempt is charged, retries included. A crash between send and ledger commit must not
      give back budget (group W NetworkFailure and CheckpointIntegrity).
- [ ] No route around the gate through another profile:
  - the sample budget cannot be used for M3 (`forbidden_checkpoints`);
  - the M2 CLI `collection` profile is today blocked only by M3 NOT STARTED. Confirm the tripwire test
    and the `status` blocker.
- [ ] An edited ACTIVE record (hash mismatch), a duplicate ID, a wrong endpoint or a wrong checkpoint
      is refused.

## D. IR-2: discovery and recovery
- [ ] Resume after PAUSE does not re-request VERIFIED tasks.
- [ ] A state list that differs from `expected_state_codes` gives `STOPPED_REGISTRY_DRIFT` before any
      district request, and again on every later invocation.
- [ ] District IDs that share a name (fixture IDs 101, 104, 201 "North") stay separate. The report
      lists them under names and never merges them.
- [ ] An empty response is only CONFIRMED_EMPTY after confirmation; it is never treated as complete
      on the first attempt.
- [ ] A missing report for an earlier run blocks the next invocation, and `report` regenerates it
      without overwriting.
- [ ] Re-check against M2 Revision 7's `recovery.py` and `evidence.py` changes: group W must still
      pass on the final M2 code.

## E. IR-3: dates
- [ ] `m3_collect.py dates --now 2026-12-03T06:00:00+00:00`: bulk 2020-01-01 → 2026-11-30, and recent
      2026-12-01 → 2026-12-02 only with `--include-recent`.
- [ ] Each of these is refused, not clamped:
  - `--end 2026-12-02` (running month);
  - `--start 2019-12-31`;
  - a future start;
  - start after end;
  - `--end` together with `--include-recent`.
- [ ] Check the IST boundary: UTC 18:29 versus 18:30 on the last day of a month.

## F. IR-4 / H3: `verify_m0`
- [ ] Recreate Codex's H3 fixture: a stray `.exe`, `.ps1`, `.bat` and unexpected files inside
      `docs/architecture/m3_planning/dry_run_x/`. Each must be reported by its bare path, and the
      real tree must still PASS.
- [ ] Before M3 starts, a file under `data/raw/groundwater/m3/` is reported. The allowance only
      applies once M3 is IN PROGRESS.
- [ ] No existing protection is weakened. Diff `tools/verify_m0.py` against
      `code_hashes_before.txt` and read every removed line.

## G. Operator output and claims
- [ ] Exit codes 0, 3, 4, 5 and 130 match their outcomes, and the reports carry an operator action.
- [ ] Every report and `status` output carries `nationwide_claim: NONE…`. No document claims
      nationwide coverage or collection.
- [ ] `record-hash` on a register returns per-record hashes.

## H. The documented collector patch
- [ ] The anchors still match the current `collector.py`; `check_collector_patch.py` passes 5/5 and
      the file hash is unchanged.
- [ ] The patch removes the `collection` exemption, takes both budgets only from an allowed decision,
      and refuses `collection` discovery and data calls outside `m3_collect`.

## I. Workflow documents
- [ ] The AGENTS.md and CLAUDE.md shared blocks are identical (`verify_m0`), and the required phrases
      are present.
- [ ] Historical Codex reports in `docs/milestone_reports/` are unchanged.

## Verdict
Return one of:
- **M3 INTEGRATION VERIFIED: READY FOR USER DECISION**
- **M3 INTEGRATION FAIL: CORRECTIONS REQUIRED**, with findings and reproduction steps.

A PASS does not start M3, activate `M3-A-0001` or enable `M2_GATE_INTEGRATION`.
