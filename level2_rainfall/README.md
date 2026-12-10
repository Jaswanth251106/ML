# Level 2 — Rainfall (M4)

A resumable India-WRIS rainfall collector for Madhya Pradesh, Odisha, Rajasthan and Tamil Nadu. It
collects from 2020-01-01 to the last completed calendar month. It is separate from groundwater: it has
its own code, checkpoint, raw archive, logs and outputs, and it imports nothing from `level1_groundwater`.

## Commands (from `E:\classification`)
```powershell
# run, or resume after any interruption
.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json
# progress (no request)
.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --status
# has groundwater finished? (read-only; exit 0 = finished, 3 = still active)
.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --check-groundwater
# rebuild the dataset and coverage offline
.\.venv\Scripts\python.exe -B level2_rainfall\collect_rainfall.py --queue config\rainfall_four_state_queue.json --export
# tests (offline)
.\.venv\Scripts\python.exe -B -m unittest discover -s level2_rainfall/tests -t . -v
```
The run sends a live request only when both of these hold:
1. `live_collection_approval.approved` is `true` in the queue file. One approval covers the whole scope.
2. No groundwater runner is active.

To stop safely, create `logs\rainfall_collection\STOP` or press Ctrl+C once. Run the same command to resume.

## Source contract
- **Data endpoint:** `POST https://indiawris.gov.in/Dataset/RainFall`. Query parameters: stateName,
  districtName, agencyName, startdate, enddate (YYYY-MM-DD, inclusive), download=false, page (from 0),
  size (at most 1000). No authentication. Evidence: the archived India-WRIS OpenAPI document (operation
  `getRainF`).
- **Response envelope:** `{statusCode, message, data}`. "No data" is statusCode 500 with
  "No data found for the given criteria." and `data: []`. The envelope is classified strictly.
- **Rows:** station observations (stationCode, stationName, latitude, longitude, agencyName, state,
  district, basin, tributary, tehsil, datatypeCode, description, dataValue, dataTime, unit, ...).
  `datatypeCode` separates the products. The legacy CWC pages show MPM (telemetry), MPS (manual
  standard rain gauge) and IPC (accumulated). Every product is kept, and every row is kept verbatim.
- **Geography:** read from rainfall master lists keyed by the rainfall `datasetcode`. That code is taken
  at run start from the source catalogue `POST /DataSet/DataSetList`, where exactly one row must
  describe rainfall. If the match is ambiguous or missing, the run stops with BLOCKED_SOURCE_CONTRACT
  (exit 4) and lists the catalogue. Nothing is guessed.

## How it collects
- Discovery: catalogue, then the state list, then districts per state, then agencies per district. A
  request unit is one (state, district name, agency name). Districts that share a name are requested
  once, and their source IDs are kept as aliases.
- Each unit gets calendar-year windows. A later run adds windows for new months only.
- Windows are paged with `size=1000`. A window is split in half when either of these happens:
  - pagination is unstable (a repeated page or a repeated row);
  - it needs more than 20 pages.

  The parent's pages are kept as evidence. At a one-day window the split stops and the window goes to
  REVIEW_REQUIRED.
- A window is CONFIRMED_EMPTY only after two identical "no data" envelopes. Errors are never treated
  as empty.
- Window statuses: PENDING, PARTIAL, COMPLETE, CONFIRMED_EMPTY, REVIEW_REQUIRED, FAILED, SPLIT.
- Requests are sequential at 0.5 per second or less, over one keep-alive HTTPS connection.
- Retries are bounded (4 attempts) with backoff, and `Retry-After` is honoured.
- On a source outage the collector cools down. If the outage persists, it stops safely.
- It stops safely when free disk space drops below the reserve, and on 401/403.

## Outputs
| Path | Content |
|---|---|
| `data/checkpoints/rainfall.sqlite` | Checkpoint and request ledger |
| `data/raw/rainfall/collection/` | Every response body (`.json.gz`) and its `.meta.json`, never overwritten |
| `data/processed/rainfall/collection/partitions/state=<S>/year=<Y>/*.jsonl.gz` | Provenance plus the verbatim source `record` |
| `data/audit/m4/rainfall_four_state_coverage.csv`, `rainfall_district_coverage.csv`, `rainfall_monthly_coverage.csv`, `rainfall_unresolved.csv` | Coverage |
| `data/audit/rainfall_four_state_progress.json`, `data/audit/rainfall_four_state_summary.json` | Progress and the final summary |
| `logs/rainfall_collection/` | Run logs, the lock file and the STOP file |

No value is converted, interpolated, aggregated or zero-filled. `dataTime` strings are naive and are
kept as received. Mapping to groundwater assessment units belongs to M7, and cleaning to M8.
