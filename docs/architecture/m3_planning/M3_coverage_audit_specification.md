# M3 Coverage Audit Specification

- **Status:** PROPOSED (offline). M3 **NOT STARTED**.
- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex.
- **Output location:** `data/audit/m3/` after M3 starts. Before that, planning outputs go to
  `docs/architecture/m3_planning/dry_run/`.
- **Builders:**
  - the existing M2 `audit` command (verify → normalise → export tables → year-wise coverage);
  - the NEW planning functions in `m3_planning.py` (discovery tasks, coverage matrix, claim guard,
    revisit schedule).

  The M3 audit tables marked NEW below are specified here and built when M3 starts.

## 1. Two different questions, never mixed
| Question | Measured by | Words used |
|---|---|---|
| **Observed coverage:** what did we receive, with what evidence? | windows, receipts, archived bodies, parsed records | COLLECTED, SOURCE_CONFIRMED_EMPTY, records, stations, modes observed |
| **Source completeness:** does the source hold more than we have? | not measurable from responses alone | UNKNOWN unless discovery and verified windows cover it; even then limited to what the source lists |

A month with records is *collected*, not *complete*: late arrivals are possible until a final
revisit. A source-confirmed empty window means the source answered "no data" twice for that request,
not that no station existed. A missing manual record in a month is an observation, not a gap
(`M3_historical_availability_plan.md` §3).

## 2. Coverage vocabulary (one set of classes everywhere)
| Class | Source | Meaning |
|---|---|---|
| `COLLECTED` | VERIFIED_COMPLETE window | every page received and verified |
| `SOURCE_CONFIRMED_EMPTY` | VERIFIED_EMPTY window | the documented no-data envelope, independently confirmed |
| `PENDING` | PENDING, RETRY_PENDING, PARTIAL, IN_PROGRESS | planned, not finished |
| `FAILED` | FAILED | error outcome; reason recorded |
| `NEEDS_REVIEW` | REVIEW_REQUIRED, BLOCKED | contradictory or broken evidence; operator |
| `NOT_PLANNED` | no window for a verified triple-day | gap in the plan |
| `CONFLICT` | overlapping verified windows disagree (data vs empty) | operator |
| `UNRESOLVED_SPELLING` | padded source spelling | cannot be requested exactly |
| `UNKNOWN` | district or state not fully discovered | nothing can be planned |
| *provisional* (flag) | verified less than 90 days after the period end | late arrivals possible |

## 3. Reports
| # | Report (file) | Grain | Key columns | Built by |
|---|---|---|---|---|
| 1 | `state_coverage.csv` (NEW) | state code | state, district-list status, districts known, agency-list status counts, request triples, triple-days by class, geography status, `in_source_state_list` | `coverage_matrix.states` |
| 2 | `district_coverage.csv` (NEW) | source district ID | state, district ID, source spelling, agency-list status, agencies, IDs sharing its name, geography | `coverage_matrix.districts` |
| 3 | `agency_coverage.csv` (NEW) | request triple | state, district, agency, source district IDs, days by class, provisional days, first and last `dataTime` per mode | `coverage_matrix.triples` + export |
| 4 | `year_wise_coverage.csv` (M2) | triple × mode × year | observations, stations, unresolved-identity observations, verified, empty and pending windows | `audit.coverage` |
| 5 | `month_coverage.csv` (NEW) | triple × month (× mode for observed counts) | month status, days by class, provisional days, observations, stations | `coverage_matrix.triples[].months` + export |
| 6 | `mode_availability.csv` (NEW) | triple × mode × year | records observed (yes/no and count), months with records; never "empty" per mode | export |
| 7 | `failed_pending_windows.csv` (NEW) | window | window ID, request, dates, status, attempts, last error category and detail, eligibility | `windows` + manifest |
| 8 | `missing_periods.csv` (NEW) | triple × contiguous day range | class (NOT_PLANNED, PENDING, FAILED, NEEDS_REVIEW, UNKNOWN), start, end, days | from month cells |
| 9 | `discovery_tasks.csv` (NEW) | task | task ID, kind, scope, status, attempts, evidence UID, registry rows | `discovery_tasks` |
| 10 | `unresolved_geography.csv` (NEW) | registry row | padded spellings, unverified variant groups, shared-name ID groups, legacy rows, states absent from the source list | manifest exclusions + discovery |
| 11 | `unresolved_stations.csv` (NEW) | record group | observations without a source station code (`identity_status`), per triple, month and mode; excluded from station counts | export (`observations.py`) |
| 12 | `duplicates.csv` (NEW) | identity key | exact duplicates removed, identity conflicts (same key, different values), cross-request duplicates from case variants and shared-name requests | `observations.dedupe` |
| 13 | `windows.csv`, `pages.csv`, `attempts.csv`, `errors.csv` (M2) | ledger | full provenance | `audit.export_tables` |
| 14 | `integrity.json` (NEW wrapper) | checkpoint | `verify` result, body and sidecar checksum counts, receipts, issues, warnings, checkpoint SHA-256, request ledger used/authorized | `cmd_verify` + `budget_ledger_status` |
| 15 | `revisit_schedule.json` (NEW) | window | CURRENT_PERIOD, WAITING, DUE_FINAL_REVISIT, FINAL | `revisit_schedule` |
| 16 | `coverage_claim.json` (NEW) | run | the claim and every blocking reason | `completeness_claim` |

## 4. Rules
1. **Verify before reporting.** If `verify` fails, no derived output is written: the existing M2
   rule (`cmd_audit`) remains in force.
2. **Never upgrade unknown to covered.** UNKNOWN, NOT_PLANNED, PENDING, FAILED, NEEDS_REVIEW,
   CONFLICT and UNRESOLVED_SPELLING are reported as such. There is no "assumed" class.
3. **The claim guard decides the headline.** `completeness_claim` returns `NO_NATIONWIDE_CLAIM` unless
   all of the following hold:
   - the state list is verified;
   - every listed state's districts and every district's agencies are discovered or confirmed empty;
   - no spelling is unresolved;
   - every triple-day in range is COLLECTED or SOURCE_CONFIRMED_EMPTY.

   Even then the claim is `COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY`, `_PROVISIONAL` while provisional
   days remain, with the caveat that the source list is not proof of national coverage. No report
   may say "nationwide complete".
4. **Name-based requests are reported as such.** Coverage of a request covering several district IDs
   is attributed to the request (its name), with all its IDs listed. A per-ID split is UNVERIFIED.
5. **Duplicates are reported, never silently merged.** Identity conflicts are kept and listed.
   Cross-variant duplicates are removed only by exact identity and fingerprint, and counted.
6. **Original response integrity.** Every exported row carries its window ID and page. Every page
   carries its attempt UID and body SHA-256, so any number traces back to an archived response.
7. **Reproducibility.** The audit reads only the checkpoint and the archive, so re-running it on the
   same inputs gives identical tables. Table checksums are listed in `integrity.json`.
