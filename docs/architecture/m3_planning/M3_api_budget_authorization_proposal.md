# M3 API Request-Budget Authorization Proposal (bounded live discovery)

- **Status:** PROPOSAL ONLY. **Nothing here is authorized, and no request has been made.**
- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex. **Decision:** the user.
- **Budget state today:** the M2 sample budget is **30/30 used and closed**. The M3 collection
  checkpoint does not exist. **0 requests are authorized for M3.**

## 1. Preconditions (all must hold before phase A)
1. **M2 COMPLETED after Codex verification.** Codex re-verified Revision 4 and returned
   **M2 FAIL — CORRECTIONS REQUIRED** (`docs/milestone_reports/M2_verification_report.md`, "Revision 4
   independent re-verification"), with two HIGH blocking findings. These have not been corrected; this
   task authorizes M3 planning only.
   - **Legacy validation chosen from mutable data.** `evidence.py:287` uses the mutable
     `runs.code_version` to select the legacy empty-evidence rules.
   - **Advertised record count reduced to a page count.** `evidence.py:164` keeps a historical page
     floor, not the archived advertised record count, so a 20-record requirement could be satisfied
     by 11 records after invalidation and re-fetch.
2. **User authorization of M3 and of the numbered phase.** M3 must be set IN PROGRESS by the user in
   `config/project.json` and `MILESTONES.md`.
3. **Pre-live corrections PL-2 to PL-8 done and reviewed** (`docs/handoffs/M3_implementation_report.md`
   §7). Most important for budget safety: **PL-2**.
   - Today `profiles.collection.request_budget` is `null`, and `collector._client` lets a `collection`
     run without `--max-requests` reserve attempts with **no ledger limit**.
   - PL-2 makes the `collection` profile refuse to run without a cumulative budget.
   - The cumulative budget is set to the total the user has authorized, so the durable ledger enforces
     it across every invocation.

## 2. Why live discovery is needed
- **Geography.** Nationwide collection needs the district lists of the 30 states not yet listed and
  the agency list of every district ID.
- **No local substitute.** The only other registry is the legacy pilot snapshot. It is in the
  Recycle Bin, LEGACY_UNVERIFIED, and must not be used.
- **No guessing.** District names and agencies cannot be guessed: the data API needs the source's
  exact spellings.

## 3. Phases, purposes and caps
Caps are computed by `m3_planning.discovery_budget` from the ledger (dry run 2026-12-02). Each cap is
the base count plus a retry allowance: the larger of 3 and 10% of the base. Retries, confirmations and
uncertain attempts are all charged to the same ledger.

| Phase | Request category and exact purpose | Base | Allowance | **Proposed cap** | Authorize when |
|---|---|---|---|---|---|
| **A** | 1 × `/masterState/StateList`: refresh the 32-entry list; 30 × `/masterDistrict/getDistrictbyState`: one per state code without a verified district list | 31 | 4 retries | **35** | now (decision requested) |
| **B** | 1 × `/masterAgency/AgencyListInAnyCase` per district ID without a verified list (103 known now, plus the districts phase A finds); 1 confirmation per no-data agency list | 103 + phase-A districts | 20% for empty confirmations + 10% retries | **recomputed after A** (cap 137 for the 103 known today) | after phase A's report |
| **C** (optional) | historical availability probes: 2 monthly windows (`2020-01` and the last complete month) per (state, agency) pair, full pagination | 2 × pairs windows | — | **2 × pairs × 8** requests | after phase B's report |
| **D** | bulk collection, state batches | manifest windows | — | computed from the manifest and phase C | separately, per batch |

Phase B scenario, for orientation only: if the 30 undiscovered states had the sample's average of 53
district IDs per state, phase B would need about 1,700 agency-list requests in total. The real figure
is known only after phase A. **Phase A is the only budget requested now.**

## 4. Rate-limit protections (existing M2 behaviour, offline-tested)
- **Request rate:** 0.5 requests per second, with jitter.
- **Single writer and single process:** one OS file lock per checkpoint, and no parallel requests.
- **`Retry-After`:** honoured in full.
  - The deadline is persisted source-wide and survives restarts.
  - A wait longer than `max_inline_retry_wait_sec` (120 s) stops the run as `DEFERRED_RETRY_AFTER`
    instead of waiting.
- **Backoff:** exponential, base 2 s, capped at 90 s, at most 3 retries per request and 4 per window.
- **Circuit breaker:** 6 consecutive failures cause a 120 s cooldown.
- **Rate limits are never data:** HTTP 429/503 and application-level 429/503 are TRANSIENT, never
  data and never empty.
- **Redirects are not followed:** they are classified `REDIRECT` and need operator review.

## 5. Stop conditions (any one ends the phase; remaining tasks stay UNCHECKED)
Automatic in the existing M2 code:
- The phase cap is reached (`BudgetExhausted`).
- `AUTH` (401/403), `REDIRECT`, `SCHEMA_ERROR` or `UNKNOWN` on a master endpoint (`DiscoveryError`
  makes the run `FAILED`).
- Any `Retry-After` beyond the inline limit, or an operator retry block.
- A district list returns the no-data envelope (`DiscoveryError`). A state is never assumed to have
  no districts.
- Any checkpoint, archive or disk write failure (`FATAL_LOCAL_ERROR`).

Operator rules, applied between invocations:
- The circuit breaker opens twice in one phase.
- `verify` FAIL after the phase. No further phase is proposed until it is resolved.

## 6. Expected outputs per phase
- Ledger rows and archived bodies and sidecars for every attempt.
- `geo_*` rows with `evidence_attempt_uid`.
- A phase report containing:
  - requests used against the cap;
  - task status counts before and after;
  - every non-VERIFIED task with its reason;
  - case-variant and shared-name groups;
  - padded spellings;
  - the new `plan_m3.py` dry-run output;
  - the recomputed cap for the next phase.

## 7. How the budget is recorded
- **Ledger:** each authorization is appended to a phase record in the handoff, with phase, checkpoint,
  authorized requests, who authorized it and the date. The format is the one
  `m3_planning.budget_ledger_status` reads.
- **Enforcement:** `profiles.collection.request_budget` is set to the cumulative authorized total
  (PL-2). The durable ledger (`attempts`) refuses the reservation that would exceed it. Each
  invocation also gets `--max-requests` no larger than the phase remainder.
- **Count:** used = rows in the M3 checkpoint's `attempts` table. This includes discovery, retries,
  confirmations, uncertain and recovered attempts. Nothing is refunded.
- **The sample budget is closed.**
  - An authorization naming the M2 sample checkpoint is refused by `budget_ledger_status`.
  - The sample ledger stays at 30/30.
  - A new M3 checkpoint starts at 0 used and has nothing to spend until an authorization is recorded.
- **Reporting:** after every invocation, `status` reports requests used and the budget.

## 8. Decision requested from the user
1. Whether to authorize **phase A: at most 35 India-WRIS requests**. It would only run after M2 passes
   independent verification and PL-2, PL-3 and PL-5 are in place.
2. Acknowledgement that phases B, C and D each need their own later authorization, with caps computed
   from the evidence of the previous phase.
