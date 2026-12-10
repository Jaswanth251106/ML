# ADR-0009 — M3 pre-collection safeguards: execution gate, resumable discovery, date policy, revisit rounds, disk preflight, path allowance

- **Status:** Proposed by the implementing agent (Claude Code). It is subject to independent Codex
  review and to user decisions. M3 remains **NOT STARTED**, and live execution is **blocked**.
- **Date:** 2026-12-02 (session ended 2026-12-03 IST).
- **Context:** the M3 offline pre-collection development brief asked for:
  - every safeguard needed before any live M3 request;
  - no live request;
  - no change to M2-owned code;
  - no active authorization.

  M2 is REVIEW PENDING after Revision 5. ADR-0007 (M3 offline planning) stays in force; this record
  adds to it.
- **Scope:**
  - new M3 modules `m3_gate`, `m3_discovery`, `m3_time`, `m3_revisit`, `m3_preflight` and `m3_paths`;
  - extensions to `m3_planning` and `plan_m3.py`;
  - test groups S and T, plus a `data/` guard in group Q;
  - documents in `docs/architecture/m3_planning/`.

  No M2 module, M2 test, shared verifier or shared configuration file was changed.
- **New dependencies:** none (standard library only).

## D1. Live execution passes one fail-closed gate, and the gate is closed until M2 integrates it
`m3_gate.evaluate` lists **every** failed condition:
- a positive integer `max_requests` (missing, 0, bool, float and string are all refused);
- an authorization ID that occurs exactly once in the durable register `config/m3_authorizations.json`
  (absent = nothing authorized), where the record is:
  - ACTIVE;
  - content-hashed (an edited record is refused);
  - signed with who authorized it and when;
- the record's phase, endpoints and checkpoint match the invocation;
- neither the profile nor the checkpoint is the M2 sample (checked by path and by recorded profile);
- every planned task is inside the authorized scope (task IDs for discovery, manifest `scope_id` for
  data);
- budget, all counted in the durable ledger:
  - per authorization: attempts of runs tagged `m3-<phase>:<ID>` plus `max_requests` ≤ cap;
  - per run: `max_requests` ≤ the record's per-run limit;
  - per checkpoint: the whole ledger plus `max_requests` ≤ the sum of ACTIVE authorizations for it,
    so untagged runs count too;
- M2 COMPLETED and M3 IN PROGRESS;
- the disk preflight passed;
- `M2_GATE_INTEGRATION` is True.

**Why the hard block.** The M2 CLI can still start an unbounded `collection` run (PL-2) and repeat
discovery (PL-3). The M3 gate cannot stop a process that never calls it. The interface the M2 owner
must apply is in `M3_m2_integration_requirements.md`. Until it is applied, every decision is
`BLOCKED_BY_M2_INTEGRATION`.

**Alternative rejected:** patching `collector._client` here. That is M2-owned code, and M2 is under
review.

## D2. Discovery is a resumable task queue derived from the ledger
`m3_discovery.task_records` gives every task:
- identity, context and source IDs;
- planned parameters and status;
- an outcome category and the attempt count with attempt UIDs;
- retry eligibility and the failure reason;
- the evidence reference and the last attempt and verification times.

All of it is recomputed from the ledger, so nothing can drift. `run_phase`:
- sends each task at most once per invocation;
- never repeats VERIFIED or CONFIRMED_EMPTY tasks;
- never re-requests review outcomes (conflict, inconsistent, source-unavailable, unknown, auth,
  retries exhausted);
- continues past per-task failures;
- stops on RATE_LIMITED, UNKNOWN_RESPONSE or AUTH_REQUIRED;
- defers tasks outside the authorized scope (reported, never sent).

Agency tasks exist per district ID, so:
- two IDs with the same name are two tasks;
- a padded name keeps its task, because the payload carries the ID.

A per-task limit of 3 invocations (not raw attempts: the client's in-request retries count once)
leads to RETRIES_EXHAUSTED.

## D3. Empty agency lists are confirmed across invocations
The outcomes are:
- CONFIRMED_EMPTY;
- FIRST_EMPTY_RESPONSE;
- API_ERROR;
- RATE_LIMITED;
- TRANSIENT_ERROR;
- SOURCE_UNAVAILABLE_COMBINATION (HTTP 404/410 or application 404);
- UNKNOWN_RESPONSE;
- AUTH_REQUIRED;
- OUTCOME_UNCERTAIN.

A first no-data response is confirmed only by a later invocation, because one task is sent once per
invocation. The confirmations must be distinct archived files (ADR-0007 rule). An OK response after an
empty one gives CONFLICTING_RESPONSES, which needs operator review.

## D4. Phase A is sized for the new M3 checkpoint: 37, not 35
The brief's 31 planned requests assume the Tamil Nadu and Rajasthan district lists are already
verified, but they are verified only in the M2 sample checkpoint. The M3 registry must rest on
evidence in its own ledger, so all 32 district lists are requested again:
- planned: 1 + 32 = 33;
- retries: max(3, ceil(3.3)) = 4;
- cap: 37.

`plan_m3.py` reports both figures. The draft record `M3-A-0001` (DRAFT, not ACTIVE) uses 37, with a
per-run limit of 20. Choosing the cap is the user's decision.

**Alternative rejected:** importing the sample's district rows into the M3 checkpoint. Their evidence
attempt UIDs point into another ledger, and `verify` would reject them.

## D5. Last complete month in IST, from a supplied clock; explicit future ends are refused
`m3_time.last_complete_month(now)`:
- requires an aware datetime;
- converts it to IST (UTC+05:30, no DST);
- returns the previous calendar month;
- handles month, year and leap boundaries.

`collection_end` refuses any explicit end after that month instead of clamping it. Tests check it
against `m3_planning.planning_end` for every day from 2019-12-25 to 2030-01-09.

## D6. Revisit rounds have their own identity, storage and limits
- **Storage.** R00 is the base collection. R01..R99 each have their own checkpoint
  (`groundwater_revisit_R<NN>.sqlite`) and raw folder (`revisit/R<NN>/`). Nothing earlier is reset.
- **When a round starts.** `next_round` refuses in these cases:
  - non-contiguous rounds;
  - an open round;
  - the round cap (24) has been reached;
  - orphan storage.

  Windows are skipped after 3 revisits, within 7 days of the last one, or once revisited after the
  late-arrival lag (final). It returns NOTHING_DUE rather than an empty round.
- **Comparison.** `compare` keys observations by (station, time, datatype) and keeps every
  provenance. It classifies each key as SINGLE, DUPLICATE, LATE_ARRIVAL or CONFLICT, and flags
  ABSENT_IN_LATER_ROUND. Conflicts are excluded from the merged view and stay visible.

## D7. Disk space is checked component by component, before any request
`m3_preflight` sums these components:
- responses;
- sidecars;
- file-allocation overhead;
- checkpoint growth with journal headroom;
- audit output;
- a safety margin.

A 5 GiB drive reserve is added, and shared drives are charged once. When any per-request size is an
assumption, the estimate is UNCERTAIN: proceeding needs an operator approval reference, and the upper
bound (×3) must fit. Insufficient space always blocks. The gate requires PROCEED or
PROCEED_WITH_OPERATOR_APPROVAL.

## D8. The M3 write allowance is defined as data; the shared verifier change is only proposed
`m3_paths` allows exactly:
- the collection raw and processed folders, with fixed suffixes;
- two-digit revisit folders;
- the exact checkpoint names;
- `data/audit/m3/`.

Each of these is allowed only once M3 has started. Traversal, case variants, look-alikes, legacy
folders and the M2 sample areas are refused. The `verify_m0` patch and its negative tests are
documented (`M3_verify_m0_path_allowance_proposal.md`), not applied. A test proves the current
verifier still forbids every M3 path.

## D9. The manifest carries provenance, never claims
These row fields were added:
- `request_id`, `revisit_round` and `state_codes`;
- `district_source_names` (original spellings per ID);
- `acquisition_modes_observed` (read from checksum-verified archived pages; `null` when not
  collected);
- `page_requirement`, `recovery_eligible` and `unresolved_reasons`;
- `attempt_uids` and `archived_provenance` (only rows in the ledger);
- `budget_reference` (`NO_ACTIVE_AUTHORIZATION` today).

Tests confirm the manifest is byte-identical across builds. They also check that unregistered windows
claim no attempt, receipt, record or mode.

## D10. Tests cannot touch the real data tree
Groups Q, S and T snapshot `data/` before they run and fail if anything changes or `data/audit/m3`
appears. This is the regression guard for the earlier accidental `data/audit/m3/plan` write.

**Addendum (2026-12-03).** Dry-run output must go under `docs/architecture/m3_planning/`, never
`logs/`. `verify_m0` allows only `.log` and `.txt` there, and a dry-run copy left in
`logs/m3_offline/dry_run_check/` made the M0 and M1 verifiers fail. That copy was relocated, byte for
byte, to `dry_run_rev2/`; no allowance was widened. See the M3 handoff §11.B.

## Consequences
- Live M3 work needs, in order:
  1. M2 COMPLETED;
  2. the M2 integration (IR-1..IR-5);
  3. the verify_m0 allowance;
  4. the user starting M3;
  5. an ACTIVE authorization record;
  6. a passing preflight;
  7. a reviewed flip of `M2_GATE_INTEGRATION`.
- Phase B is recomputed from Phase A evidence: one agency list per district ID listed in the M3
  checkpoint, including the 106 Tamil Nadu and Rajasthan IDs again.
