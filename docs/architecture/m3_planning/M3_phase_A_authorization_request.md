# M3 Phase A — authorization request (bounded live discovery: state list + district lists)

- **Status:** REQUEST FOR A USER DECISION. **Nothing is authorized. No request has been made. No
  active authorization exists.** The machine-readable draft
  (`M3_phase_A_authorization_draft.json`, record `M3-A-0001`) has status **DRAFT**, and the gate refuses
  it (group S test `test_the_phase_a_draft_record_is_not_active_and_is_refused`).
- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex. **Decision:** the user.
- **Supersedes:** the Phase A row of `M3_api_budget_authorization_proposal.md` (35 requests).

## 1. Purpose
Phase A builds the M3 registry's geography from the source itself. It covers:
- the state list;
- one district list per source state code.

The registry is built in the **new M3 collection checkpoint**, with every response archived in M3's
own ledger. This is what Phase B (agency lists per district ID) needs. Without it, nationwide
discovery cannot be enumerated.

Phase A does not request:
- agency lists;
- data;
- anything for the M2 sample.

## 2. Request count (re-checked)
| Item | Brief figure | Re-checked figure |
|---|---|---|
| State list | 1 | 1 |
| District lists | 30 | **32** |
| Planned requests | 31 | **33** |
| Retry allowance: max(3, ceil(10 % of planned)) | 4 | 4 |
| **Cap** | 35 | **37** |

**Why the figures differ.** The brief's 30 district lists exclude Tamil Nadu (22) and Rajasthan
(20), whose lists are already verified. They are verified only in the M2 sample checkpoint
(`data/checkpoints/groundwater_m2_sample.sqlite`). That checkpoint is closed and must not be reused.
M3 collects into a **new** checkpoint (`data/checkpoints/groundwater.sqlite`), and its registry must
rest on evidence archived with its own ledger. `verify` checks every `geo_*` row's
`evidence_attempt_uid` against that checkpoint's attempts.

Copying the sample's rows across would break that evidence chain, so all 32 district lists are
requested again. The 35 figure is reproduced exactly when the sample registry is the reference
(`dry_run_summary.json` → `phase_A_requirement.in_this_checkpoint`). The new-checkpoint figure is
`phase_A_requirement.in_a_new_m3_checkpoint`.

**Recommendation:** authorize **37**.
- **If the user keeps 35:** the plan still fits (33 planned), but the retry allowance shrinks to 2,
  below the policy minimum of 3. Phase A may then stop with district lists still unverified.
- **Effect of a lower cap:** a smaller cap never lets more requests through; the gate and the ledger
  enforce whatever number is recorded.

## 3. Endpoints and scope
| Endpoint (POST, host `indiawris.gov.in`) | Ledger kind | Requests planned |
|---|---|---|
| `/masterState/StateList` | `master_states` | 1 |
| `/masterDistrict/getDistrictbyState` | `master_districts` | 32 (one per state code below) |

**Scope** is exactly 33 task IDs: the `task_ids` of the draft record. They are computed by
`m3_discovery.scope_task_ids` from the 32 state codes in the state list archived by the M2 sample:

`01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 17 18 19 20 22 23 24 25 26 27 28 29 41 42 43 45 47`

**Other state codes are out of scope.** If the refreshed state list contains a code not in this list,
its district list is **outside the scope**. The driver reports it as `out_of_scope_deferred` and does
not send it; it needs a new authorization. Codes missing from the refreshed list are simply not
requested.

The source does not list these states and UTs:
- Mizoram, Sikkim, Ladakh and Lakshadweep;
- Andaman and Nicobar Islands and Dadra and Nagar Haveli and Daman and Diu, which appear only under
  unverified possible correspondences (`Andaman & Nicobar`, `Dadra & Nagar Haveli`).

They stay **UNRESOLVED** and are reported (`reference_coverage`). Phase A does not guess payloads for
them.

## 4. Limits
- **Authorization cap:** 37 requests (`max_requests`), charged by the durable ledger. Every reserved
  attempt counts, including:
  - client retries;
  - uncertain or recovered attempts;
  - the state list.

  Nothing is refunded.
- **Per-run limit:** 20 (`per_run_limit`).
  - The first invocation can send the state list and up to 19 district lists.
  - The operator reviews the run report before the second invocation.
- **Checkpoint ceiling:** the sum of ACTIVE authorizations for `data/checkpoints/groundwater.sqlite`,
  37 after Phase A. Attempts from untagged runs (e.g. an M2 CLI run) count against it too.
- **Rate:** 0.5 requests/s with jitter, one process, one writer lock.

## 5. Retry restrictions
- **In-request retries (M2 client):**
  - transient failures (408/425/429/5xx/network) are retried at most 3 times, with exponential backoff
    capped at 90 s;
  - `Retry-After` is honoured, and a wait over 120 s defers the run;
  - the circuit breaker opens after 6 consecutive failures.
- **Across invocations (M3 driver):**
  - each task is sent at most once per invocation;
  - a task that fails in 3 invocations becomes `RETRIES_EXHAUSTED` (operator review);
  - an uncertain attempt left by a crash gets the 900 s cooldown before any further request.
- **Never retried automatically:**
  - `SOURCE_UNAVAILABLE_COMBINATION` (HTTP 404/410 or application 404);
  - `UNKNOWN_RESPONSE` (UNKNOWN/SCHEMA_ERROR/REDIRECT);
  - `AUTH_REQUIRED`;
  - `CONFLICTING_RESPONSES`;
  - `INCONSISTENT`.
- **No-data district lists.** A district list that returns the no-data envelope is recorded
  `FIRST_EMPTY_RESPONSE`. Only a second no-data response from a later invocation, archived as a
  distinct file, confirms it.
  - A confirmed empty district list appears in coverage as `SOURCE_LISTS_NO_DISTRICTS`, and it still
    blocks any nationwide claim.
  - No state is assumed to have no districts on one response.

## 6. Stop conditions (any one ends the invocation; unfinished tasks stay queued)
- **Automatic:**
  - the cap or per-run limit is reached (`BUDGET_EXHAUSTED`);
  - `RATE_LIMITED`, `UNKNOWN_RESPONSE` or `AUTH_REQUIRED` on any task;
  - a `Retry-After` beyond 120 s, or an operator retry block;
  - the circuit breaker opens;
  - any checkpoint, archive or disk write failure (`FATAL_LOCAL_ERROR`);
  - an interruption: the run is recorded INTERRUPTED and recovery runs first next time.
- **Operator:**
  - stop the phase if the circuit breaker opens twice;
  - stop if `verify` fails after an invocation;
  - stop if the refreshed state list differs from the 32 codes above (registry drift). Report the
    drift, and do not extend the scope.

## 7. Evidence preservation
- **Raw responses.** Every attempt's response body and `.meta.json` sidecar is archived immutably
  under `data/raw/groundwater/collection/`.
- **Ledger and registry rows.** These are written to `data/checkpoints/groundwater.sqlite`:
  - the ledger row: classification, HTTP and application status, archive checksum;
  - registry rows with `evidence_attempt_uid`.
- **Run attribution.** Runs are tagged `m3-A:M3-A-0001`. The run arguments record the authorization
  ID, the record hash, the invocation ceiling and the checkpoint ceiling.
- **Phase report.** After the phase, a report goes under `data/audit/m3/`, which is allowed once M3
  has started. It contains:
  - requests used against the cap;
  - task outcomes before and after, with every non-VERIFIED task and its reason;
  - out-of-scope deferrals;
  - registry drift;
  - shared-name and padded-name groups;
  - a new `plan_m3.py` dry run;
  - the recomputed Phase B cap.
- **Nothing is deleted or reset.** The M2 sample checkpoint and archive are never touched.

## 8. Exact start conditions (all required; checked by `m3_gate.evaluate`)
1. **M2 COMPLETED** after independent Codex verification. It is REVIEW PENDING today.
2. **M2 integration applied and verified:** IR-1 to IR-5 of `M3_m2_integration_requirements.md`.
   Then `M2_GATE_INTEGRATION = True` in a reviewed change.
3. **M3 started.** The user sets M3 **IN PROGRESS** in `config/project.json` and `MILESTONES.md`.
4. **verify_m0 M3 allowance** applied and reviewed (`M3_verify_m0_path_allowance_proposal.md`).
5. **Authorization made ACTIVE by the user.** The user appends the record to
   `config/m3_authorizations.json` (schema `aquaviz-m3-authorizations-1`) with:
   - `status: ACTIVE`;
   - `authorized_by`;
   - `authorized_date`;
   - the cap the user chooses (37 recommended);
   - a recomputed `record_sha256`.

   The ID must be unique in the register.
6. **Disk preflight** returns PROCEED, or PROCEED_WITH_OPERATOR_APPROVAL with a recorded approval
   reference. The response size per request is an assumption until measured.
7. **Invocation limit.** The invocation passes `--max-requests` ≤ min(per-run limit, requests left).

## 9. Later phases
Phases B (agency lists), C (historical availability probes) and D (bulk collection) are **not**
requested here. Each needs its own authorization record. Its cap is computed from the archived
evidence of the previous phase:
- **Phase B:** one agency list per district ID that Phase A lists, plus an empty-confirmation and retry
  allowance (`m3_planning.discovery_budget`). The sample's 106 Tamil Nadu and Rajasthan IDs are
  requested again in the M3 checkpoint, for the same evidence reason as in §2.
- **Phases C and D:** sized from the Phase B registry and the manifest (`scope_id`).
