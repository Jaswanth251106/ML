# Report A — Final Groundwater Deduplication

**Date:** 2026-12-09 (IST)  
**Export Manifest:** [export_manifest.json](file:///e:/classification/data/processed/groundwater/reconciled_five_state_v1_20261209_v1/export_manifest.json)

## 1. Input & Deduplication Accounting (Exact)
- **MAIN (`groundwater.sqlite`, `24,155` windows):** `29,206,103` readings
- **R01 (`groundwater_revisit_R01.sqlite`, `1` window):** `1,210` readings
- **R02 (`groundwater_revisit_R02.sqlite`, `358` windows):** `481,241` readings
- **Total input readings:** `29,688,554`
- **MAIN internal duplicates removed:** `1,365,329` (`110,695` MP + `39,784` Odisha + `1,214,850` Rajasthan)
- **Cross-checkpoint duplicates removed:** `105,749` (`208` MP + `105,541` Rajasthan)
- **Revisit internal duplicates removed:** `9,146`
- **Conflicting observations quarantined:** `627` (all Rajasthan, saved in `quarantined_conflicts.csv.gz`)
- **Ambiguous observations quarantined:** `0` (`quarantined_ambiguous.csv.gz`)
- **Final accepted unique observations:** **`28,207,703`** (`accounting_check_passed: true`)

## 2. State-Wise Accepted Observations

| State | Accepted Observations | MAIN Internal Dups | Cross-CP Dups | Conflicts | Unique Stations | Canonical Districts |
|---|---:|---:|---:|---:|---:|---:|
| Madhya Pradesh | 6,967,963 | 110,695 | 208 | 0 | 7,886 | 52 |
| Odisha | 5,650,810 | 39,784 | 0 | 0 | 3,186 | 30 |
| Rajasthan | 4,361,751 | 1,214,850 | 105,541 | 627 | 11,091 | 34 |
| Tamil Nadu | 9,085,533 | 0 | 0 | 0 | 3,407 | 34 |
| Kerala | 2,141,646 | 0 | 0 | 0 | 2,773 | 15 |
| **Total** | **28,207,703** | **1,365,329** | **105,749** | **627** | **28,343** | **165** |

## 3. Observation Identity Rules
Deduplicated on `(state, agencyName, stationCode, dataTime, datatypeCode, dataAcquisitionMode, unit)` using 16 MD5-sharded disk buckets per state. Rows missing `stationCode` or `dataTime` are quarantined as ambiguous; matching keys with agreeing `dataValue` (`|v1 - v2| < 1e-9`) are deduplicated while preserving source references; disagreeing values are quarantined in `quarantined_conflicts.csv.gz` and the retained row is flagged `CONFLICT_FLAGGED`.
