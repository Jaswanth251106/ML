# Independent Verification Report — Step 3: Environmental Data Readiness

- **Verification Session:** Fresh independent review (`ADR-0013`), strictly read-only on all Step 3 code, outputs, checkpoints, `ADR-0017`, and `MILESTONES.md`.
- **Date (local, with UTC offset):** 2026-12-10T12:05:00+05:30
- **Verdict:** **CONDITIONAL PASS — usable only under stated scientific and operational restrictions.**

---

## 1. Overall Verdict
**CONDITIONAL PASS.** All Step 3 accounting totals (`28,207,703` reconciled GWL rows; `67,658,887 = 57,565,887 + 10,038,000 + 55,000` rainfall rows; `55` `REVIEW_REQUIRED` windows = `50` TN + `5` KL; `0` active collector processes) independently reproduce. However, independent verification identified **four scientific/operational defects** that must be restricted or corrected before Step 4 feature integration:
1. **`step3_env_qa.py` Elevation Outlier Threshold Defect (`Blocks elevation-only features until fixed`):** Applied `abs(v) > 500` uniformly to both `DEPTH` (`GGZ`/`HGZ`) and `ELEVATION` (`MS4`/`MSL`), misclassifying valid >500 m AMSL elevations (`372,576` `MS4` + `201` `MSL`) as outliers.
2. **GWL `GGZ` Sign Heterogeneity (`Restricts GWL depth features to sign-verified normalization`):** Sampling MP 2024 `GGZ` (`madhya_pradesh_2024.csv.gz`) found `121,096` negative + `67` positive (`Madhya Pradesh GW`) and `53,824` negative + `5` zero + `227` positive (`CGWB`); blind `abs(value)` risks masking artesian/above-ground or reversed-sign readings.
3. **Rainfall `MPS` Differing-Value Duplicates (`Blocks raw (stationCode, date) dedup; requires conflict quarantine`):** Sampling MP 2022 `MPS` (`59,180` unique `(stationCode, date)` pairs) found `30,413` same-value duplicates **and `3,767` differing-value duplicates** (mixed `Manual`/`Telemetric` or multi-agency/timestamp rows).
4. **Rainfall Final Export Incomplete (`Blocks TN/KL rainfall export; MP/OD/RJ readable from raw archives`):** All `7` Rajasthan `.jsonl.gz` files (`2020–2026`) in `partitions.__building__` are truncated (`EOFError` — unclosed gzip handles), though `0` source data is lost in `rainfall.sqlite` / `data/raw/rainfall/`.

---

## 2. Environmental Source Inventory
Independently verified from `export_manifest.json`, `rainfall.sqlite` (`mode=ro`), `et_four_state_summary.json`, `data/audit/nwdp/coverage_summary.json`, and `data/processed/manual/summary.json`:
- **India-WRIS GWL (`reconciled_five_state_v1_20261209_v1`):** `28,207,703` accepted rows (`35` partitions, `28,343` stations, `165` districts, `2020-01-01..2026-10-31`). **Usable with datum/sign/mode restrictions.**
- **India-WRIS Rainfall (`RAINF`):** `67,658,887` downloaded / `57,565,887` `COMPLETE` (`36,354,512` in MP/OD/RJ). **Staging export truncated; `MPS` conditionally usable after conflict-aware dedup.**
- **India-WRIS ET (`NRSC VIC MODEL`):** `319,173` rows (`2020-01-01..2025-06-30`). **`SCIENTIFIC_DEFINITION_UNVERIFIED` — blocks mandatory pilot use; allows optional experiment only.**
- **NWDP Bulk:** GWL `94,057,464` (`123,306` M8-manual conditionally usable only with dedup/conflict quarantine); Rainfall `11,369,098` (**excluded — zeros absent**).
- **Local `manual/`:** GWL `4,996,219`, RF `712,703` (**excluded — telemetric duplicates of NWDP**).

---

## 3. GWL Datum and Sign Validation
- `GGZ` (`26,847,128`) + `HGZ` (`174,871`) = `27,021,999` depth rows; `MS4` (`1,176,624`) + `MSL` (`9,080`) = `1,185,704` elevation rows.
- **Sign Verdict: CONDITIONAL PASS.** Most `GGZ` values are negative (`25,774,676`), but positive `GGZ` readings exist in both `CGWB` (`227` in MP 2024 sample) and `Madhya Pradesh GW` (`67` in sample). Step 4 must apply per-station/agency sign validation and flag positive `GGZ` readings rather than blind `abs(value)`.

---

## 4. GWL Depth / Elevation Outlier Review
- **Defect Confirmed:** `step3_env_qa.py` line 82 uses `abs(v) > 500 or v in (-999.0, -999.999, 999.0)` for **both** depth and elevation, producing `372,576` `MS4` and `201` `MSL` "outliers". Since `MS4`/`MSL` are AMSL elevations (where `>500 m` is physically normal across MP/Rajasthan plateaus), `abs(v) > 500` is invalid for elevation. **Blocks `MS4`/`MSL` outlier filtering until datum-specific bounds are implemented.**

---

## 5. Manual / Telemetric Station Identity
- `Manual` (`371,221`) vs. `Telemetric` (`27,836,482`) `overlap_stations = 0` reflects **zero identical `station_code` strings** across modes—it does **not** prove physically distinct wells (different agencies/modes use separate code namespaces). Keep modes strictly separate in Step 4.

---

## 6. Conflict Exclusion
- `627` Rajasthan `CONFLICT_FLAGGED` rows in `quarantined_conflicts.csv.gz` remain excluded from accepted GWL features.

---

## 7. H12 GWL Coverage
- Verified H12 windows (`2022`: `2020-04-01..2021-03-31` through `2025`: `2023-04-01..2024-03-31`).
- **Seasonal definition discrepancy:** `step3_env_qa.py` uses `Mar–May` pre-monsoon (matching `forecasting_specification.json`), whereas experimental H0 M8 used `Apr–Jun`; Step 4 must lock one consistent definition (`Mar–May` recommended for `31 March` cutoff).
- **2-reading Manual sensitivity:** Remains **unapproved** (requires operator decision `S3-D4`); `>=4` remains the primary gate, which leaves MP `2022` (`19` stations) and `2025` (`0` Manual `>=4`) sparse.

---

## 8. Rainfall Row Accounting
Independently reproduced from `rainfall.sqlite` (`mode=ro`):
- `pages`: `97,721` pages, **`67,658,887`** records (`131` `within_page_duplicates`).
- `windows`: `COMPLETE` (`74,153`) = **`57,565,887`** + `SPLIT` (`72,705` parent windows) = **`10,038,000`** + `REVIEW_REQUIRED` (`55`) = **`55,000`** + `CONFIRMED_EMPTY` (`807`) = `0`.
- Sum: `57,565,887 + 10,038,000 + 55,000 = 67,658,887` (exhaustive and mutually exclusive window statuses; `SPLIT` rows are parent-window rows re-fetched in child windows, not proven record-level duplicates without page-level comparison).

---

## 9. Rainfall Export Failure Diagnosis
Independently tested all `21` `.jsonl.gz` files in `partitions.__building__`:
- **All `7` Rajasthan files (`2020–2026`) hit `EOFError`** (unclosed gzip streams from interrupted export at `09:52 IST`); MP and OD `14` files are readable.
- **Zero source data lost:** `rainfall.sqlite` (`57,565,887` `COMPLETE` rows) and `data/raw/rainfall/collection/` are intact.
- **Corrective action:** Run `collect_rainfall.py --export` cleanly (from a read-only snapshot if preserving `rainfall.sqlite` mtime) to produce a complete, atomically renamed `partitions/` directory.

---

## 10. `MPS` Source Validity
- `MPS` (`MANUAL-Rainfall - SRG`, `2,707,360` MP+OD+RJ rows: `2,396,282` `0.0 mm`, `311,078` positive, `0` negative, `0` null) records explicit dry days (`0.0 mm`).

---

## 11. Rainfall Deduplication (Critical Finding)
- Independent check of MP 2022 `MPS` (`rainfall_Madhya_Pradesh_2022.jsonl.gz`) found **`59,180` unique `(stationCode, date)` pairs**, **`30,413` same-value duplicates**, and **`3,767` differing-value duplicates**.
- **Restriction (`Blocks naive (stationCode, date) dedup`):** Step 4 **must** key rainfall deduplication on `(agency, acquisition_mode, stationCode, dataTime)` and quarantine differing `(stationCode, date)` values rather than silently dropping them.

---

## 12. Rainfall Product Contracts
- `GPC` (`11,995,778`) and `IPC` (`4,325,753`) are accumulated counters without validated reset rules (**excluded from daily sums**).
- `GPR` (`10,971,256`, `16` negatives) and `MPM` (`6,353,662`, `336` negatives) are unverified-interval telemetry (**excluded from daily sums**).
- `MPA` (`703` rows) is negligible.

---

## 13. 80% / 90% / 95% Coverage Sensitivity
- Reproduced `Odisha 2022 MPS`: `105` (`>=80%`) / `38` (`>=90%`) / `12` (`>=95%`) out of `134` stations.
- **Leap-year note:** `step3_env_qa.py` used a fixed `365`-day denominator (`292/329/347`), whereas `2025` H12 (`2023-04-01..2024-03-31`) has **`366` days** (`293/330/348`).
- `>=90%` remains **provisional** (not yet operator-approved); `80%` sensitivity is recommended for Odisha `2022` (`Blocks unreviewed 80% adoption`).

---

## 14. Fifty-Five Unresolved Rainfall Windows
- Independently verified in `rainfall.sqlite` (`mode=ro`): **`50` Tamil Nadu + `5` Kerala** (`0` in MP/OD/RJ), all 1-day `unstable pagination: page 1 repeats earlier rows at minimum span 1 day(s)` (`1,000` rows each). Remain excluded.

---

## 15. ET Source Definition
- `319,173` rows (`2020-01-01..2025-06-30`) retained as **`SCIENTIFIC_DEFINITION_UNVERIFIED`** (disabled in mandatory pilot; optional experimental variant only).

---

## 16. NWDP Overlap Claims
- `123,306` M8-manual GWL rows (`10,583` station-day overlaps with WRIS; `574` differing values) represent coordinate-rounded (`4` decimals) spatial/temporal matches, not proven identical agency station IDs. Remain **conditionally usable** only with conflict quarantine; `manual/` telemetry remains excluded.

---

## 17. H12 Pilot Environmental Feasibility
- Separate GWL and `MPS` station counts confirm non-empty coverage in MP/OD/RJ (`2022–2025`), with strongest joint availability in `2024` and sparse `>=4` Manual GWL in MP `2022` (`19`) / `2025` (`0`) and `MPS >=90%` in OD `2022` (`38`). Actual `BLOCK`-joined counts remain **UNKNOWN** until Step 4.

---

## 18. Test Results
- `.\.venv\Scripts\python.exe -m unittest discover -s offline_followup/tests -t . -q` -> **58 tests in 0.349s, OK (exit 0)**.
- **Coverage gaps in `test_step3_env_qa.py`:** Only 3 bundled test methods; lacks tests for elevation `>500 m`, leap-year `366`-day denominators, agency-qualified station IDs, and differing-value rainfall duplicate quarantine.

---

## 19. Original-Data Preservation
- `rainfall.sqlite` opened strictly `mode=ro`; `R01` & `R02` SHA256 hashes verified unchanged (`MATCH=True`). (`groundwater.sqlite` hash differs from the Dec 9 `export_manifest.json` snapshot due to pre-Step-3 activity on Dec 10 morning; untouched during Step 3.)

---

## 20. Remaining Operator Decisions
`S3-D1` through `S3-D8` in `docs/handoffs/AQUAVIZ_STEP3_DECISION_REGISTER.md` (especially `MPS` approval, `>=90%` vs `80%` OD-2022 sensitivity, `>=2` Manual GWL sensitivity, and offline rainfall export finalization).

---

## 21. Required Corrective Implementation Tasks Before Step 4
1. Fix `step3_env_qa.py` elevation bounds (separate `MS4`/`MSL` AMSL bounds from `GGZ`/`HGZ` depth bounds).
2. Add `366`-day leap-year denominator for `2025` H12 (`2023-04-01..2024-03-31`).
3. Implement conflict-aware `(agency, acquisition_mode, stationCode, date)` deduplication for `MPS` (quarantining differing values).
4. Finalize the five-state rainfall export cleanly (replacing truncated `partitions.__building__`).
5. Expand `test_step3_env_qa.py` to cover these 4 fixes.

---

## 22. Step 4 Readiness & Limitations
**CONDITIONAL PASS — Step 4 may proceed ONLY for a restricted `GWL (DEPTH GGZ+HGZ, sign-verified) + Rainfall (MPS, conflict-quarantined)` H12 pilot in MP, OD, and RJ** once the 4 corrective tasks above (or their equivalents inside Step 4's feature builder) are implemented and operator decisions `S3-D1..S3-D4` are confirmed. `MS4`/`MSL` elevation features, `GPC`/`GPR`/`MPM`/`IPC` rainfall, `ET`, and TN/KL exports remain **blocked** from mandatory pilot features until resolved.
