# M3 Collection Architecture and Manifest Specification

- **Status:** PROPOSED (offline). M3 **NOT STARTED**.
- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex.
- **Principle:** reuse the M2 collector as it is. M3 adds planning, coverage and authorization
  around it; it does not add a second collector. All collection still goes through
  `collect_groundwater.py` with the `collection` profile, gated by M3 `IN PROGRESS` in
  `config/project.json` and by `--authorize-m3`.

## 1. Components
| Concern | Component (existing M2 unless marked NEW) | M3 use |
|---|---|---|
| Registry and discovery evidence | `geography.py`; `geo_*` tables; `attempts` ledger | discovery phases A and B; task status derived by the NEW `m3_planning.discovery_tasks` |
| Request identity | `request_planner.window_id` (SHA-256 of dataset, state, district, agency, start, end, page size) | the manifest ID **is** the window ID |
| Plan | `cmd_plan` → `windows` table (idempotent, no overlap) | registers manifest batches |
| Execution | `cmd_collect` (`start`/`resume`), `pagination.py`, `api_client.py` | unchanged |
| Budget | `checkpoint.reserve_attempt` (charged and committed before send) | cumulative authorized budget per checkpoint (PL-2) |
| Retry / rate limit | `retry_policy.py`; persisted `Retry-After` deadline; circuit breaker; 0.5 requests per second | unchanged |
| Evidence | `response_archive.py` (`.body` + `.meta.json`, SHA-256); `pages` receipts; `evidence.py` validator | unchanged; `verify` before every export |
| Recovery | `recovery.py` (ledger, deadlines, splits) at every startup | unchanged |
| Export and audit | `audit.py`, `observations.py` | plus the NEW M3 coverage tables (audit specification) |
| Planning, manifest, coverage, budget, revisits | NEW `m3_planning.py`, `plan_m3.py` | offline and read-only |

## 2. Storage
| Item | Path | Notes |
|---|---|---|
| Checkpoint (discovery and bulk) | `data/checkpoints/groundwater.sqlite` | profile `collection`; new and empty; never the M2 sample |
| Raw archive | `data/raw/groundwater/collection/` | immutable, append-only |
| Derived observations | `data/processed/groundwater/collection/` | written only after `verify` PASS |
| Audit | `data/audit/m3/` | allowed by `verify_m0` only after M3 starts |
| Revisit rounds | `data/checkpoints/groundwater_revisit_<YYYYMM>.sqlite`, `data/raw/groundwater/revisit_<YYYYMM>/` | one profile per round (PL-6) |
| Planning outputs before M3 starts | `docs/architecture/m3_planning/dry_run/` | `plan_m3.py` refuses `data/` |

`verify_m0.py` currently forbids the collection paths (ADR-0004 allows only the M2 sample). Allowing
them is a recorded change made when M3 starts (PL-5), not before.

## 3. The manifest
`m3_planning.build_manifest(registry, cfg, today, start, end, end_policy)` builds the manifest in
memory from the **verified** registry. It runs exactly the M2 planner steps that `cmd_plan` runs:
1. `geo.pairs` (exact spellings, VERIFIED rows only);
2. `apply_verified_aliases`;
3. `plan`.

The window IDs are therefore the IDs `cmd_plan` registers. This is tested:
`test_manifest_ids_are_the_window_ids_the_collector_registers`. Once registered, the manifest is the
checkpoint's `windows` table. The manifest file is a reviewable, reproducible snapshot of it.

### Row fields
| Field | Meaning |
|---|---|
| `manifest_id` | window ID (24 hex characters), stable across runs and machines |
| `dataset_code` | `GWATERLVL` |
| `state`, `district`, `agency` | exact source spellings sent to the API |
| `source_district_ids` | every verified source district ID behind this name-based request |
| `mode_scope` | `ALL`: mode is a response field, not a request dimension |
| `start_date`, `end_exclusive` | half-open internal window |
| `api_startdate`, `api_enddate` | inclusive dates sent (`enddate = end_exclusive − 1 day`) |
| `page_size` | 1000 (documented maximum) |
| `open_ended` | 1 only if the window reaches the planning day (not in bulk plans) |
| `checkpoint_status` | window status in the checkpoint, or `NOT_REGISTERED` |
| `eligibility` | see below |
| `valid_page_receipts`, `data_attempts`, `record_count` | provenance counters from `pages`, `attempts` and `windows` |

### Manifest header fields
- `scope_id`: SHA-256 of the sorted manifest IDs, recorded in the job scope before collection;
- `start`, `end`, `end_policy`, `today`;
- `triples`, `windows`, `eligibility_counts`;
- `verified_alias_dropped`, `unverified_variant_groups_kept`;
- `excluded_unresolved_spellings` (UNRESOLVED_SPELLING);
- `excluded_unknown_geography` (UNKNOWN: districts whose agency list is not verified or confirmed
  empty).

### Resume eligibility
| Checkpoint status | Eligibility | What happens |
|---|---|---|
| none | `PLAN_REQUIRED` | `plan` must register it; nothing is sent for an unregistered window |
| PENDING, RETRY_PENDING, PARTIAL | `RESUME_ELIGIBLE` | `start` / `resume` collect it (subject to the retry deadline and budget) |
| IN_PROGRESS | `STARTUP_RECOVERY` | resolved by recovery before any request |
| VERIFIED_COMPLETE, VERIFIED_EMPTY | `DONE_VERIFIED` | never re-requested in the same checkpoint; late arrivals via revisit rounds |
| SPLIT | `DONE_BY_CHILDREN` | the children tile it |
| FAILED, REVIEW_REQUIRED, BLOCKED | `OPERATOR_REQUIRED` | only `--requeue-failed` or `--clear-retry-block` by an operator; never silently re-run |

## 4. Per-window evidence (unchanged from M2; Codex items 1–11)
- **Page receipts** (`pages`): window, page, attempt UID, outcome, record count, body path and
  SHA-256, sidecar path and SHA-256, page signature, pagination metadata (cross-checked with the
  body), validation status.
- **Attempts:** one ledger row per HTTP attempt, including retries, discovery and uncertain
  attempts. It records URL, query, time, HTTP status, classification, body SHA-256 and
  `parser_version`.
- **Completion:**
  - `VERIFIED_COMPLETE`: a short last page; contiguous pages; no repeated page; every advertised page
    reached.
  - `VERIFIED_EMPTY`: page 0 is the exact documented no-data envelope with consistent metadata,
    confirmed by independent archived attempts.
  - Any other outcome is not verified.
- **Split:** atomic; the children tile the parent; repaired at startup.
- **Retry deadline:** persisted per source; `Retry-After` is honoured in full. An uncertain attempt
  stays charged and triggers a 900 s cooldown (Codex item 2 limitation).

## 5. Job scope and the "no overlapping downloads" rule
Before each bulk batch, the operator records the job scope in the batch's run note and in the phase
report:
- source;
- states;
- date range;
- `scope_id`;
- budget;
- checkpoint.

Only one collector may write a checkpoint; the OS file lock enforces this. Two batches must not
cover the same (state, district, agency, dates), even in different checkpoints. A revisit round
starts only after the batch it revisits has finished, and is itself one job with a recorded scope.

## 6. Command sequence (after M2 PASS and each authorization; nothing below has been run)
```text
# 0. offline: dry run on the current checkpoint; review claim, manifest, budget
.venv\Scripts\python.exe level1_groundwater\plan_m3.py --checkpoint data\checkpoints\groundwater.sqlite --today <date>
# 1. phase A/B discovery (after PL-3 driver), cap per invocation
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py discover --profile collection --authorize-m3 --max-requests <cap> ...
# 2. register a batch (explicit end = last complete month, PL-7)
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py plan --profile collection --authorize-m3 --states "<State>" --end <YYYY-MM-DD>
# 3. collect / resume, capped per run
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py start  --profile collection --authorize-m3 --max-requests <N> --states "<State>"
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py resume --profile collection --authorize-m3 --max-requests <N> --states "<State>"
# 4. evidence and audit
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py verify --profile collection
.venv\Scripts\python.exe level1_groundwater\collect_groundwater.py audit  --profile collection
```
