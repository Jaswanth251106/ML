# Handoff Report — M4: Rainfall Collection (Level 2, four states)

## 1. Summary
- **Milestone ID:** M4 (scope narrowed by the user's brief of 2026-12-03 to four states: Madhya Pradesh,
  Odisha, Rajasthan, Tamil Nadu)
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date and time:** 2026-12-03 23:01 +05:30
- **Resulting milestone status:** implementation complete; collection not started. This session left
  `MILESTONES.md` and `config/project.json` unchanged. The running groundwater gate
  (`level1_groundwater/src/m3_gate.py`) reads `config/project.json`, and writing it during collection
  could disturb PID 27900. Recording M4 as IN PROGRESS is a user decision, best made once groundwater
  has finished.

**Brief overrides.** The user's brief asks for no separate verification stage. CLAUDE.md still says a
milestone is COMPLETED only after independent verification and the user's authorization. This session
therefore does not mark M4 COMPLETED.

## 2. Files created
| Path | Purpose |
|---|---|
| `config/rainfall.json` | Source contract, pacing, retries, storage paths, groundwater guard |
| `config/rainfall_four_state_queue.json` | Scope (4 states, 2020-01-01 to the last completed month) and the one-time live approval (`approved: false`) |
| `level2_rainfall/collect_rainfall.py` | Single runner: run/resume, `--status`, `--check-groundwater`, `--export`, `--wait-for-groundwater`, `--max-requests` |
| `level2_rainfall/src/rainfall_contract.py` | Strict envelope classifier (a copy of the M2 contract; not imported), request parameters, catalogue code selection, row identity |
| `level2_rainfall/src/rainfall_client.py` | Keep-alive HTTPS transport (closed until the gates pass), pacing, bounded retries and Retry-After, per-attempt archive, disk reserve |
| `level2_rainfall/src/rainfall_checkpoint.py` | `rainfall.sqlite`: runs, request ledger, discovery tasks, districts, units, windows, pages |
| `level2_rainfall/src/rainfall_collector.py` | Discovery, window planning and extension, pagination, empty confirmation, splitting, outage handling |
| `level2_rainfall/src/rainfall_coverage.py` | Progress JSON, status text, streamed JSONL.gz partitions, coverage CSVs, summary |
| `level2_rainfall/src/rainfall_guard.py` | Read-only groundwater activity check (progress files, lock, process scan) and the rainfall single-writer lock |
| `level2_rainfall/__init__.py`, `src/__init__.py`, `tests/__init__.py` | Package markers |
| `level2_rainfall/tests/fake_wris.py`, `tests/test_rainfall_collector.py` | Offline fake source and 17 focused tests |

## 3. Files modified
| Path | Change |
|---|---|
| `level2_rainfall/README.md` | Rewritten: commands, source contract, behaviour, outputs |

No groundwater file, checkpoint, queue, authorization, progress file or evidence was modified.

## 4. Files removed (if any)
None.

## 5. Commands executed
```text
python -m unittest discover -s level2_rainfall/tests -t .                        -> Ran 17 tests, OK
python -B level2_rainfall/collect_rainfall.py --queue ... --status               -> "No rainfall checkpoint yet"; groundwater ACTIVE (exit 0)
python -B level2_rainfall/collect_rainfall.py --queue ... --check-groundwater    -> ACTIVE: PID 27900 alive, runner.lock held (exit 3)
python -B level2_rainfall/collect_rainfall.py --queue ...                        -> REFUSED, not approved, no request sent (exit 2)
python -B tools/verify_m0.py                                                     -> FAIL only on groundwater files (see §7)
curl https://indiawris.gov.in/wris/ (+ main.*.js, runtime.*.js)                   -> 3 static frontend GETs into the session scratchpad; no dataset codes found there
```
No India-WRIS API request (`/Dataset/*`, `/master*`, `/DataSet/*`) was sent.

## 6. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| Envelope classification, catalogue selection, parameters, Retry-After | unittest | PASS | An ambiguous, missing or unlisted dataset code raises ContractBlocked |
| Windows, splitting, end-date cap | unittest | PASS | End capped at 2026-11-30 on 2026-12-03 |
| End-to-end: discovery, collection, export | unittest | PASS | Alias merge; empty confirmation ×2; state absent from source; verbatim rows including null values |
| Source failure never marked empty | unittest | PASS | 503 → FAILED; 4 attempts per pass; not retried back-to-back |
| Interrupted window resumes | unittest | PASS | Only the missing page is requested again |
| Unstable pagination → split; only leaf windows exported | unittest | PASS | Downloaded and saved counts kept apart |
| Page cap → split | unittest | PASS | |
| Later end date adds only new windows | unittest | PASS | Discovery is not repeated |
| Groundwater guard, rainfall lock, closed transport, CLI refusal | unittest | PASS | The rainfall command never matches the groundwater handover regex (pinned to `collect_nationwide.py`) |
| Groundwater test suite | — | NOT RUN | Excluded by the brief; no groundwater code changed |

## 7. Blockers
- **Live approval.** It is not given yet. The user sets `live_collection_approval.approved: true` in the
  queue once groundwater has finished.
- **`tools/verify_m0.py` FAIL.** It flags groundwater M3 files: both groundwater progress files,
  `groundwater.sqlite.lock` and `runner.lock`. It does not flag any rainfall file. Rainfall outputs
  will be flagged the same way until M4 is recorded as started.
- **Rainfall `datasetcode`.** It is not established offline: no archived catalogue response exists, and
  the WRIS frontend bundle has no code. The first live step resolves it from
  `POST /DataSet/DataSetList`, the method the legacy pilot used for `GWATERLVL`. If the catalogue is
  ambiguous, the run stops before any data request with exit 4. Setting `source.dataset_code` from that
  evidence then unblocks it.

## 8. Pending tasks
- Live collection, after groundwater finishes and the user approves.
- Independent review, per CLAUDE.md, if the user wants M4 COMPLETED.

## 9. Next recommended action
1. Wait until `--check-groundwater` exits 0.
2. Set the approval in `config/rainfall_four_state_queue.json`.
3. Run the one command; `--status` shows progress.

## 10. Changes requiring independent review
- The empty-confirmation and splitting policy mirrors M2's choices.
- The rainfall code is copied from the groundwater contract, not imported.

## Reuse for Level 3 (evapotranspiration)
The OpenAPI lists `POST /Dataset/Evapo Transpiration` with the same parameters and master lists.
These modules are dataset-agnostic and can be reused with a new config:
- `rainfall_contract.py` (envelope classifier and catalogue selection; ET would use match term "evapotranspiration");
- `rainfall_client.py`, `rainfall_checkpoint.py` and `rainfall_guard.py`;
- the discovery, window and pagination logic in `rainfall_collector.py`;
- `rainfall_coverage.py`.

Only the endpoint, the description match, the paths and the row-specific checks change. ET's source
resolution is not verified, so it must be inspected before Level 3 is planned.
