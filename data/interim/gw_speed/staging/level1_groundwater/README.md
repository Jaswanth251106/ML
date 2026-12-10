# Level 1 — Groundwater Level Collector (India-WRIS)

**Status:** M2 (collector development) implemented, **REVIEW PENDING** independent verification by
Codex. M3 (nationwide collection) is **NOT STARTED** and is refused by the code until it is authorized.
M3 *offline planning* (no requests) is prepared for review: `plan_m3.py`, `src/m3_planning.py` and
`docs/architecture/m3_planning/` (see "M3 offline planning" below).

The collector downloads groundwater-level observations from the India-WRIS data API for
(state, district, agency) request triples and date windows from **2020-01-01**, with an immutable raw
archive, a resumable SQLite checkpoint and per-page evidence. It uses the Python standard library only.

## Quick reference

Run every command from `E:\classification` with the project interpreter:

```powershell
$P = ".venv\Scripts\python.exe level1_groundwater\collect_groundwater.py"
```

| Command | What it does | Network |
|---|---|---|
| `status` | Read-only progress report (works while a writer holds the lock) | none |
| `discover` | State, district and agency lists from the master endpoints, with archived evidence | yes |
| `plan` | Creates request windows in the checkpoint (`--dry-run` writes nothing) | none |
| `sample` | Bounded validation run, always the `sample` profile (budget 30) | yes |
| `start` | Runs planned windows in the chosen profile | yes |
| `resume` | Recovers interrupted work, then continues; `--requeue-failed`, `--revalidate`, `--clear-retry-block` | yes |
| `verify` | Read-only integrity check: checksums, receipts, statuses, budget | none |
| `audit` | `verify` + derived observation CSVs + audit tables + year-wise coverage | none |

Exit codes (M2 correction, Codex defect 8: the code reflects the work left, not only how the process ended):
- `0`: `COMPLETED`: every window in the run's scope is verified (complete, empty, or split into
  verified children). For `verify`/`audit`: PASS.
- `1`: error. That covers `FATAL_LOCAL_ERROR`, `ERROR`, a checkpoint database error,
  `verify` FAIL, or `audit` FAIL with the export refused.
- `2`: refused by a safety control.
- `3`: resumable work remains: `PENDING_WORK_REMAINS`, `BUDGET_EXHAUSTED`, `DEFERRED_RETRY_AFTER`
  (a server or uncertain-attempt deadline has not passed), `CIRCUIT_OPEN` or `INTERRUPTED`.
- `4`: operator work remains: `FAILED_WORK_REMAINS` (FAILED, REVIEW_REQUIRED or BLOCKED windows in
  scope), `STOPPED_BLOCKED` (authentication refused or redirect), `BLOCKED_OPERATOR_REVIEW` (an
  unrepresentable `Retry-After`; clear with `resume --clear-retry-block`), or `FAILED`
  (discovery).

An unexpected exception is recorded as `ERROR` in `runs`, logged, and re-raised.

### Commands exactly as run in the M2 live test (2026-12-02)

```powershell
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py discover --include-openapi --states "Tamil Nadu" Rajasthan --districts COIMBATORE JAIPUR --max-requests 8
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --pair "Tamil Nadu|Coimbatore|CGWB" --start 2024-01-01 --end 2024-02-29
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --pair "Rajasthan|Jaipur|CGWB" --pair "Rajasthan|JAIPUR|CGWB" --start 2024-01-01 --end 2024-01-31
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --dry-run
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --states "Tamil Nadu" --max-requests 2
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py resume --states "Tamil Nadu" --limit-windows 1 --max-requests 6
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --window-ids 9399237d6f827c218f44cd7e --max-requests 3
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --window-ids a2798b3ee747406ee1c07aaa --max-requests 3
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --pair "Tamil Nadu|Coimbatore|CGWB" --start 2024-01-01 --end 2024-01-01
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --pair "Tamil Nadu|COIMBATORE|CGWB" --start 2024-01-01 --end 2024-01-01 --include-unverified-registry
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --window-ids 923c5d869d669c4b093cc38a 54c3207d7b380c8861d3016e --max-requests 2
#   (hard-kill crash test: `sample --window-ids 43c56d2aa58cb6af092a5496 --max-requests 4`, process killed after 2 pages)
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py status
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py resume --window-ids 43c56d2aa58cb6af092a5496 --max-requests 8
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --pair "Tamil Nadu|Coimbatore|Tamil Nadu SW GW" --start 2024-01-01 --end 2024-01-01
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --agencies "Tamil Nadu SW GW" --max-requests 3
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --pair "Tamil Nadu|Coimbatore|CGWB" --start 2020-01-01 --end 2020-01-01
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py sample --states "Tamil Nadu" --max-requests 2
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py audit
```

The `sample` profile's budget (30) is now fully used, so further live `sample` runs are refused with
`BUDGET_EXHAUSTED`. Offline commands (`status`, `verify`, `audit`, `plan --dry-run`) still work.

### Tests (offline, no network)

```powershell
.venv\Scripts\python.exe -m unittest discover -s level1_groundwater/tests -t . -v
```

Groups A–P (280 tests at M2 Revision 4) and the M3 groups Q, S and T are listed below.
Other groups may be added by later M2 revisions, so run the command for the current total:

| Group | Area | Tests |
|---|---|---|
| A | Contract, classification | 15 |
| B | Pagination | 13 |
| C | Planning, including re-plan overlap | 15 |
| D | Checkpoint, archive | 15 |
| E | Resume | 9 |
| F | Observations | 14 |
| G | Workspace, safety | 24 |
| H | `Retry-After`, retry deadline | 27 |
| I | Network, filesystem, SQLite failures | 28 |
| J | Budget reservation ledger, fault injection (Codex defect 1) | 9 |
| K | Retry deadlines under failure and restart (defect 2) | 9 |
| L | Atomic split, pagination completeness (defects 3, 4) | 19 |
| M | Strict contract, empty confirmation (defects 5, 6) | 15 |
| N | Shared evidence validator, run status, exit codes (defects 7, 8) | 18 |
| O | Observation identity, aliases, redirects (defects 9–11) | 21 |
| P | Codex re-verification: false empty, damaged receipt metadata, confirmation checksums, whitespace spellings | 29 |
| Q | M3 offline planning: discovery tasks, manifest, coverage and claim guard, budget, revisits, read-only dry run | 41 |
| S | M3 safeguards: execution gate, last complete month, disk preflight, path allowance, manifest extension, state/UT recheck, network isolation | 38 |
| T | M3 resumable discovery driver (crash, budget, empty confirmation, failure categories) and revisit rounds | 22 |
| R | M2 Revision 5: corroborated provenance, persistent advertised totals (ADR-0008) | 47 |
| U | M2 Revision 6: ledger/archive reconciliation (ADR-0010) | 25 |
| V | M2 Revision 7: one evidence-integrity contract: archived requirements, planned window/request identity, archive ownership, strict recovery and orphan promotion (ADR-0011) | 31 |
| W | M3 integration through `m3_collect.py`: gate, ledger budget, discovery phases A/B, reports (ADR-0012) | 43 |
| X | M3 full pipeline (ADR-0014): collector integration layers, phase C probes and availability, phase D collection and resume, export with manual/telemetric provenance, coverage claim, evidence conflicts under M3, damaged-window recovery in a new round | 23 |

Groups H–P use a fake clock and fake transports. A guard on `socket.create_connection` makes
any accidental network use fail.

## Profiles and safety controls (`config/groundwater.json`)

| Profile | Budget | Checkpoint | Raw archive | Derived outputs | Audit | Needs M3 |
|---|---|---|---|---|---|---|
| `sample` | 30 requests (lifetime of the checkpoint) | `data/checkpoints/groundwater_m2_sample.sqlite` | `data/raw/groundwater/m2_sample/` | `data/processed/groundwater/m2_sample/` | `data/audit/m2/sample_run/` | no |
| `collection` | none of its own: both ceilings come from an allowed M3 gate decision (ADR-0014); the M2 CLI refuses `discover`/`start`/`resume` on it | `data/checkpoints/groundwater.sqlite` | `data/raw/groundwater/collection/` | `data/processed/groundwater/collection/` | `data/audit/m3/` | **yes** |

- **M3 gate.** Every network or writing command on the `collection` profile is refused unless
  `config/project.json` has M3 `IN PROGRESS` **and** `--authorize-m3` is given. Neither alone is enough.
- **Request budget.** The ledger is the checkpoint's `attempts` table (one row per HTTP attempt, retries
  included). The profile budget is a hard cap; `--max-requests` caps one invocation and may not exceed
  the profile budget.
  - Each attempt is **reserved** (inserted as `RESERVED` in a committed transaction that also checks
    the budget) **before** it is sent, then finalized with its outcome.
  - A crash at any point leaves it charged. On the next start it becomes `RECOVERED_<kind>` (from
    its archived sidecar) or `UNCERTAIN` (no archived response).
  - An `UNCERTAIN` attempt starts a cooldown (`network.uncertain_attempt_cooldown_sec`, 900 s).
    Nothing is refunded.
  - The destination check runs before the reservation, so a refused URL costs nothing.
- **Paths.** Every writable path is resolved and must lie inside `E:\classification`, and outside every
  read-only legacy root listed in `config/project.json` (checked at config load).
- **Hosts.** Requests go only to `https://` URLs on hosts in `source.allowed_hosts`
  (`indiawris.gov.in`), on the default port, with no credentials in the URL. These are checked
  before anything is charged or sent.
- **Redirects are never followed** (Codex defect 11). A 3xx response is archived and charged as the
  one attempt it was. The window goes to `REVIEW_REQUIRED` and the run stops (`STOPPED_BLOCKED`).
- **Pacing.** 0.5 requests/s, at most 2. Bounded exponential backoff with jitter. Circuit breaker
  after 6 consecutive transient failures (120 s cool-down; the run stops).
- **Retry-After** (M2 remediation): RFC 9110 integer seconds or an HTTP-date.
  - The delay is **never shortened**: the wait is `max(backoff, Retry-After)`.
  - A server delay is saved in the checkpoint (`meta.retry_not_before_utc`, UTC) right after the
    response is classified, before it is archived. On every start it is also rebuilt from the
    ledger and archive, and it only ever grows.
  - Numeric values have no upper bound. A value that cannot be represented as a date sets
    `meta.retry_operator_review`. No request is sent until an operator runs
    `resume --clear-retry-block`, and the clearing is recorded.
  - Waits up to `network.max_inline_retry_wait_sec` (120 s) happen in-process. A longer wait ends
    the run with `DEFERRED_RETRY_AFTER` (exit 3).
  - Every later invocation, `discover` included, refuses to send before the deadline. `status`
    shows the deadline.
  - 429 and 503 are transient and never count as empty evidence.
  - Retries are bounded by `max_retries` per page and `retry_limit_per_window` invocations.
- **Startup recovery** (`src/recovery.py`). Each `sample`, `start`, `resume` and `discover`
  starts with these steps:
  1. resolve `RESERVED` attempts;
  2. add archived sidecars that have no ledger row as `UNRECORDED` (pre-correction code only);
  3. restore retry deadlines;
  4. repair stranded `SPLIT` parents (or send them to review).

  The number of ledger rows resolved or added is reported as `ledger_reconciled`; all details are
  under `recovery`.
- **Request aliases** (Codex defect 10) are evidence records in
  `config/groundwater_request_aliases.json`. Only `VERIFIED` entries suppress a request, and only
  for exactly their state and agency. Case and internal-whitespace variants are requested
  separately and reported.
- **Padded spellings** (Codex re-verification, Revision 4). A registry spelling with leading or
  trailing whitespace is never trimmed into a request. It cannot be sent as is, so it is not
  requested. It is reported as UNRESOLVED coverage (`plan` `unresolved_geographic_variants`,
  registry `unresolved_source_spellings`, `audit` `unresolved_geographic_coverage`) unless a
  VERIFIED alias names it exactly.
- **Credentials.** None are needed or stored. The config loader refuses credential-like keys, and
  sensitive headers are redacted in the archive.

## How a window is collected

1. `plan` creates half-open monthly windows `[start, end_exclusive)`, aligned to calendar months, clipped
   to today (the window containing today is marked `open_ended`). The API receives inclusive
   `startdate = start` and `enddate = end_exclusive - 1 day`. The window ID is a SHA-256 of
   dataset/state/district/agency/start/end/page size, so re-planning is idempotent. Pairs that differ
   only in letter case are one request **only** when a VERIFIED alias with archived evidence joins them
   (`config/groundwater_request_aliases.json`; the sample proved this for Tamil Nadu / CGWB / Coimbatore
   only). Otherwise both are requested and listed under `unverified_variant_groups_kept`.
2. Pages are requested from 0 with `size` = 1000. Every response is archived as exact bytes before
   parsing, and a provenance row is written for every attempt.
3. Every response is checked against one strict contract (`api_contract.classify`): strict UTF-8 and
   JSON, and an exact `{statusCode, message, data}` envelope plus integer pagination fields. Application
   429/503 count as transient; unknown envelopes go to review.
   A page receipt is recorded per accepted page. A window becomes `VERIFIED_COMPLETE` only when the
   last page is short, when a page after an exact multiple returns the documented no-data envelope,
   or when the advertised last page is reached. Any pagination metadata must be consistent
   (`evidence.PaginationState`). A window is `VERIFIED_EMPTY` only after `empty_confirm_attempts`
   (2) archived no-data envelopes for page 0. The receipt lists every confirmation, and the receipt
   and the status are written in one transaction. A timeout is never treated as empty.
4. Repeated pages, records repeated across pages, oversize pages and too many pages split the window
   into two halves (the parent becomes `SPLIT` and keeps its pages as evidence; the parent status and
   both children are written in one transaction). A window that cannot be split further becomes
   `REVIEW_REQUIRED`.
5. Interruption at any point (budget, Ctrl+C, crash, kill) leaves `PARTIAL` (has valid receipts) or
   `PENDING`. `resume` re-validates the evidence of verified windows with the shared validator
   (`evidence.py`): structurally on every start, and deeply (files, checksums, re-parse) with
   `--revalidate`. It re-checks every receipt it reuses and fetches only missing pages.

Statuses: `PENDING`, `IN_PROGRESS`, `VERIFIED_COMPLETE`, `VERIFIED_EMPTY`, `PARTIAL`, `RETRY_PENDING`,
`FAILED`, `REVIEW_REQUIRED`, `BLOCKED`, plus `SPLIT` for a parent window replaced by its two halves.
Transitions are validated, and every change is written to `status_history`.

## Outputs

- **Raw archive** (immutable): `responses/<kind>/<window_id|_none>/<attempt_uid>.body` holds the exact
  response bytes. `<attempt_uid>.meta.json` holds the request, the redacted request/response headers,
  HTTP status, timing, error and body SHA-256. Files are created with exclusive create and then
  hard-linked into place; an existing file is never overwritten.
- **Checkpoint** (SQLite, journal mode DELETE, `synchronous=FULL`): tables `meta`, `runs`, `windows`,
  `pages`, `attempts`, `errors`, `status_history`, `geo_states`, `geo_districts`, `geo_agencies`. Single
  writer, enforced by an OS lock on `<checkpoint>.lock`.
- **Derived observations** (`audit`): `observations_manual.csv`, `observations_telemetric.csv` and
  `observations_unclassified.csv`, from `VERIFIED_COMPLETE` windows only. Exact duplicates are dropped;
  conflicting duplicates are kept and flagged. Values are kept as source text plus an exact decimal;
  nothing is sign-flipped, imputed or removed. The schema is in `data/audit/m2/data_schema_validation.md`.
- **Audit tables** (`audit`): CSV exports of every checkpoint table, `year_wise_coverage.csv` and
  `audit_summary.json`.

## Modules (`src/`)

| Module | Role |
|---|---|
| `config.py` | Load and validate `config/groundwater.json`; path safety; M3 gate |
| `api_contract.py` | Request parameters and response classification (OK / EMPTY / API_ERROR / TRANSIENT / PERMANENT / AUTH / SCHEMA_ERROR) |
| `transport.py` | `urllib` HTTPS transport with host allow-list, error capture and header redaction |
| `retry_policy.py` | Rate limiter, backoff, RFC 9110 `Retry-After` parsing (no cap), circuit breaker. From the legacy pilot; the cap defect was removed in the M2 remediation |
| `api_client.py` | Budgeted attempts: destination check, reservation, send, deadline, archive, finalize; retries; persisted retry deadline (`RetryDeferred`, `RetryBlocked`) |
| `evidence.py` | Shared evidence validator (receipts, page order, pagination metadata re-read from archived bodies, advertised-page floor, empty confirmations, terminal state) used by verify, resume, executor and export |
| `recovery.py` | Startup recovery: reserved attempts, retry deadlines, stranded splits |
| `response_archive.py` | Immutable raw archive and checksum verification |
| `checkpoint.py` | SQLite schema, lock, transactions, guarded transitions, recovery |
| `request_planner.py` | Half-open windows, stable IDs, splitting, filters, verified request aliases (`AliasMap`) |
| `pagination.py` | Window executor: page loop, evidence rules, splitting, resume from receipts |
| `geography.py` | State, district and agency discovery; legacy snapshot import (unverified) |
| `observations.py` | Exact parsing, identity keys, quality flags, de-duplication, mode CSVs |
| `audit.py` | Read-only verification, normalisation, coverage, table export |
| `collector.py` | Command implementations used by `collect_groundwater.py` |
| `m3_planning.py` | M3 offline planning (read-only, no network): discovery tasks, collection manifest, coverage matrix and claim guard, request estimates, budget phases and ledger status, revisit schedule, Phase A sizing, state/UT reference report |
| `m3_gate.py` | M3 live-execution gate (fail closed): durable authorization register, limits, scope, ledger budget, milestones, preflight; blocked until the M2 integration |
| `m3_discovery.py` | M3 resumable discovery task records, outcome categories and the gated phase driver (no default transport) |
| `m3_time.py` | Last complete month in IST from a supplied clock; future end dates refused |
| `m3_revisit.py` | Revisit-round identity, storage and limits; cross-round comparison with provenance |
| `m3_preflight.py` | Component-wise disk-space preflight with operator approval for uncertain estimates |
| `m3_paths.py` | M3 write-area allowance (pure rules) and write guard |

## M3 offline planning (no network, checkpoint read-only)

```powershell
.venv\Scripts\python.exe level1_groundwater\plan_m3.py --today 2026-12-02
```

This command:
- reads the checkpoint (default: the M2 sample) with SQLite `immutable=1`;
- checks the checkpoint's SHA-256 before and after;
- writes five report files to `docs/architecture/m3_planning/dry_run/`.

The current documented output, made with the ADR-0009 code, is in `dry_run_rev2/`; `dry_run/` keeps
the ADR-0007 run. Do not pass `--out` under `logs/`: only `.log` and `.txt` files are allowed there,
so `verify_m0` would fail.

It refuses output folders under `data/`, outside the project or in a legacy folder. The plan, budget
proposal and audit specification are in `docs/architecture/m3_planning/`. The decisions are in
ADR-0007 and ADR-0009.

**Pre-collection safeguards (ADR-0009).** Live M3 work is blocked: `m3_gate.M2_GATE_INTEGRATION` is
False until the M2 owner applies `docs/architecture/m3_planning/M3_m2_integration_requirements.md`.
The Phase A request (`M3_phase_A_authorization_request.md`) holds a DRAFT record only. No active
authorization exists (`config/m3_authorizations.json` is absent).

## Dependencies
Python 3.13 standard library only (`urllib`, `ssl`, `sqlite3`, `json`, `decimal`, `hashlib`, `msvcrt`).
TLS uses the Windows certificate store through `ssl.create_default_context()`. No third-party packages.

## Known limitations (M2)
- Pagination requirements come from the archived bodies. A receipt's stored metadata is derived:
  `verify` reports a mismatch (`PAGINATION_META_MISMATCH`), and the next run repairs it from the
  body (`RECEIPT_META_REPAIRED`). If the source ever advertised more pages for a window than are
  evidenced, the window stays in review (`PAGINATION_PREVIOUSLY_ADVERTISED`), even if the source
  later shrinks.
- VERIFIED_EMPTY receipts without a confirmation list are accepted only when written by
  pre-correction code (0.1.x, the M2 sample).
See `data/audit/m2/collector_readiness_report.md`. In short:
- The geographic registry is INCOMPLETE: 2 of 32 states have district lists, and 3 districts have
  agency lists. Full discovery needs about 800 master requests and belongs to M3.
- Availability of 2020 observations was not confirmed live. A one-day 2020-01-01 probe was empty;
  legacy files show 2020 records exist.
- The `msvcrt` lock is Windows-only.
- India-WRIS was never seen returning a live error envelope, an HTTP 429 or 503, or a
  `Retry-After` header. Their handling is tested offline only.
- Power loss during an SQLite commit or `os.link` was not simulated. File and database faults are
  injected at the Python boundary.
- An attempt whose archive write failed stays an open `verify` issue until an operator reviews it.
- A damaged archive file stays a `verify` FAIL until its loss is recorded against that attempt
  and its page has been re-fetched. It is then reported permanently under
  `acknowledged_evidence_losses`.
- Verified windows completed less than 90 days after their last day are provisional: late
  arrivals are possible, and the window must be revisited before its period is treated as closed
  (`status` → `provisional_windows_to_revisit`).
- India-WRIS sends no pagination metadata and was never seen redirecting. Those checks are tested
  offline only.
