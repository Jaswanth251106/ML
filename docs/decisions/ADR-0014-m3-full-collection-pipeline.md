# ADR-0014 — M3 full collection pipeline: collector integration, data phases C/D, damaged-window recovery

- **Status:** Proposed by the implementing agent (Claude Code), 2026-12-03. Subject to independent
  verification by a separate Claude Code session (ADR-0013) and the user's authorization.
  M2 stays **REVIEW PENDING**; M3 stays **NOT STARTED**; live execution stays **disabled**
  (`m3_gate.M2_GATE_INTEGRATION = False`).
- **Extends:** ADR-0009 (pre-collection safeguards), ADR-0011 (M2 Revision 7 evidence contract),
  ADR-0012 (M3 operator command and gate). **Supersedes:** the "not applied" status of
  `docs/architecture/m3_planning/M3_collector_integration_patch.md`.
- **New dependencies:** none.

## D1. Collector integration applied (IR-1 to IR-3), stricter than the prepared patch
`level1_groundwater/src/collector.py` (base `c4002fa0…c69c`, unchanged by Revision 7, so the patch
anchors held):

| Point | Prepared patch | Applied |
|---|---|---|
| Which profiles | `name == "collection"` | `is_m3_profile`: `collection` **or** any profile with `requires_m3_authorization` (revisit rounds included) |
| `_client` for M3 | decision allowed with positive budgets | `m3_decision_problems`: a real `m3_gate.GateDecision`, allowed, phase C/D, positive budgets, a run tag, **the same checkpoint**, and `scope_hash(authorized_window_ids) == scope_id` |
| `_client` for other profiles | budget required unless `collection` | a positive **cumulative** `request_budget` is required; a per-invocation `--max-requests` alone is no longer enough |
| `cmd_collect` | refuse without decision | refuse before the checkpoint is opened unless the decision is valid **and** the run selects only authorized window IDs; the run is tagged with the decision's run tag (spending attribution) |
| `cmd_discover` | refuse `collection` | refuse every M3 profile (IR-2: only `m3_collect.py discover`) |
| `cmd_plan` | IST date policy for `collection` | the same for every M3 profile (refuse, never clamp) |
| `_gate` | reads `config/project.json` | may read the same project status the M3 gate evaluated (`Context.project_status`) |

The old route `collect_groundwater.py start|resume|discover --profile collection --authorize-m3` with
M3 IN PROGRESS is now refused with zero requests (it previously ran with no cumulative budget). One
M2 test asserted that unbounded run completed (`test_g … test_collection_profile_refused_without_m3`,
last two lines); it now asserts the refusal. That is the only changed M2 assertion.

`M2_GATE_INTEGRATION` stays False. Its reason text now says live execution waits for independent
verification of this integration and the user's reviewed enablement.

## D2. Data scopes and their authorization
A data authorization (phase C or D) names `scope.scope_id` and `scope.manifest`, the specification
from which `m3_data.build_scope` rebuilds the scope at every invocation:
- `REGISTRY`: rows of `m3_planning.build_manifest` over the **verified** registry, from explicit
  resolved dates (2020-01-01 at the earliest, through the last complete IST month at the latest;
  refused, never clamped), optionally narrowed by exact source state names or district IDs. Phase C
  adds `probe_months`.
- `WINDOW_LIST`: explicit window keys for revisit rounds and recovery recollection, only in rounds
  R01..R99, citing the sha256 of the round spec or of the recovery decisions.

`scope_id = sha256(sorted window IDs)` (`m3_gate.scope_hash`, identical to the manifest's). The gate
compares it with the record. `m3_collect` attaches the window IDs to the decision, and the collector
re-checks the hash and refuses any other window. A grown registry, another end date or another state
list therefore needs a new authorization. Windows must be registered first by `m3_collect.py plan`,
a local write that sends nothing. Each window is rebuilt with `make_window` and must reproduce its
manifest ID exactly.

## D3. Phase C availability probes
Probes are ordinary manifest windows: January of each year (configurable) plus each request's last
month. Their evidence therefore counts for Phase D and is never requested twice. Availability comes
only from archived evidence (`m3_data.availability`):
- `AVAILABLE`: a VERIFIED_COMPLETE probe with records.
- `NO_DATA_IN_PROBED_WINDOWS`: every probe VERIFIED_EMPTY, with the M2 independent confirmation. This
  says nothing about unprobed months.
- `UNRESOLVED_SOURCE_ERRORS` / `NOT_YET_DETERMINED`: a failure is never read as "no data".

Time span, months with records, acquisition modes, units and stations are read verbatim from
checksum-verified VALID pages. No request parameter selects manual or telemetric data, because the
API contract has none.

## D4. Phase D collection
`m3_collect.py collect` runs the gate, the disk preflight and the scope check. It then calls the
unchanged M2 executor through `collector.cmd_collect` with the decision. All Revision 7 rules apply:
- reservation before sending;
- budget charged for retries;
- UNCERTAIN after a crash;
- final evidence gate;
- identity, request and ownership conflicts that survive requeue.

Resume is the same command; verified windows are never re-requested. Exports stay M2's verify-gated
`cmd_audit`, with separate manual, telemetric and unclassified tables and full provenance, plus
`dataset_metadata.json`. The coverage audit (`m3_data.coverage_audit`) reports geographic, temporal,
mode and failure coverage. It claims at most `COMPLETE_FOR_DISCOVERED_SOURCE_REGISTRY_ONLY`, and
`NO_NATIONWIDE_CLAIM` while anything is unresolved, including reference states or UTs absent from
the source list.

## D5. Damaged-window recovery
Revision 7 leaves conflicting windows in REVIEW_REQUIRED. `m3_recovery` adds the safe path:
1. **Diagnose.** A read-only bundle: row, pages, attempts, errors, validator findings, constraints,
   and hashes of the window's archive files. The checkpoint hash is checked before and after.
2. **Decide.** An operator decision, appended to a hash-chained JSONL log. The only actions are
   `RECOLLECT_IN_ROUND` (R01..R99) and `KEEP_UNRESOLVED`. Only REVIEW_REQUIRED, FAILED or BLOCKED
   windows qualify. No action changes a status or evidence.
3. **Recollect.** A `WINDOW_LIST` scope in the round's own checkpoint and raw folder, under a new
   phase D authorization.

The original window stays unresolved and its evidence untouched. Merging round results with the base
round is `m3_revisit.compare`; no automatic merge into certified exports was added.

## D6. Reports, sizes and disk
- **Run reports.** Every data invocation writes `phase_<C|D>_<auth>_run<NNNNNN>.json/.md`. The report
  contains:
  - run, authorization and scope;
  - dates;
  - requests sent, retries and uncertain attempts, reconciled with the ledger;
  - remaining budget;
  - window outcomes and source errors;
  - observations retrieved and verified;
  - geography not in scope;
  - storage;
  - stop reason;
  - evidence hashes.

  A missing report blocks the next invocation of that authorization; it is regenerated with
  `data-report`.
- **Disk preflight.** It uses operator values, else **measured** sizes from the checkpoint (at least
  20 data responses; p95, and at least 1.5 × the mean), else an ASSUMED 1 MiB per response. ASSUMED
  sizes need an approval reference. No nationwide storage figure is asserted.

## Consequences and risks
- Live data collection cannot start without, in order: independent verification; a reviewed flag
  change; M2 COMPLETED; M3 IN PROGRESS; an ACTIVE scope-bound record; a passing preflight.
- A REGISTRY scope changes whenever discovery adds agencies, so a long phase D should be authorized
  per state or district batch.
- `--requeue-failed` (M2 behaviour) requeues FAILED and REVIEW_REQUIRED windows in the whole
  checkpoint, but only scope windows run. Revision 7 conflicts stay blocked before any request.
- Throughput and storage at nationwide scale are unmeasured. The structural check on every resume and
  the per-window evidence checks must be timed in phase C before large phase D batches.
- Revisit rounds and recovery rounds share the round namespace R01..R99. An operator must not reuse
  a round number for two purposes; `next_round` refuses existing round storage.
