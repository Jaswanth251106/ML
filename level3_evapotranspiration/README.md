# Level 3 — Evapotranspiration (M5)

A resumable India-WRIS ET collector for Madhya Pradesh, Odisha, Rajasthan and Tamil Nadu. It collects
from 2020-01-01 to 2026-11-30, capped at the last completed month. Its code, checkpoint, raw archive,
logs and outputs are separate. It imports nothing from `level1_groundwater` or `level2_rainfall`.

## Commands (from `E:\classification`)
```powershell
# run, or resume after any interruption
.\.venv\Scripts\python.exe -B level3_evapotranspiration\collect_et.py --queue config\et_four_state_queue.json
# progress (no request)
.\.venv\Scripts\python.exe -B level3_evapotranspiration\collect_et.py --queue config\et_four_state_queue.json --status
# may ET start? (read-only; exit 0 = yes, 3 = groundwater active or rainfall not finished)
.\.venv\Scripts\python.exe -B level3_evapotranspiration\collect_et.py --queue config\et_four_state_queue.json --check-predecessors
# rebuild the dataset and reports offline
.\.venv\Scripts\python.exe -B level3_evapotranspiration\collect_et.py --queue config\et_four_state_queue.json --export
# tests (offline)
.\.venv\Scripts\python.exe -B -m unittest discover -s level3_evapotranspiration/tests -t . -v
```
A live request is sent only when all three of these hold:
1. `live_collection_approval.approved` is `true` in the queue file. One approval covers the whole scope.
2. No groundwater runner is active.
3. The rainfall progress file reports `FINISHED` and no rainfall collector is running.

The order is groundwater, then rainfall, then ET. `--wait-for-predecessors` polls read-only until the
first two have finished. To stop safely, create `logs\et_collection\STOP` or press Ctrl+C once.

## Source contract and evidence
| Item | Value | Evidence |
|---|---|---|
| Endpoint | `POST https://indiawris.gov.in/Dataset/Evapo Transpiration` (operation `getevapoTranspirationByState`) | Archived OpenAPI |
| Parameters (query) | stateName, districtName, agencyName (example `NRSC VIC MODEL`), startdate, enddate (YYYY-MM-DD), download=false, page (from 0), size (at most 1000) | Archived OpenAPI |
| Auth | None | Archived OpenAPI and the legacy run |
| Rows | `{stateName, stateCode, districtName, date, dataValue}`: one value per district, agency and date. No unit, station or coordinate fields | 1,584 legacy responses (`E:\Aqua`, read-only) |
| Window overrun | The source also returns the day after `enddate` | 1,547 of 1,547 out-of-window legacy rows |
| No-data answer | `{statusCode: 500, message: "Data NOT Fetch", data: []}`. The generic "No data found…" envelope is also accepted | 322 legacy responses |
| Dataset code | Taken at run start from `POST /DataSet/DataSetList`; the exact "evapotranspiration" match is used. Other ET-like rows are recorded and reported, never merged | The method the legacy pilot used for `GWATERLVL` |
| Unit | **Not supplied by the source.** Kept as `null`; never assumed | The M1 audit marks the unit and actual-vs-reference ET UNVERIFIED |

## How it collects
1. **Discovery.** Catalogue, then the state list, then districts per state, then agencies or products
   per district. A request unit is one (state, district, agency).
2. **Calibration.** It runs once and is recorded. It requests Chennai / NRSC VIC MODEL for all of 2024
   and checks that the archived values for 2024-02-02 (0.13) and 2024-02-03 (0.16) come back.
   - If they do, calendar-year windows are used: about 367 rows, so one page.
   - If not, the legacy-verified 31-day span is used, with calendar-month windows.
   - If neither returns the values, the run stops with exit 4.
3. **Long window with no data.** A no-data answer on a window longer than 31 days is not taken as
   empty: the window is re-checked month by month. A window of 31 days or less becomes
   CONFIRMED_EMPTY only after 2 identical answers. Different answers send it to REVIEW_REQUIRED.
4. **Row accounting.** Each row is counted as in-window, end+1 or other. Only in-window rows are saved
   and exported, so the end+1 row never duplicates the next window's first day. Raw responses stay
   complete.
5. **Pagination and retries.** Pagination, splitting on unstable pages, retries, outage cool-down,
   the disk reserve, the single-writer lock and the STOP file work as in Level 2.

## Outputs
| Path | Content |
|---|---|
| `data/checkpoints/evapotranspiration.sqlite` | Checkpoint and request ledger |
| `data/raw/evapotranspiration/collection/` | Every response (`.json.gz`) and its `.meta.json` |
| `data/processed/evapotranspiration/collection/partitions/state=<S>/year=<Y>/*.jsonl.gz` | Provenance plus the verbatim `record` |
| `data/audit/m5/et_four_state_coverage.csv`, `et_district_coverage.csv`, `et_monthly_coverage.csv`, `et_yearly_coverage.csv`, `et_product_coverage.csv`, `et_missing_data.csv`, `et_unresolved.csv` | Coverage and missing dates, each with a reason |
| `data/audit/et_four_state_progress.json`, `data/audit/et_four_state_summary.json` | Progress and the final summary |
| `logs/et_collection/` | Run logs, the lock file and the STOP file |

No value is converted, interpolated, aggregated or zero-filled. Mapping to firkas or assessment units
belongs to M7.

## Legacy data (read-only, for cross-checking only)
`E:\Aqua\data\raw\india_wris\evapotranspiration` holds 46,436 Tamil Nadu district-day values from
2021-01-01 to 2025-06-30, for 37 districts. Its status there is "partial": 314 windows answered
"Data NOT Fetch" and 1,674 were never attempted. It is not imported.
