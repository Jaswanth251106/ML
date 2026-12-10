# ADR-0007 — M3 offline planning: manifest, coverage, budget phases and revisit rounds

- **Status:** Proposed by the implementing agent (Claude Code); subject to independent Codex review
  and user decisions. M3 remains **NOT STARTED**.
- **Date:** 2026-12-02.
- **Context:** the user authorized "M3 offline preparation only" with no live request. M2 Revision 4 is
  not accepted: Codex's re-verification returned FAIL with two HIGH findings. The registry is
  INCOMPLETE: district lists for 2 of 32 states, agency lists for 3 of 106 district IDs.
- **Scope:** planning code (`level1_groundwater/src/m3_planning.py`, `level1_groundwater/plan_m3.py`),
  tests (group Q) and documents (`docs/architecture/m3_planning/`). No M2 module was changed.

## D1. The manifest is the window table
Manifest rows are produced by the M2 planner functions, so their IDs are the window IDs `cmd_plan`
registers (tested). There is no second identity scheme and no new table. The manifest file is a
reproducible snapshot plus a `scope_id` (SHA-256 of the sorted IDs) for the job-scope record.

## D2. Mode is not a request dimension
The data API has no acquisition-mode parameter. Mode is observed per record and reported as observed
availability. "No manual record" is never reported as "source-confirmed empty".

## D3. Bulk collection ends at the last complete month; the current period goes to revisit rounds
`planning_end(today, "LAST_COMPLETE_MONTH")`. Late arrivals are collected by revisit rounds: separate
profiles, checkpoints and archives, scheduled by `revisit_schedule` and compared offline by identity.
- Chosen over a schema change, because it leaves the M2 collector, schema and validator untouched
  while M2 is under review.
- Cost: an extra profile per round and a comparison tool (PL-6).

## D4. Discovery tasks have durable identities and ledger-derived status
`task_id = sha256("discovery|kind|canonical payload")[:24]`. Status comes only from the attempt
ledger:
- VERIFIED;
- SOURCE_EMPTY_CONFIRMED or SOURCE_EMPTY_UNCONFIRMED;
- CONFLICTING_RESPONSES or INCONSISTENT;
- UNCERTAIN, FAILED or UNCHECKED.

Rules:
- Agency lists are requested per district ID. The source has two ID schemes, and the two IDs of one
  district can list different agencies.
- An empty agency list needs two independent no-data responses before it is relied on.
- Tasks that cannot yet be enumerated are reported as UNKNOWN, never invented.

## D5. One coverage vocabulary and a claim guard
- **Vocabulary:** COLLECTED, SOURCE_CONFIRMED_EMPTY, PENDING, FAILED, NEEDS_REVIEW, NOT_PLANNED,
  CONFLICT, UNRESOLVED_SPELLING and UNKNOWN, plus a provisional flag.
- **Guard:** `completeness_claim` returns `NO_NATIONWIDE_CLAIM` with reasons unless everything listed
  by the source is discovered and verified. Even then it says only
  `COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY[_PROVISIONAL]`.

## D6. Budgets are phased, cumulative per checkpoint, and the sample budget is closed
Live work is split into phases:

| Phase | Work | Cap |
|---|---|---|
| A | district lists | 35 |
| B | agency lists | recomputed after A |
| C | availability probes | recomputed after B |
| D | bulk collection | per batch |

Each phase is authorized separately. The authorized total becomes the `collection` profile's
cumulative `request_budget` (PL-2), enforced by the durable ledger. `budget_ledger_status` refuses any
authorization naming the M2 sample checkpoint.

## D7. Planning is read-only and writes outside `data/` until M3 starts
- **Read-only checkpoint access:** checkpoints are opened with SQLite `mode=ro&immutable=1` (no lock,
  journal or write), and the dry run checks the checkpoint SHA-256 before and after.
- **Output location:** `plan_m3.py` refuses any output folder under `data/`, outside the project or
  in a legacy folder. `verify_m0.py` forbids M3 data paths until M3 starts; extending it is PL-5.

## Consequences
- Group Q adds 26 tests to the collector suite. This work changed no M2 module and no M2 test.
- Pre-live corrections PL-1 to PL-8 must be done, reviewed and authorized before any request.
