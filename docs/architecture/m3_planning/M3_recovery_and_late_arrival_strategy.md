# M3 Recovery and Late-Arrival Strategy

- **Status:** PROPOSED (offline). M3 **NOT STARTED**.
- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex.

## 1. Recovery (existing M2 mechanisms; offline-tested in groups D, E, H–P)
| Failure | Mechanism | Outcome |
|---|---|---|
| Crash or kill during a request | the attempt is reserved and committed before sending; at startup `recover_ledger` rebuilds the outcome from the archived sidecar (`RECOVERED_*`) or marks it `UNCERTAIN` | stays charged; never refunded; an uncertain attempt gets a 900 s cooldown |
| Crash during a window | `IN_PROGRESS` → recovered at startup; VALID receipts are reused; missing pages are fetched | no double counting of pages |
| 429/503 or `Retry-After` | deadline persisted source-wide; honoured in full; long waits stop the run (`DEFERRED_RETRY_AFTER`) | restart before the deadline sends nothing |
| Repeated transient errors | backoff, per-window retry limit, circuit breaker → `RETRY_PENDING` or `FAILED` with a reason | never VERIFIED_EMPTY |
| Contradictory pagination or empty evidence | `REVIEW_REQUIRED` | operator; `--requeue-failed` re-fetches only invalid pages |
| Broken archive (missing or changed file) | `--revalidate` deep check → `REVIEW_REQUIRED`, page invalidated, `ARCHIVE_*` error | re-fetch only on requeue |
| Split interrupted | atomic split; `repair_splits` at startup | children tile the parent or the parent goes to review |
| Disk or checkpoint write failure | `FATAL_LOCAL_ERROR`; run stops | the attempt stays charged |
| Discovery task failure | task status FAILED, UNCERTAIN or CONFLICTING (`discovery_tasks`) | retried only in a later authorized phase (PL-3 driver) |

**Known limitations, recorded and not hidden:**
- An uncertain attempt's real server-side deadline cannot be reconstructed (Codex item 2).
- The two HIGH M2 findings from Codex's Revision 4 re-verification must be corrected before M3 relies
  on deep verification (PL-1).

## 2. Window completion semantics
A window is `VERIFIED_COMPLETE` only when its pages are contiguous, non-repeating, end with a short
page and reach every page any archived response advertised. It is `VERIFIED_EMPTY` only with
independently confirmed no-data envelopes whose metadata say "no records". Everything else is PENDING,
RETRY_PENDING, PARTIAL, FAILED, REVIEW_REQUIRED or BLOCKED.

Verification describes what the source held **at collection time**. It does not mean the period is
final.

## 3. Late-arriving observations
**Facts.**
- Source data can be added after a period ends; telemetry back-fills and manual campaign entries are
  examples.
- M2 marks a verified window *provisional* while it was completed less than
  `late_arrival_revisit_days` (90) after its last day (`provisional_windows`).
- A verified window can never be requested again in the same checkpoint. Its window ID is unique,
  and `plan` removes days that are already planned.

**Strategy: revisit rounds** (no schema change, M2 collector unchanged).
1. **The bulk plan ends at the last complete month** (`LAST_COMPLETE_MONTH`), so bulk windows are
   never open-ended.
2. **A revisit round is its own job** with its own profile, checkpoint and archive (PL-6):
   - profile `revisit_<YYYYMM>`;
   - checkpoint `data/checkpoints/groundwater_revisit_<YYYYMM>.sqlite`;
   - archive `data/raw/groundwater/revisit_<YYYYMM>/`.

   Its scope comes from `m3_planning.revisit_schedule` on the main checkpoint:

   | Class | Rule | Action |
   |---|---|---|
   | `CURRENT_PERIOD` | open-ended, or later than the last complete month | revisit in every round until it ages out |
   | `WAITING` | completed less than 90 days after its end, and 90 days have not passed yet | not yet |
   | `DUE_FINAL_REVISIT` | completed less than 90 days after its end, and 90 days have now passed | one final revisit |
   | `FINAL` | completed at least 90 days after its end | never revisited automatically |

3. **Rounds run sequentially.** A round starts only after the bulk batch for its scope has finished
   (no overlapping downloads). Its budget is authorized like any phase: one request per window minimum,
   computed from the schedule.
4. **Rounds are compared offline** (tool to be written with PL-6):
   - Observations are matched by identity key (agency, station code, mode, datatype, `dataTime`) and
     fingerprint.
   - New records are **added** as later-arriving observations with their round recorded.
   - Records that disappeared are **reported**, never deleted.
   - Records whose value changed are **identity conflicts**: both values kept, flagged, never
     overwritten.
5. **A period becomes final** when its window, or its latest revisit, was completed at least 90 days
   after the period end and the comparison found no unresolved conflict. Coverage reports mark
   provisional days until then.
6. **Nothing is re-requested automatically.** Every round is planned, reviewed and authorized.

**Why separate checkpoints rather than a schema change.** They keep the M2 collector, schema and
evidence validator unchanged, which matters while M2 is still under review. Every round has its own
immutable evidence chain. The cost is an extra profile per round and an offline comparison step.

## 4. Re-checking recent periods (cadence proposal)
- **Monthly round:** the newly completed month and every `CURRENT_PERIOD` or `DUE_FINAL_REVISIT`
  window.
- **Steady-state cost:** about two monthly windows per request triple per round. This is the new
  month plus one final revisit 3 months later, until the 90-day lag closes.
- **Lag check:** the 90-day lag is a policy default (`late_arrival_revisit_days`). Revisit rounds
  measure the real arrival delay. If rounds show arrivals later than 90 days, the lag is raised by a
  recorded config change.
