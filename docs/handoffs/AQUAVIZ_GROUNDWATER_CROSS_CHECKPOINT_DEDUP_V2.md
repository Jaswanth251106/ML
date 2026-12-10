# B. Groundwater Cross-Checkpoint Deduplication (v2)

**Date:** 2026-12-09 (IST)  
**Dry-Run Manifest:** [groundwater_dedup_dry_run_v2.json](file:///e:/classification/data/audit/m3/recovery/groundwater_dedup_dry_run_v2.json)

## 1. Canonical Scope & Observation Identity
- **Scope key:** `(state_name, normalize_district(district_name), agency_name, dataset_code, start_date, end_exclusive)` where `normalize_district` applies Unicode-aware `.casefold()` and whitespace collapse while preserving original spellings.
- **Observation key:** `(agencyName, stationCode, dataTime, datatypeCode, dataAcquisitionMode, unit)`. Rows missing `stationCode` or `dataTime` are quarantined as `ambiguous_identities`.

## 2. Dry-Run Results (Five Target States)
- **Windows already represented in `MAIN` (casefold match):** `102` (e.g., `DINDORI`/`Dindori`, `AJMER`/`Ajmer`)
- **New verified windows eligible for reconciliation:** `257` (`256` R02 + `1` R01)
- **`MAIN` 5-state verified total (checkpoint sum):** `29,206,103`
- **`R01`-only unique observations:** `1,210`
- **`R02`-only unique observations:** `391,946`
- **Exact duplicates with `MAIN`:** `89,295` (`391,946 + 89,295 = 481,241` R02 total)
- **Conflicting observations:** `0`
- **Ambiguous identities:** `0`
- **Unique 5-state total after R01/R02 deduplication:** **`29,599,259`** (vs `29,688,554` raw arithmetic sum — `89,295` duplicate readings prevented).
