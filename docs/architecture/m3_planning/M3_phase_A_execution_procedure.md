# M3 Phase A: execution procedure and authorization checklist (prepared, NOT activated)

- **Status:** PREPARED ONLY.
  - `M3-A-0001` is **not** active, and `config/m3_authorizations.json` does not exist.
  - No request has been sent.
  - `m3_collect.py status` reports `live_execution: BLOCKED` with **four** standing blockers (2026-12-03
    15:10 IST): `M2_GATE_INTEGRATION` False, M2 not COMPLETED, M3 not IN PROGRESS, no ACTIVE authorization.
    The fifth earlier blocker (IR-1 not applied) is gone: the collector integration is applied (ADR-0014).
- **Author:** Claude Code M3 implementation session, 2026-12-03. Updated by the full-implementation
  session the same day (§1 row 2; the cap of 37 is unchanged, as no new evidence has been gathered).
- **Design:** ADR-0012, ADR-0014. **Workflow:** ADR-0013.
- **Scope of Phase A:** India-WRIS master **state list** (1 request) and the **district list of each of
  the 32 listed states** (32 requests), in the new M3 checkpoint `data/checkpoints/groundwater.sqlite`.
  - 33 planned requests, plus 4 retries, gives a recommended cap of **37**.
  - The per-run limit is 20, so at least two invocations are needed.
- **Not part of Phase A:** no agency list, groundwater observation, rainfall or evapotranspiration
  request.

## 1. Preconditions, in order (each one is someone else's decision or review)

| # | Condition | Who | How to confirm |
|---|---|---|---|
| 1 | M2 Revision 7 passes a separate Claude Code verification, and the user sets M2 **COMPLETED** | verification session, then the user | `MILESTONES.md`, `config/project.json` |
| 2 | ~~The M2 owner applies `M3_collector_integration_patch.md` (IR-1..IR-3) and its IR-5 tests~~ **Done 2026-12-03** (ADR-0014; groups G, W, X) | implementation session | `m3_collect.py status` → `collector_integration_applied: true` (confirmed) |
| 3 | A separate verification session reviews the applied integration, groups W and X and the data phases (ADR-0012, ADR-0014) | verification session | `docs/milestone_reports/M3_verification_report.md` |
| 4 | A reviewed one-line change sets `M2_GATE_INTEGRATION = True` in `level1_groundwater/src/m3_gate.py` | implementation session, after 3 | group W tripwire still green; `status` → `m2_gate_integration: true` |
| 5 | The user sets M3 **IN PROGRESS** in `config/project.json` and `MILESTONES.md` | user | `verify_m0` PASS (statuses match) |
| 6 | The user activates `M3-A-0001` (§2) | user | `status` → `authorizations[0].status: ACTIVE`, `record_problems: []` |

The order of 3, 4 and 5 still matters: live execution must not be enabled before the review. Since
IR-1 is applied, M3 IN PROGRESS no longer opens the M2 CLI: `collect_groundwater.py --profile
collection` refuses `discover`, `start` and `resume` without an allowed scope-bound gate decision,
which only `m3_collect.py` can attach (group X `CollectorBypassTests`).

## 2. Activating `M3-A-0001` (the user's action)
> **2026-12-03:** the rev1 draft `M3_phase_A_authorization_draft.json` is **SUPERSEDED**. It has no
> `expected_state_codes`, so it has no state-list drift stop. See
> `M3_phase_A_authorization_draft.SUPERSEDED.md`. Use only rev2 (or a regenerated rev3).

1. Start from `docs/architecture/m3_planning/M3_phase_A_authorization_draft_rev2.json`, which holds
   `draft_record`:
   - 32 `expected_state_codes`, 33 task IDs;
   - `max_requests` 37, `per_run_limit` 20;
   - endpoints `master_states` and `master_districts`.
2. If the archived state list has changed since the draft, do not edit it by hand. Regenerate it:
   ```powershell
   .\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py draft --authorization-id M3-A-0001 `
       --out docs\architecture\m3_planning\M3_phase_A_authorization_draft_rev3.json --max-requests 37 --per-run-limit 20
   ```
3. Create `config/m3_authorizations.json`:
   ```json
   {"schema": "aquaviz-m3-authorizations-1", "records": [ <the draft record> ]}
   ```
   Then, in the record:
   - set `status` to `ACTIVE`;
   - fill in `authorized_by` (a role, not personal data) and `authorized_date` (YYYY-MM-DD);
   - optionally lower `max_requests`. It must not be below 33, or Phase A cannot finish.
4. Recompute the hash. The command hashes each record of the register separately; write the value
   printed for `M3-A-0001` into its `record_sha256`, then run it again to see `matches_recorded: true`:
   ```powershell
   .\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py record-hash config\m3_authorizations.json
   ```
5. Confirm the record is accepted: `m3_collect.py status` shows no `record_problems`, and the only
   remaining blockers are the ones you have not yet cleared.

Any later edit to the record changes its hash, and the gate then refuses. The ID may appear only once.

## 3. Pre-run checklist (operator, every invocation)
- [ ] `.\.venv\Scripts\python.exe -B tools\verify_m0.py` → `RESULT: PASS`.
- [ ] `m3_collect.py status`:
  - `live_blockers` is empty;
  - `missing_reports` is empty;
  - note `remaining` for M3-A-0001.
- [ ] No other process uses `data/checkpoints/groundwater.sqlite`, and no other job has an overlapping
      scope (CLAUDE.md "no overlapping downloads").
- [ ] Choose `--max-requests N`, with 1 ≤ N ≤ min(20, remaining). The gate refuses a larger N rather
      than reducing it.
- [ ] Disk preflight with the same settings (the first run uses ASSUMED sizes):
  ```powershell
  .\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py preflight --max-requests 20 `
      --bytes-per-response 65536 --sidecar-bytes 4096 --reserve-gib 5 --preflight-approval "<reference>"
  ```
  It must return PROCEED, or PROCEED_WITH_OPERATOR_APPROVAL with your reference recorded.
- [ ] Record the data-tree hashes before the run (`logs/m3_integration/data_hashes_before.txt`
      method).

## 4. The command
```powershell
.\.venv\Scripts\python.exe -B level1_groundwater\m3_collect.py discover --phase A --authorization-id M3-A-0001 `
    --max-requests 20 --bytes-per-response 65536 --sidecar-bytes 4096 --reserve-gib 5 `
    --preflight-approval "<reference>"
```
After the first invocation, measured sizes appear in the report. Later invocations can then pass
`--measured-sizes` with the measured values instead of an approval reference.

## 5. Reading the result

| Exit | Outcome | Operator action |
|---|---|---|
| 0 | DONE: PHASE_COMPLETE | Read the report. Phase A is finished. Phase B needs its own authorization, sized by the report's `next_phase` |
| 3 | REFUSED, nothing sent and nothing written | Fix every listed reason. Do not edit the ledger or the record to get past it |
| 4 | PAUSE: per-run limit reached, or waiting for a retry deadline | Run §3 again, then the same command after the stated time |
| 5 | STOP: authorization exhausted, state list changed, unresolved tasks, fatal local error, circuit open | Read the report's `action`. A state-list change needs a **new** authorization from a regenerated draft |
| 130 | Interrupted | A report is still written. Check `missing_reports` in `status`. If one is missing, regenerate it with `report --phase A --authorization-id M3-A-0001 --run-id <n>` |

Each invocation writes `data/audit/m3/discovery/phase_A_M3-A-0001_run<NNNNNN>.json` and `.md`. Until
that report exists, the next invocation is refused.

**Never claim nationwide coverage from Phase A.** The report's `nationwide_claim` stays `NONE`.
District lists are not agency or observation coverage. States missing from the source list
(Mizoram, Sikkim, Ladakh, Lakshadweep) stay UNKNOWN or absent; they are not assumed covered.

## 5a. Every condition that must hold before the first live India-WRIS request
All are checked by `m3_gate.evaluate` and `m3_collect.py discover` at every invocation; any failure
refuses before the checkpoint is created and before a transport exists.
1. `M2_GATE_INTEGRATION = True` in a reviewed change (today False).
2. M2 COMPLETED and M3 IN PROGRESS in `config/project.json` (today REVIEW PENDING / NOT STARTED).
3. `config/m3_authorizations.json` exists, with `M3-A-0001` exactly once, ACTIVE, signed (`authorized_by`,
   `authorized_date`), its `record_sha256` matching, phase A, endpoints state/district lists, checkpoint
   `data/checkpoints/groundwater.sqlite`, task scope = the state list + 32 district lists.
4. `--max-requests` a positive integer ≤ per-run limit (20) and ≤ remaining authorization budget; the
   checkpoint ledger plus the request stays within the sum of ACTIVE caps for that checkpoint.
5. Not the M2 sample profile or checkpoint.
6. Disk preflight PROCEED (or PROCEED_WITH_OPERATOR_APPROVAL with a recorded reference).
7. M3 write areas open (`m3_paths.guard_profile`: M3 started).
8. Every earlier run of the authorization has its report; the archived discovery evidence is intact.

## 6. After Phase A
- Run `verify_m0`, `verify_m1 --full` and the sample `verify`. The sample checkpoint hash
  (`ed1730a8…5ae7`) must be unchanged. Pre-existing `data/` files must keep their hashes; new files
  appear only under the M3 allowance.
- Hand the reports to a separate verification session before any Phase B authorization.
