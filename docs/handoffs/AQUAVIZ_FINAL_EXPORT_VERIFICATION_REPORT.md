# Independent Verification Report — Final Five-State Groundwater Export

**Date:** 2026-12-09 (IST)  
**Role:** Independent verification session (read-only on export, implementation, and checkpoints; per `AGENTS.md` and `ADR-0013`)  
**Export Verified:** [reconciled_five_state_v1_20261209_v1](file:///e:/classification/data/processed/groundwater/reconciled_five_state_v1_20261209_v1/export_manifest.json)  
**Decision:** **CONDITIONAL PASS — Integration permitted only with specified restrictions.**

---

## 1. Export Integrity & Source Preservation
- **Files verified:** `35` gzipped CSV partitions + `2` quarantine files + `export_manifest.json` (`0` unexpected files, `0` missing files, `0` SHA-256 mismatches, `0` header mismatches, `0` row-count mismatches).
- **Source checkpoints unchanged:**
  - `MAIN` (`data/checkpoints/groundwater.sqlite`): `sha256 = c9089b7b78f5326dc2af22eb16b9d86000d70f7604222c5323c23e7935eb6091` (exact match)
  - `R01` (`data/checkpoints/groundwater_revisit_R01.sqlite`): `sha256 = 12c3c71c05e8b3e3d5f1fdd0956c10f6003165fd7a6b81e96d17d0eb52251a24` (exact match)
  - `R02` (`data/checkpoints/groundwater_revisit_R02.sqlite`): `sha256 = fb4e6ca5c236cdd4a0cfca821113bb5cf26851580afdbc6aa88abd9ac5e95302` (exact match)

## 2. Independent Row-Level Accounting & `105,749 vs 89,295` Explanation
- **Total verified rows streamed across 35 partitions:** **`28,207,703`** (`MAIN`: `27,840,147`; `R02`: `366,346`; `R01`: `1,210`).
- **Removals & Quarantines:** `1,365,329` `MAIN` internal duplicates + `105,749` cross-checkpoint duplicates + `9,146` revisit-internal duplicates + `627` conflicts = `1,480,851`; `28,207,703 + 1,480,851 = 29,688,554` (exact match).
- **Why `105,749` differs from dry-run `89,295`:** The earlier dry-run only compared R02 windows against `MAIN` windows with identical `(start_date, end_exclusive)` bounds. The full exporter pooled all `VERIFIED_COMPLETE` observations per `(state, station_shard)` regardless of window boundaries, catching `+16,454` additional cross-checkpoint duplicates across overlapping split/parent windows (`89,295 + 16,454 = 105,749`).

## 3. State-Wise Coverage, Stations, and Temporal Span
- **Madhya Pradesh:** `6,967,963` rows (`7,886` stations, `52` canonical districts, `2020..2026`)
- **Odisha:** `5,650,810` rows (`3,186` stations, `30` canonical districts, `2020..2026`)
- **Rajasthan:** `4,361,751` rows (`11,091` stations, `34` canonical districts, `2020..2026`)
- **Tamil Nadu:** `9,085,533` rows (`3,407` stations, `34` canonical districts, `2020..2026`)
- **Kerala:** `2,141,646` rows (`2,773` stations, `15` canonical districts, `2020..2026`)
- **Totals:** `28,207,703` rows, `28,343` globally unique stations, `165` canonical districts, `0` missing coordinates, `0` invalid timestamps, `0` Gujarat/out-of-scope rows, `0` unresolved/forbidden window IDs (`CHURU`, `Ramanathapuram`, `85` contradictory empties, `123` Odisha unresolved).

## 4. Quarantine & Scientific Data-Quality Findings (Restrictions for M8)
1. **Incompatible Measurement Datums (`unit = "m"` for all rows):** `27,021,999` rows are depth-below-ground (`GGZ`: `26,847,128`, `HGZ`: `174,871`), whereas **`1,185,704` rows are elevation above mean sea level (`MS4`: `1,176,624`, `MSL`: `9,080`)**. M8 MUST NOT mix `GGZ`/`HGZ` with `MS4`/`MSL` without explicit datum separation/conversion.
2. **Acquisition Modes:** `Manual` (`371,221`) and `Telemetric` (`27,836,482`) must be kept separate in M8 feature engineering (`DATA_POLICY.md`).
3. **Quarantined Conflicts (`627` Rajasthan internal `MAIN` conflicts):** Preserved with both values in `quarantined_conflicts.csv.gz` (`hash_ok: True`), and the `627` retained rows carry `CONFLICT_FLAGGED` in `quality_flags` (`0` ambiguous rows). M8 must handle or exclude `CONFLICT_FLAGGED` rows explicitly.
4. **Remaining Unresolved Gaps:** `123` Odisha windows (`72` `GGZ` + `51` overlapping pages) and `85` contradictory empty windows remain excluded; missingness must not be imputed as zero stress.

## 5. Tests Executed
- `.\.venv\Scripts\python.exe -m unittest level1_groundwater.tests.test_z_reconciled_export level1_groundwater.tests.test_z_unresolved_reconciliation level1_groundwater.tests.test_z_nationwide_report_recovery -v` → **Ran 11 tests, OK**.
