# Handoff Report — ALL-INDIA Level 0 (STOP 2): Data Acquisition & Zonal Features

## 1. Summary
- **Milestone ID:** ALLINDIA_L0_DATA
- **Responsible session:** Implementation session (AquaViz Model 3)
- **Role:** implementation
- **Date and time (IST / UTC):** `2026-12-12T12:10:06+05:30` / `2026-12-12T06:40:06+00:00`
- **Operator Authorization:** STOP 2 approved Option 3 + AP manual NWDP + Karnataka `SubDistrict` (`TALUK`) & pending `BM_BLOCK_2017` polygons + offline All-India Level 7C zonal features; India-WRIS Option 1 & Option 2 gap queue **NOT approved / deferred**.
- **Resulting status:** `REVIEW PENDING` (STOP 2 deliverables complete; ready for independent verification & downstream Level 7D modeling)

## 2. Files Created & Modified (Tracked Code / Configs / Docs Only)
| Path | Change | Purpose |
|---|---|---|
| `level_nwdp_bulk/catalogue.py` | Modified | Match `^andhra-pradesh-gw-sf$` in `GW_PACKAGE` regex |
| `level_nwdp_bulk/collect_nwdp.py` | Modified | Optional `--gw-start YYYY-MM-DD` override for historical groundwater normalization |
| `level_nwdp_bulk/pipeline.py` | Modified | Apply `--gw-start` to groundwater resources and re-process files with `rows_before_target > 0` |
| `config/geography_nationwide_config.json` | Modified | Register `BM_SUBDISTRICT_KARNATAKA` BharatMaps layer |
| `level4_geography/nationwide/acquire.py` | Modified | Fetch remaining `BM_BLOCK_2017` states + `BM_SUBDISTRICT_KARNATAKA` cleanly via existing `Fetcher` |
| `level4_geography/nationwide/geometry_check.py` | Modified | Validate `BM_SUBDISTRICT_KARNATAKA` against current Karnataka district polygons |
| `level4_geography/nationwide/build.py` | Modified | Match & certify Karnataka `TALUK` (`LGD_SUBDISTRICT`) polygons from `BM_SUBDISTRICT_KARNATAKA` |
| `level7c_features/allindia_zonal.py` | Created | Compute offline WorldPop 2020, WorldCover 2020/2021 cropland, & IMD 2018-2025 rainfall for every certified unit polygon in India |
| `config/option2_cgwb_gap_queue_deferred.json` | Created | Deferred ready-to-run India-WRIS `agencyName=CGWB` gap queue (not executed; 0 requests sent) |
| `docs/handoffs/ALLINDIA_L0_STOP1.md` | Created | STOP 1 inventory & dry-run handoff report |
| `docs/handoffs/ALLINDIA_L0_DATA.md` | Created | Final STOP 2 coverage, tiers, resource usage, and gap report |

**Git-ignored data / audit outputs built (not committed):**
- `data/audit/allindia_level0/plan.json` (STOP 1 plan)
- `data/raw/nwdp/` (`andhra-pradesh-gw-sf`, `38,002,140` bytes, SHA-256 archived, read-only) & `data/processed/nwdp/groundwater/partitions/` (`106,910,635` normalized rows incl. pre-2020)
- `data/raw/geography/nationwide/bharatmaps/` (`10` `BM_BLOCK_2017` states + `BM_SUBDISTRICT_KARNATAKA`, SHA-256 sidecars) & `data/processed/geography/nationwide/label_geography_crosswalk.csv` (`12,150` `GEOMETRY_CERTIFIED` unit-year rows)
- `data/processed/level7c/allindia_certified_zonal_features.csv` (`2,779` unique certified polygons, `1.29 MB`, SHA-256 `139974e19b407166cb4476757f045633c30ac3363df19fc20fef9179249eb47b`)

## 3. Requests, Storage Used, and System Status
| Source / Operation | Requests Made | Bytes / GB Downloaded | Local Disk & Integrity Result |
|---|---:|---:|---|
| NWDP (`--discover` + `andhra-pradesh-gw-sf`) | `2` | `48.44 MB` (`0.047 GB`) | `collect_nwdp.py --verify`: `867/867 OK`, `PASS`; normalized `251,967` AP rows + `169` files incl. all `7.83M` pre-2020 GW rows |
| BharatMaps (`collect_nationwide_geography.py`) | `116` (`116` downloaded, `0` cached metadata/checks) | `134.92 MB` (`0.1318 GB`) | `10` pending `BM_BLOCK_2017` states (`2,135` features) + `BM_SUBDISTRICT_KARNATAKA` (`230` features); `0` overwrites |
| India-WRIS (Option 1 & Option 2 queue) | **`0`** | **`0 GB`** | Deferred by operator decision -> saved in `config/option2_cgwb_gap_queue_deferred.json` |
| **STOP 2 Network Total** | **`118`** | **`0.1791 GB`** (`183.36 MB`) | Net `E:` disk used across STOP 2 (incl. compressed GW partitions & zonal CSV): `1.09 GB` (`42.83 GB` free remaining of `125.80 GB`) |

## 4. Final All-India 36-State / UT Coverage Table
- **NWDP Normalized Totals (`bulk_collection_summary.json`):** Groundwater = `106,910,635` rows (`248 NORMALIZED`, `48 NO_DATA_ROWS`, `13 UNSUPPORTED_SCHEMA`, `rows_before_target=0`); Rainfall = `11,396,265` rows (`422 NORMALIZED`, `50 NO_DATA_ROWS`).
- **Static Rasters:** WorldCover 2020 (`64/64` tiles) + WorldCover 2021 (`64/64` tiles) + WorldPop 2020 (`1 km UNadj`) + IMD `0.25°` (`2018-2025` daily) aggregated across all **`2,779` unique certified unit polygons** in `data/processed/level7c/allindia_certified_zonal_features.csv` (**`0` unresolved geometry lookups**).

| State / UT | Tier | Groundwater (WRIS rec / NWDP man+tel, years, man-latest) | Rainfall (WRIS obs / NWDP rows / IMD d/b) | LandCover & Population Zonal | Polygons (cert units in Level 7C / cert rows in latest yr) | Latest Labels (Yr, Units, Type) |
|---|---|---|---|---|---|---|
| Andaman And Nicobar Islands | Tier A | WRIS:306 / NWDP:1,644+0 (2013-2023, man:2023-04-30) | 0 / 342 / IMD 3d,9b | WC20+21 & WP20 (1 unit polys) | 1 unique (1/9 rows in 2025) | 2025: 9 (BLOCK) |
| Andhra Pradesh | Tier C | WRIS:104,704 / NWDP:557,975+3,739,455 (1994-2026, man:2026-05-01) | 0 / 148,523 / IMD 28d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/679 rows in 2025) | 2025: 679 (MANDAL) |
| Arunachal Pradesh | Tier A | WRIS:0 / NWDP:1,016+17,796 (1996-2026, man:2024-01-31) | 0 / 140,997 / IMD 27d,125b | WC20+21 & WP20 (9 unit polys) | 9 unique (9/42 rows in 2025) | 2025: 42 (BLOCK) |
| Assam | Tier A | WRIS:0 / NWDP:19,906+220,511 (1996-2026, man:2024-01-31) | 0 / 218,369 / IMD 35d,232b | WC20+21 & WP20 (97 unit polys) | 97 unique (97/245 rows in 2025) | 2025: 245 (BLOCK) |
| Bihar | Tier A | WRIS:0 / NWDP:40,547+2,668,596 (1996-2026, man:2023-12-10) | 0 / 190,975 / IMD 38d,534b | WC20+21 & WP20 (392 unit polys) | 392 unique (354/535 rows in 2025) | 2025: 535 (BLOCK) |
| Chandigarh | Tier A | WRIS:0 / NWDP:1,320+81,988 (1996-2026, man:2024-01-01) | 0 / 1,437 / IMD 1d,0b | WC20+21 & WP20 (1 unit polys) | 1 unique (1/1 rows in 2025) | 2025: 1 (UT) |
| Chhattisgarh | Tier A | WRIS:0 / NWDP:146,778+1,182,380 (1974-2026, man:2025-01-10) | 0 / 370,990 / IMD 33d,146b | WC20+21 & WP20 (110 unit polys) | 110 unique (102/146 rows in 2025) | 2025: 146 (BLOCK) |
| Delhi | Tier C | WRIS:39 / NWDP:9,858+466,275 (1996-2026, man:2022-11-30) | 0 / 4,150 / IMD 13d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/34 rows in 2025) | 2025: 34 (TEHSIL) |
| Goa | Tier C | WRIS:0 / NWDP:4,193+260,034 (2005-2026, man:2024-08-25) | 0 / 23,962 / IMD 3d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/12 rows in 2025) | 2025: 12 (TALUK) |
| Gujarat | Tier C | WRIS:3,429 / NWDP:128,294+12,593,889 (1991-2026, man:2023-08-30) | 0 / 1,111,144 / IMD 34d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/252 rows in 2025) | 2025: 252 (TALUK) |
| Haryana | Tier A | WRIS:0 / NWDP:46,605+4,694,438 (1996-2026, man:2024-01-01) | 0 / 8,336 / IMD 23d,142b | WC20+21 & WP20 (117 unit polys) | 117 unique (117/143 rows in 2025) | 2025: 143 (BLOCK) |
| Himachal Pradesh | Tier A | WRIS:0 / NWDP:8,150+268,647 (1996-2026, man:2024-01-05) | 0 / 297,748 / IMD 12d,79b | WC20+21 & WP20 (5 unit polys) | 5 unique (5/26 rows in 2025) | 2025: 26 (BLOCK) |
| Jammu And Kashmir | Tier A | WRIS:0 / NWDP:15,359+127,222 (1994-2026, man:2023-05-31) | 0 / 11,725 / IMD 22d,255b | WC20+21 & WP20 (76 unit polys) | 76 unique (56/149 rows in 2025) | 2025: 149 (BLOCK) |
| Jharkhand | Tier A | WRIS:0 / NWDP:21,983+458,009 (1996-2026, man:2024-11-30) | 0 / 296,328 / IMD 24d,262b | WC20+21 & WP20 (152 unit polys) | 152 unique (152/263 rows in 2025) | 2025: 263 (BLOCK) |
| Karnataka | Tier A | WRIS:0 / NWDP:681,926+14,007,472 (1971-2026, man:2026-12-01) | 0 / 3,039,067 / IMD 31d,0b | WC20+21 & WP20 (157 unit polys) | 157 unique (115/237 rows in 2025) | 2025: 237 (TALUK) |
| Kerala | Tier A | WRIS:2,140,436 / NWDP:521,468+1,579,692 (1991-2026, man:2026-04-22) | 4,756,376 / 330,366 / IMD 14d,152b | WC20+21 & WP20 (113 unit polys) | 113 unique (104/152 rows in 2025) | 2025: 152 (BLOCK) |
| Ladakh | Tier C | WRIS:0 / NWDP:1+0 (2006-2006, man:2006-08-25) | 0 / 228 / IMD 2d,19b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/18 rows in 2025) | 2025: 18 (BLOCK) |
| Lakshadweep | Tier B | WRIS:0 / NWDP:0+0 (-, man:-) | 0 / 114 / IMD 1d,10b | WC20+21 & WP20 (4 unit polys) | 4 unique (4/5 rows in 2025) | 2025: 5 (BLOCK) |
| Madhya Pradesh | Tier A | WRIS:7,022,065 / NWDP:661,987+5,557,272 (1974-2026, man:2025-11-30) | 9,441,356 / 822,447 / IMD 55d,313b | WC20+21 & WP20 (270 unit polys) | 270 unique (264/340 rows in 2025) | 2025: 340 (BLOCK) |
| Maharashtra | Tier C | WRIS:0 / NWDP:119,920+5,654,590 (1996-2026, man:2023-08-10) | 0 / 1,426,591 / IMD 36d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/359 rows in 2025) | 2025: 359 (TALUK) |
| Manipur | Tier A | WRIS:0 / NWDP:20+44,498 (1998-2026, man:2013-03-16) | 0 / 43,833 / IMD 16d,37b | WC20+21 & WP20 (2 unit polys) | 2 unique (2/9 rows in 2025) | 2025: 9 (BLOCK) |
| Meghalaya | Tier A | WRIS:0 / NWDP:2,525+99,619 (1996-2026, man:2024-01-31) | 0 / 123,224 / IMD 12d,39b | WC20+21 & WP20 (5 unit polys) | 5 unique (5/40 rows in 2025) | 2025: 40 (BLOCK) |
| Mizoram | Tier A | WRIS:0 / NWDP:0+84,272 (2022-2026, man:-) | 0 / 151,788 / IMD 11d,26b | WC20+21 & WP20 (14 unit polys) | 14 unique (14/26 rows in 2025) | 2025: 26 (BLOCK) |
| Nagaland | Tier A | WRIS:0 / NWDP:44,977+695,876 (1994-2026, man:2023-08-31) | 0 / 104,201 / IMD 17d,74b | WC20+21 & WP20 (35 unit polys) | 35 unique (35/52 rows in 2025) | 2025: 52 (BLOCK) |
| Odisha | Tier A | WRIS:5,521,172 / NWDP:275,821+4,266,769 (1991-2026, man:2025-01-10) | 9,655,151 / 374,401 / IMD 30d,314b | WC20+21 & WP20 (211 unit polys) | 211 unique (211/314 rows in 2025) | 2025: 314 (BLOCK) |
| Puducherry | Tier C | WRIS:0 / NWDP:753+173,483 (2000-2026, man:2024-11-30) | 0 / 2,632 / IMD 2d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/8 rows in 2025) | 2025: 8 (TALUK) |
| Punjab | Tier A | WRIS:0 / NWDP:80,497+7,536,418 (1996-2026, man:2024-01-01) | 0 / 83,654 / IMD 23d,146b | WC20+21 & WP20 (53 unit polys) | 53 unique (51/153 rows in 2025) | 2025: 153 (BLOCK) |
| Rajasthan | Tier A | WRIS:5,521,039 / NWDP:406,280+3,440,014 (1994-2026, man:2024-11-10) | 17,258,005 / 305,159 / IMD 41d,347b | WC20+21 & WP20 (94 unit polys) | 94 unique (91/307 rows in 2025) | 2025: 307 (BLOCK) |
| Sikkim | Tier B | WRIS:0 / NWDP:0+0 (-, man:-) | 0 / 168,897 / IMD 6d,24b | WC20+21 & WP20 (8 unit polys) | 8 unique (2/38 rows in 2025) | 2025: 38 (BLOCK) |
| Tamil Nadu | Tier C | WRIS:9,005,240 / NWDP:2,282,339+8,185,106 (1970-2026, man:2026-06-13) | 16,454,999 / 601,609 / IMD 38d,387b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/1513 rows in 2025) | 2025: 1513 (TALUK) |
| Telangana | Tier C | WRIS:0 / NWDP:397,393+6,183,084 (1996-2026, man:2026-05-01) | 0 / 153,562 / IMD 33d,0b | WC20+21 & WP20 tiles archived (0 cert unit polys) | 0 unique (0/620 rows in 2025) | 2025: 620 (MANDAL) |
| The Dadra And Nagar Haveli And Daman And Diu | Tier A | WRIS:0 / NWDP:720+0 (2005-2022, man:2022-01-30) | 0 / 19,679 / IMD 0d,0b | WC20+21 & WP20 (3 unit polys) | 3 unique (0/3 rows in 2025) | 2025: 3 (DISTRICT) |
| Tripura | Tier A | WRIS:0 / NWDP:2,898+103,232 (1996-2026, man:2023-08-31) | 0 / 43,546 / IMD 8d,58b | WC20+21 & WP20 (47 unit polys) | 47 unique (47/59 rows in 2025) | 2025: 59 (BLOCK) |
| Uttar Pradesh | Tier A | WRIS:0 / NWDP:282,263+12,287,907 (1996-2026, man:2024-01-10) | 0 / 295,968 / IMD 75d,822b | WC20+21 & WP20 (529 unit polys) | 529 unique (502/836 rows in 2025) | 2025: 836 (BLOCK) |
| Uttarakhand | Tier A | WRIS:0 / NWDP:4,358+322,196 (2005-2026, man:2024-01-30) | 0 / 153,130 / IMD 13d,95b | WC20+21 & WP20 (19 unit polys) | 19 unique (19/20 rows in 2025) | 2025: 20 (BLOCK) |
| West Bengal | Tier A | WRIS:0 / NWDP:76,278+3,063,843 (1996-2026, man:2023-11-30) | 0 / 322,591 / IMD 23d,344b | WC20+21 & WP20 (255 unit polys) | 255 unique (218/345 rows in 2025) | 2025: 345 (BLOCK) |

## 5. State Readiness Tiers (A / B / C)
### Tier A — Certified Unit Polygons + Groundwater (`25` States / UTs)
- `Andaman And Nicobar Islands`, `Arunachal Pradesh`, `Assam`, `Bihar`, `Chandigarh`, `Chhattisgarh`, `Haryana`, `Himachal Pradesh`, `Jammu And Kashmir`, `Jharkhand`, `Karnataka`, `Kerala`, `Madhya Pradesh`, `Manipur`, `Meghalaya`, `Mizoram`, `Nagaland`, `Odisha`, `Punjab`, `Rajasthan`, `The Dadra And Nagar Haveli And Daman And Diu`, `Tripura`, `Uttar Pradesh`, `Uttarakhand`, `West Bengal`
- **Note on `Manipur` & `Mizoram`:** Both have certified polygons (`2` and `14`) and NWDP groundwater; `Manipur` has `20` historical manual rows (`1998-2013`) + `44,498` telemetry rows (`2016-2026`), while `Mizoram` has `0` manual rows (`84,272` telemetry rows, `2022-2026`). All other `23` Tier A states have recent/multi-year Manual groundwater observations.
- **Note on `Andhra Pradesh` & `Karnataka`:** `Karnataka` gained `157` newly certified `TALUK` (`SubDistrict`) polygons (raising `GEOMETRY_CERTIFIED` by `+551` label-year rows) + `1971–2026` manual GW; `Andhra Pradesh` gained `251,967` rows from `andhra-pradesh-gw-sf` (`2002–2026` manual monthly), though AP remains Tier C at sub-district unit level until open `MANDAL` polygons exist.

### Tier B — Certified Unit Polygons, NO Groundwater (`2` States / UTs)
- `Lakshadweep`, `Sikkim`
- **`Lakshadweep`:** `4` certified block polygons (level 7C zonal computed), `0` WRIS & `0` normalized NWDP GW (`GWL_Manual_Quarterly_CGWB_LK_1991_2020.csv` has only 1 legacy header/blank row).
- **`Sikkim`:** `8` certified polygons (Level 7C zonal computed), `0` WRIS & `0` NWDP GW packages in CKAN (`Sikkim` is also absent from India-WRIS `geo_states`).

### Tier C — No Certified Assessment-Unit Polygons (`9` States / UTs)
- `Andhra Pradesh`, `Delhi`, `Goa`, `Gujarat`, `Ladakh`, `Maharashtra`, `Puducherry`, `Tamil Nadu`, `Telangana`
- **Breakdown by blocking reason:**
  - **Sub-district units (`MANDAL` / `TALUK` / `TEHSIL` / `REGION`) without open national polygons (`7`):** `Andhra Pradesh` (`MANDAL`), `Telangana` (`MANDAL`), `Maharashtra` (`TALUK`), `Gujarat` (`TALUK`), `Goa` (`TALUK`), `Delhi` (`TEHSIL`), `Puducherry` (`TALUK`/`REGION`). *(BharatMaps `BM_BLOCK_2017` and `BM_DISTRICT_CURRENT` polygons ARE archived on disk for district-level approximation & cross-referencing.)*
  - **State revenue sub-units (`FIRKA`) deferred (`1`):** `Tamil Nadu` (2020/2022/2024/2025 state reports are `FIRKA`; national compilation 2023+ lists `TALUK`; `tngis.tn.gov.in` `FIRKA` boundary harvest deferred per `LEVEL8B_TAMIL_NADU_FIRKAS.md`).
  - **District-reorganisation / uncertified `BLOCK`s (`1`):** `Ladakh` (`Leh` and `Kargil` have `19` features in `BM_BLOCK_2017`, `0` certified because post-2019 Ladakh UT LGD blocks do not 1:1 match 2017 J&K block definitions -> left in `GEOMETRY_REVIEW` per non-fabrication rules).

## 6. Deferred Option 2 India-WRIS Queue (Ready-to-Run Plan, NOT Executed)
- Saved to [`config/option2_cgwb_gap_queue_deferred.json`](file:///e:/classification/config/option2_cgwb_gap_queue_deferred.json) (**`0` requests sent**).
- After normalizing `andhra-pradesh-gw-sf` (`2002–2026`, closing AP's manual gap) and the `87` remaining NWDP CSVs, the pending `agencyName=CGWB` post-NWDP Manual tail across `25` remaining `geo_states` drops to **`15,672` base windows** (`8.7h` single-page / `41.4h` at `4.75x` at `0.5 req/s`), plus metadata geo-discovery for `Ladakh, Lakshadweep, Mizoram, Sikkim`.

## 7. Remaining Data Gaps & Exact Reasons
1. **2024–2026 Manual GW tail in non-pilot states (15,672 windows):** Deferred with Option 2 queue; existing NWDP Manual GW runs through `2022–2025` for most states (`Karnataka=2026-12`, `AP=2026`, `Telangana=2026-05`, `TN=2026-06`, `Kerala=2026-04`, `MP=2025-11`, `Chhattisgarh/Odisha=2025-01`).
2. **Zero GW observations in `Sikkim` & `Lakshadweep`, and Telemetry-only GW in `Manipur` & `Mizoram`:** Neither India-WRIS `geo_states` nor NWDP CKAN contains usable manual series for these 4 states.
3. **Sub-district & Firka boundaries (`9` Tier C states, `6,264` subdistrict rows + `4,731` TN firka rows):** Census NADA (`shapefile=0`), SOI (login/cart-gated), LGD (no open vector export), BharatMaps (only Karnataka exposes `SubDistrict` with `Subdt_LGD`; pilot Matribhoomi layers only elsewhere), TN `tngis` deferred.
4. **Non-5-state unit-level Evapotranspiration & Official Extraction Stage (`SoE`):** ET stations currently cover `33` states at India-WRIS district discovery counts only where already collected (`~851k` obs); pre-2023 national GEC compilations omit numeric `extraction_stage_percent` (`SoE`: `0%` in 2017/2020/2022, `23.5%` in 2023, `42.4%` in 2024, `48.4%` in 2025).

## 8. Verification Results
| Check / Suite | Command | Result | Exact Counts / Notes |
|---|---|---|---|
| NWDP integrity & partitions | `.venv\Scripts\python.exe -B level_nwdp_bulk\collect_nwdp.py --verify` | **PASS** (exit `0`) | `867/867 OK`, `0` missing partitions, `0` partial files |
| NWDP unit tests | `.venv\Scripts\python.exe -m unittest discover -s level_nwdp_bulk/tests -t . -v` | **PASS** (exit `0`) | `34/34 OK` |
| Geography unit & output tests | `.venv\Scripts\python.exe -m unittest discover -s level4_geography/tests -t . -v` | **PASS** (exit `0`) | `35/35 OK` (incl. `RealOutputs` on rebuilt `43,407`-row crosswalk) |
| Level 7C feature tests | `.venv_geo\Scripts\python.exe -m unittest discover -s level7c_features/tests -t . -v` | **PASS** (exit `0`) | `19/19 OK` |
| Level 7B IMD tests | `.venv_geo\Scripts\python.exe -m unittest discover -s level7b_more_data/tests -t . -v` | **PASS** (exit `0`) | `13/13 OK` |
| Foundation check (`verify_m0.py`) | `.venv\Scripts\python.exe tools\verify_m0.py` | **FAIL** (exit `1`) | `18/19` PASS; `1` FAIL: `106` files under pre-existing `.venv_graphify/` flagged by `find_unexpected_data_files` (no STOP 1/2 files flagged) |
| Core tools tests (`tools/tests`) | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v` | **FAIL** (exit `1`) | `136/139` PASS, `1` skipped (`$RECYCLE.BIN`), `2` FAIL (`test_no_collected_data_in_project`, `test_verify_m0_reports_pass` — both from `.venv_graphify/`) |

