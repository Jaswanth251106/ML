# Handoff Report — M5: Evapotranspiration Collection (Level 3, four states)

## 1. Summary
- **Milestone ID:** M5, narrowed by the user's brief of 2026-12-03 to Madhya Pradesh, Odisha,
  Rajasthan and Tamil Nadu
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date and time:** 2026-12-03 (+05:30)
- **Resulting milestone status:** implementation complete; collection not started.
  - No live ET request was sent.
  - `MILESTONES.md` and `config/project.json` are unchanged: the running groundwater gate reads
    `project.json`.
  - CLAUDE.md requires independent verification before a milestone is COMPLETED, and that has not
    happened.

## 2. Files created
| Path | Purpose |
|---|---|
| `config/et.json` | Source contract and evidence, calibration values, pacing, storage, predecessor guard |
| `config/et_four_state_queue.json` | Scope (4 states, 2020-01-01 to 2026-11-30) and the one-time approval (`approved: false`) |
| `level3_evapotranspiration/collect_et.py` | Single runner: run/resume, `--status`, `--check-predecessors`, `--export`, `--wait-for-predecessors`, `--max-requests` |
| `level3_evapotranspiration/src/et_contract.py` | Strict envelope; the `NO_DATA_ET` ("Data NOT Fetch") kind; row checks; in-window/end+1/other split; catalogue selection that keeps distinct products apart |
| `level3_evapotranspiration/src/et_collector.py` | Discovery, calibration, year or month planning, long-window no-data re-checked month by month, pagination, splitting |
| `level3_evapotranspiration/src/et_coverage.py` | Progress, status, partitions, and the 7 coverage and missing-data CSVs |
| `level3_evapotranspiration/src/et_checkpoint.py`, `et_client.py`, `et_config.py`, `et_guard.py` | Adapted copies of the Level 2 modules (in-window saved counts, `window_notes`, rainfall-order gate) |
| `level3_evapotranspiration/tests/fake_et.py`, `tests/test_et_collector.py` | Offline fake modelled on the archived responses, plus 16 tests |
| `level3_evapotranspiration/__init__.py`, `src/__init__.py`, `tests/__init__.py` | Package markers |

## 3. Files modified
| Path | Change |
|---|---|
| `level3_evapotranspiration/README.md` | Rewritten: commands, contract with evidence, behaviour, outputs |

No groundwater or rainfall file was modified; the Level 2 files keep their earlier timestamps.

## 5. Commands executed
```text
unittest discover -s level3_evapotranspiration/tests -t .        -> Ran 16 tests, OK
collect_et.py --queue config\et_four_state_queue.json --status   -> no checkpoint; GW ACTIVE (PID 27900); RAINFALL NOT_FINISHED; ET MAY START: NO
collect_et.py --queue config\et_four_state_queue.json            -> REFUSED, not approved, no request sent (exit 2); no checkpoint, log or raw folder created
tools\verify_m0.py                                               -> sources compile; the one FAIL is groundwater-only files (unchanged from M4)
Read-only profiling of E:\Aqua ET archive (scripts in the session scratchpad)
```

## 6. Tests performed and actual results
| Test | Result |
|---|---|
| Parsing: OK, generic no-data, "Data NOT Fetch", malformed no-data, rows, wrong state | PASS |
| Catalogue: exact ET code, other ET-like rows recorded, ambiguity blocks | PASS |
| Date windows; in-window/end+1/other classification | PASS |
| End-to-end year policy: 730 rows exported, no end+1 duplicates, null kept, no unit invented, all 7 reports | PASS |
| No data on a long window → checked month by month → 12 CONFIRMED_EMPTY months | PASS |
| Year span refused → month policy (≤31 days) | PASS |
| Calibration mismatch → BLOCKED before any window is planned | PASS |
| Resume: no completed page requested twice; discovery and calibration not repeated | PASS |
| 503 → FAILED, never empty; conflicting no-data answers → REVIEW_REQUIRED | PASS |
| Independence: own checkpoint, no imports from Level 1/2; closed transport; the groundwater handover regex never matches `collect_et.py` | PASS |
| Order gate (rainfall NOT_FINISHED, FINISHED or ACTIVE; read-only flags ignored); single-writer lock; CLI refusal | PASS |

## 7. Blockers
None for the implementation. Before live collection:
- Groundwater must finish.
- Rainfall must report FINISHED.
- The user must approve the queue.

## 8. Remaining source-contract uncertainties (resolved or reported by the run, never guessed)
- **ET dataset code:** resolved from the catalogue at run start. If it is ambiguous, the run stops
  with exit 4 and lists the catalogue.
- **Window span:** year or month, settled by calibration.
- **Unit, and actual vs reference ET:** not supplied by the source, so both stay UNVERIFIED.
- **ET coverage of Madhya Pradesh, Odisha and Rajasthan:** UNKNOWN. Legacy evidence covers Tamil Nadu
  only. Coverage is reported from the source's own lists.
- **Meaning of "Data NOT Fetch":** a no-data answer according to the archive, but confirmed twice and
  reported separately as `NO_DATA_ET`.

## 9. Next recommended action
1. Run groundwater to the end.
2. Run rainfall to the end.
3. Check that `collect_et.py --check-predecessors` exits 0.
4. Set the approval.
5. Run the one command.

## 10. Changes requiring independent review
- The calibration design and the policy of re-checking a long window month by month after a no-data
  answer.
- Exporting only in-window rows.

---

## 11. Source-contract repair (2026-12-04): the catalogue lists no ET dataset

**Status: still BLOCKED_SOURCE_CONTRACT, on a narrower and precisely stated cause. REVIEW PENDING.** Groundwater,
rainfall, their processes, checkpoints and queues, `MILESTONES.md`, `config/project.json` and
`config/collection_parallel.json` are unchanged.

### 11.1 Cause
- Discovery (§3) assumed an ET `datasetcode` from `/DataSet/DataSetList`, because the master lists
  (`/masterState/StateList`, `/masterDistrict/getDistrictbyState`, `/masterAgency/AgencyListInAnyCase`) are all
  keyed by `datasetcode`.
- Live run 1 (05:38 UTC) archived the catalogue: 11 station datasets (RAINF, WATERLVL, SNOWFALL, WIND, MT_TEMP,
  HUMID, PRESS, SOLAR_RD, DISCHARG, SEDIM, GWATERLVL) and no ET row
  (`discovery/catalogue/20261204T053856_d7d85938ae.json.gz`).
- The ET data endpoint itself takes no dataset code. In the archived OpenAPI document, `getevapoTranspirationByState`
  = `POST /Dataset/Evapo Transpiration` with `stateName, districtName, agencyName, startdate, enddate, page, size`
  (`data/raw/groundwater/m2_sample/responses/openapi/_none/20261202T095229_62e7a8f334c1.body`, sha256 `27d96626…a91f`).
- The test fixture served an exact `ET_TEST` catalogue row, which hid this case.

### 11.2 Changes
| File | Change |
|---|---|
| `level3_evapotranspiration/src/et_contract.py` | `NoCatalogueCode`: raised when the catalogue has 0 exact and 0 ET-like rows; no other dataset's code is ever substituted |
| `level3_evapotranspiration/src/et_collector.py` | records `catalogue_status` = `NOT_LISTED` (`et_dataset_code: null`) from the stored catalogue; `evaluate_probe()`; the block message names the endpoint identity, the probe result and the remaining blocker |
| `level3_evapotranspiration/collect_et.py` | `--contract-probe`: one ET data request, only after the approval, the parallel source-safety gate and the ET lock; shared pacer; one attempt, no retry; at most once per checkpoint (meta `endpoint_identity_probe`) |
| `config/et.json` | `source.endpoint_identity`: operation, path, required query, OpenAPI evidence, M1 ET01 evidence, discovery evidence ("none verified") |
| `level3_evapotranspiration/tests/test_et_source_identity.py` | new: 9 offline tests (real archived catalogue, NOT_LISTED and no silent retry, probe verdicts, one-attempt probe, CLI refusals) |
| `level3_evapotranspiration/tests/test_et_collector.py` | stale assertion repaired: the test assumed the real queue unapproved and no real checkpoint; it now uses an explicit unapproved copy and checks that the real checkpoint is unchanged |

### 11.3 Tests (offline) and the single live probe
- `test_et_source_identity`, `test_et_collector` and `tools.tests.test_parallel_collection`: 57 tests, OK.
- **Probe** (run 2, 05:50:38–05:50:41 UTC, 1 request): VERIFIED.
  - Request: Tamil Nadu / Chennai / NRSC VIC MODEL, 2024-02-01..2024-03-02.
  - Answer: HTTP 200, 32 rows, all for Tamil Nadu / Chennai. The archived values 0.13 (2024-02-02) and 0.16
    (2024-02-03) reproduce.
  - Rows carry `dataValue, date, districtName, stateCode, stateName`: no dataset code and no unit.
  - One row is dated 2024-03-03 (end+1), already handled as out-of-window.
  - Raw: `collection/contract_probe/p0000_20261204T055040_2507ecb2b4.json.gz`.
- **Unit and actual vs reference ET:** remain UNVERIFIED.

### 11.4 Remaining blocker (needs a user decision)
The endpoint identity is verified, but the collector cannot enumerate districts or agencies for ET:
- the master lists require a `datasetcode` and ET has none;
- the only legacy district source is a lokbhavan.tn.gov.in roster plus a spelling probe (M1 C34, NOT REUSABLE),
  for Tamil Nadu only;
- nothing exists for Madhya Pradesh, Odisha or Rajasthan.

A rerun of `collect_et.py` stops at once with `BLOCKED_SOURCE_CONTRACT`. It reuses the stored catalogue (task
`DONE`) and sends no request.

The options are design or scope changes, so they are not implemented:
- (a) authorize probing the master lists without a `datasetcode`;
- (b) use official LGD district names as candidates, each confirmed by the ET endpoint, where an unresolved name is
  reported and never treated as empty;
- (c) a Tamil Nadu-only ET scope based on the legacy evidence.

The agency (`NRSC VIC MODEL`) is verified for Chennai only.
