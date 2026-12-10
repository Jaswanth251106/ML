# ADR-0012 — M3 collector integration: one gated operator path, reports before resumption, fail closed

- **Status:** Proposed by the Claude Code M3 implementation session, subject to a separate Claude Code
  verification session (ADR-0013). M3 remains **NOT STARTED** (D7). Nothing is self-approved.
- **Date:** 2026-12-03.
- **Builds on:** ADR-0007 (offline planning) and ADR-0009 (pre-collection safeguards).
- **Context:** the user's brief "M3 — start implementation and controlled execution preparation" asks
  for IR-1 to IR-5 and the operational pieces, with no live India-WRIS request. M2 Revision 6 was
  rejected (`docs/milestone_reports/M2_Revision6_independent_r6_codex_20261203053709.md`). Revision 7 is
  being implemented in a separate session, which owns `evidence.py`, `pagination.py`, `audit.py`,
  `recovery.py` and the collector while it is open.

## Decisions
### D1. One operator path for nationwide discovery: `level1_groundwater/m3_collect.py`
An M3-owned command implements IR-1 and IR-2 without touching M2 code. It provides:

| Command | Reads or writes | Purpose |
|---|---|---|
| `status` | read-only | live blockers, per-authorization budget use, task categories, missing reports |
| `dates` | read-only | IR-3 date segments (D4) |
| `preflight` | read-only | disk decision from command-line settings (D5) |
| `draft` | writes a DRAFT record outside `data/` | build a draft authorization from an archived state list |
| `record-hash` | read-only | content hash, for the user's activation |
| `discover` | the only command that can send | one bounded phase A or B invocation |
| `report` | writes a report | regenerate an earlier run's report |

`discover` checks everything **before the checkpoint is opened or created**, and refuses with every
reason listed (exit 3, nothing written, nothing sent). The checks are:
- earlier runs of the authorization that have no report (D3);
- the integrity of the archived discovery evidence (`m3_planning.registry_drift`, any problem refuses);
- the authorization record's scope consistency;
- the disk preflight;
- every `m3_gate.evaluate` condition: a positive `--max-requests` that never means unlimited; an
  ACTIVE, unique, unedited record; endpoints, checkpoint and scope; the durable ledger budget per
  authorization, per run and per checkpoint; the M2 sample checkpoint and budget refused; M2
  COMPLETED; M3 IN PROGRESS; `M2_GATE_INTEGRATION`.

The live transport factory is called only after an allowed decision. While `M2_GATE_INTEGRATION` is
False, no decision is allowed, so the command cannot reach the network (group W). The budgets come
only from the decision, and `WrisClient` enforces them on every attempt against the durable SQLite
ledger. Retries, uncertain and recovered attempts are all charged; nothing is refunded.

### D2. State-list drift stops phase A
An authorization may record `scope.expected_state_codes`. The new `draft` command always records it,
and `M3_phase_A_authorization_draft_rev2.json` holds the 32 codes. When it is recorded, a verified
state list that adds or drops a code ends the invocation with `STOPPED_REGISTRY_DRIFT`:
- this happens **before any district list is requested**;
- every later invocation of that authorization stops the same way;
- continuing needs a new authorization computed from the new list.

A record without `expected_state_codes` keeps the earlier behaviour: out-of-scope work is deferred and
never sent. `GateDecision` gains `expected_state_codes`; `m3_discovery.state_list_drift` implements the
comparison.

### D3. A phase report after every invocation, required before the next
`m3_phase_report` builds a report from the checkpoint (read-only, `immutable=1`), the archive and the
run result. It contains:
- the outcome class: DONE, PAUSE or STOP, with the operator action;
- request use: before, sent, remaining, the checkpoint total;
- every task as COMPLETED, PENDING, FAILED_RETRYABLE or UNRESOLVED, with reasons;
- out-of-scope deferrals and any state-list change;
- archive consistency;
- shared and padded district names (report only; IDs are never merged);
- geographic coverage: unresolved states and UTs, and states whose agencies are UNKNOWN;
- the coverage claim (never nationwide from a partial registry);
- a fresh planning dry run and the recomputed phase B cap.

Storage rules:
- Reports are written through `m3_paths.guard_m3_write` to `data/audit/m3/discovery/` (allowed only
  once M3 has started).
- A report is written atomically and never overwritten; a regenerated report gets a timestamped
  sibling.
- A run of the authorization **without a report blocks the next invocation** until `m3_collect.py
  report` succeeds. This covers interrupted runs and report-write failures.

### D4. Date windows (IR-3): `m3_time.collection_segments`
- **Historical bulk** runs from 2020-01-01 (the earliest; `config/project.json`) to the last day of the
  last complete month in IST.
- **The recent segment** (first day of the running month to yesterday) is separate, provisional, and
  collected only by revisit rounds. It never contains today or a future day.
- **Refused, never clamped:** a start before 2020-01-01, a future start, a start after the end, an end in
  the running month or later, an explicit end combined with the recent segment, and a naive clock.
- An explicit range is never shortened.
- The collector's `cmd_plan` policy is part of the M2-owned patch (D8).

### D5. Disk preflight settings on the command line
`--bytes-per-response`, `--sidecar-bytes`, `--reserve-gib`, `--measured-sizes` and
`--preflight-approval`.
- **Worst case:** the preflight charges the invocation's `--max-requests`.
- **Targets:** the checkpoint folder, the raw archive and the report folder, with one drive charged
  once.
- **Defaults:** discovery responses are assumed at 64 KiB and sidecars at 4 KiB. These are ASSUMED,
  so an approval reference is needed until Phase A measures them.
- **Outcomes:** insufficient or unmeasurable space blocks whatever the approval.
- **During a run:** a disk-full archive write is `FATAL_LOCAL_ERROR`, a STOP, with a report.

### D6. Workspace protection (IR-4, Codex M0 finding H3)
`tools/verify_m0.py`:
1. **Generated planning bundles** (`docs/architecture/m3_planning/dry_run*/`, today and in future) may
   hold exactly their five documented deliverables, which must parse as JSON or UTF-8. Any other name,
   type, nested path, empty folder, non-regular file or oversized file is reported, as a bare path.
2. **Executable and script files** are reported anywhere outside `.venv`, `.git`, `__pycache__` and
   `.python313`. None exist in the project.
3. **The narrow M3 collection allowance** from ADR-0009's proposal (`M3_COLLECTION_DIRS`, revisit
   rounds R01–R99, the exact checkpoint names) applies only once M3 has started. Transient SQLite files
   stay reported. It is cross-checked against `m3_paths` by a test.

None of this weakens an existing rule. Codex's unchanged H3 fixture now accepts only the legitimate log
and a valid manifest.

### D7. M3 status stays NOT STARTED, deliberately
The machine switch `config/project.json` M3 = IN PROGRESS is the **only** barrier in front of the M2
CLI's `collection` profile, which has no ledger budget (PL-2). Setting it before the collector patch
(D8) is applied would open an unbounded route. Implementation work is recorded in `MILESTONES.md`
without changing the status. A group W tripwire fails if M3 becomes IN PROGRESS, or
`M2_GATE_INTEGRATION` becomes True, while the bypass exists.

### D8. The M2-owned collector part is an exact patch, not applied
`docs/architecture/m3_planning/M3_collector_integration_patch.md` gives the exact diff for:
- `collector._client`: the budget comes from the decision, and the exemption is removed;
- `cmd_discover` and `cmd_collect`: `collection` is refused outside the M3 path;
- `cmd_plan`: the IR-3 policy.

It also lists the IR-5 tests for the M2 suite, and is proven offline by `check_collector_patch.py`,
which patches in memory, with the file hash unchanged.

**Order of application:** the M2 owner applies it after Revision 7 is verified. The separate
verification session reviews it together with group W. Only then does a one-line reviewed change set
`M2_GATE_INTEGRATION = True`.

## Alternatives considered
- **Edit `collector.py` now.** Rejected: the M2 session owns it and is editing M2 files (single
  writer), and M2 is unverified.
- **Set M3 IN PROGRESS now, because the brief says "start implementation".** Rejected: see D7.
- **Clamp `--max-requests` to the requests left.** Rejected: the gate refuses rather than silently
  changing an operator's number. The report and `status` show the remaining figure.
- **A partial-scope authorization always stops on new state codes.** Rejected: partial pilots are
  legitimate. The stop applies when the record states the expected list, which the draft for the real
  Phase A does.

## Consequences
- **Live discovery stays blocked by five independent barriers:**
  1. `M2_GATE_INTEGRATION = False`;
  2. IR-1 not applied in the collector;
  3. M2 not COMPLETED;
  4. M3 NOT STARTED;
  5. no ACTIVE authorization.
- **The test groups:** group W (43 tests) covers IR-5 end to end through the operator command. Groups
  Q, S and T are unchanged and green.
- **Data phases C and D** (bulk observations) are not wired. They need the manifest `scope_id` path and
  M2 Revision 7's completeness verdicts.
