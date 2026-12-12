# Handoff Report — ALL-INDIA Level 0 (STOP 1): Inventory & Dry-Run Plan

> **STRICT SCOPE:** STOP 1 only — inventory, CKAN/ArcGIS/portal metadata probes, and offline planner dry run. **Zero bulk or feature downloads** were executed in STOP 1.

## 1. Summary
- **Milestone ID:** ALLINDIA_L0_STOP1
- **Responsible session:** Implementation session (AquaViz Model 3)
- **Role:** implementation
- **Date and time (IST / UTC):** `2026-12-12T10:36:13+05:30` / `2026-12-12T05:06:13+00:00`
- **Resulting status:** `REVIEW PENDING` — **STOPPED FOR USER APPROVAL** before STOP 2

## 2. Files Created
| Path | Purpose |
|---|---|
| `data/audit/allindia_level0/plan.json` | Machine-readable 36-state STOP 1 coverage, GW/polygon/static dry-run plan, and STOP 2 budget options |
| `docs/handoffs/ALLINDIA_L0_STOP1.md` | Human-readable STOP 1 report and STOP 2 approval request |

## 3. System Resources (Live Check)
| Resource | Total | Used | Free / Available | Operational Constraint |
|---|---|---|---|---|
| Drive `C:` | 175.16 GB | 169.54 GB | **5.61 GB** | Low free space; keep `TEMP`/`TMP` redirected to `E:` for raster/SQLite jobs |
| Drive `E:` | 125.8 GB | 81.88 GB | **43.92 GB** | Fits NWDP+incremental GW gap + zonal outputs (~12-28 GB), **insufficient** for full unpruned `m2_sample_like` India-WRIS (~50-150 GB) |
| System RAM | 15.65 GB | 79% load | **3.24 GB** | Close to 2.0 GB threshold -> **run collectors strictly 1 at a time** |

## 4. Complete 36-State / UT Inventory Coverage Table
- **WorldCover (`2020 v100` & `2021 v200`):** `64` + `64` tiles archived on disk (`4.888 GB` v100 + `4.852 GB` v200; **0 missing tiles**).
- **WorldPop (`2020 1km UNadj`):** All-India GeoTIFF archived (`0.017 GB`).
- **IMD Gridded Rainfall (`0.25°`, `2018-2025`):** `36/36` States/UTs (`786` districts + `3,478` blocks, `0.048 GB` in `imd_rf25_nationwide_v1`).
- **Label Totals & Official SoE (`extraction_stage_percent`) Coverage by Year:**
  - `2017`: `6,869` units (`0` with SoE = `0.0%`)
  - `2020`: `6,964` units (`0` with SoE = `0.0%`)
  - `2022`: `7,089` units (`0` with SoE = `0.0%`)
  - `2023`: `6,548` units (`1,538` with SoE = `23.5%`)
  - `2024`: `7,947` units (`3,368` with SoE = `42.4%`)
  - `2025`: `7,990` units (`3,871` with SoE = `48.4%`)

| State / UT | GW WRIS (comp/empty rec) | GW NWDP Norm (man/tel, man-latest) | GW NWDP Raw Left (files, MB) | RF WRIS obs | RF NWDP rows | IMD (dist/blk) | ET (units/obs) | Static Zonal blk | Polygons (cert/prim, blk/dist) | Labels 17 / 20 / 22 / 23 / 24 / 25 [SoE%] (Unit Types) |
|---|---|---|---|---|---|---|---|---|---|---|
| Andaman And Nicobar Islands | 6/160 (306) | 306/0 (man:2023-04-30) | 3 (0.26 MB) | 0 | 424 | 3/9 | 0/0 | 0 | 1/9 (9/3) | 36(0%) / 36(0%) / 36(0%) / 9(0%) / 9(0%) / 9(0%) (NOT_STATED(2017)/ISLAND/BLOCK) |
| Andhra Pradesh | 140/30 (104,704) | 82,921/3,730,520 (man:2023-08-20) | 11 (542.15 MB) | 0 | 148,216 | 28/0 | 10/19,340 | 0 | 0/679 (0/28) | 670(0%) / 667(0%) / 667(0%) / 666(0%) / 679(17%) / 679(88%) (NOT_STATED(2017)/MANDAL) |
| Arunachal Pradesh | 0/4 (0) | 204/17,733 (man:2024-01-31) | 5 (2.35 MB) | 0 | 139,876 | 27/125 | 25/48,325 | 0 | 9/42 (125/27) | 11(0%) / 11(0%) / 11(0%) / 42(88%) / 42(0%) / 42(0%) (NOT_STATED(2017)/DISTRICT/BLOCK) |
| Assam | 0/15 (0) | 2,515/219,871 (man:2024-01-31) | 18 (120.79 MB) | 0 | 218,019 | 35/232 | 33/63,789 | 0 | 97/245 (232/35) | 28(0%) / 28(0%) / 28(0%) / 245(18%) / 245(0%) / 245(0%) (NOT_STATED(2017)/DISTRICT/BLOCK) |
| Bihar | 0/2 (0) | 6,252/1,379,113 (man:2023-12-10) | 8 (250.08 MB) | 0 | 190,657 | 38/534 | 38/73,454 | 0 | 354/535 (534/38) | 534(0%) / 534(0%) / 535(0%) / 535(0%) / 535(0%) / 535(0%) (NOT_STATED(2017)/BLOCK) |
| Chandigarh | 0/0 (0) | 258/81,976 (man:2024-01-01) | 5 (12.15 MB) | 0 | 1,532 | 1/0 | 1/1,933 | 0 | 1/1 (0/1) | 1(0%) / 1(0%) / 1(0%) / 1(0%) / 1(0%) / 1(0%) (NOT_STATED(2017)/UT) |
| Chhattisgarh | 0/0 (0) | 17,296/1,140,574 (man:2025-01-10) | 11 (168.49 MB) | 0 | 374,216 | 33/146 | 25/48,350 | 0 | 102/146 (146/33) | 146(0%) / 146(0%) / 146(0%) / 146(0%) / 146(13%) / 146(14%) (NOT_STATED(2017)/BLOCK) |
| Delhi | 1/1 (39) | 937/464,771 (man:2022-11-30) | 7 (22.69 MB) | 0 | 4,063 | 13/0 | 10/19,330 | 0 | 0/34 (0/13) | 34(0%) / 34(0%) / 34(0%) / 34(0%) / 34(0%) / 34(0%) (NOT_STATED(2017)/TEHSIL) |
| Goa | 0/0 (0) | 1,218/259,138 (man:2024-08-25) | 5 (16.38 MB) | 0 | 23,939 | 3/0 | 2/3,868 | 0 | 0/12 (0/3) | 12(0%) / 12(0%) / 12(0%) / 12(0%) / 12(0%) / 12(0%) (NOT_STATED(2017)/TALUK) |
| Gujarat | 2/0 (3,429) | 9,207/12,570,123 (man:2023-08-30) | 9 (1542.65 MB) | 0 | 1,101,429 | 34/0 | 32/61,888 | 0 | 0/252 (0/34) | 248(0%) / 248(0%) / 252(0%) / 252(0%) / 252(0%) / 252(0%) (NOT_STATED(2017)/TALUK) |
| Haryana | 0/0 (0) | 6,300/4,669,156 (man:2024-01-01) | 11 (744.28 MB) | 0 | 8,153 | 23/142 | 21/40,591 | 0 | 117/143 (142/23) | 128(0%) / 141(0%) / 143(0%) / 143(0%) / 143(0%) / 143(0%) (NOT_STATED(2017)/BLOCK) |
| Himachal Pradesh | 0/0 (0) | 1,465/268,560 (man:2024-01-05) | 8 (35.55 MB) | 0 | 296,079 | 12/79 | 11/21,274 | 0 | 5/26 (79/12) | 8(0%) / 10(0%) / 10(0%) / 10(0%) / 10(0%) / 26(0%) (NOT_STATED(2017)/VALLEY/BLOCK) |
| Jammu And Kashmir | 0/0 (0) | 2,245/126,996 (man:2023-05-31) | 3 (1.93 MB) | 0 | 11,459 | 22/255 | 10/19,330 | 0 | 56/149 (255/22) | 22(0%) / 20(0%) / 20(0%) / 20(0%) / 149(0%) / 149(0%) (NOT_STATED(2017)/DISTRICT/BLOCK) |
| Jharkhand | 0/0 (0) | 5,263/457,851 (man:2024-11-30) | 8 (57.86 MB) | 0 | 295,145 | 24/262 | 24/46,392 | 0 | 152/263 (262/24) | 260(0%) / 259(0%) / 263(0%) / 263(0%) / 263(0%) / 263(0%) (NOT_STATED(2017)/BLOCK) |
| Karnataka | 0/0 (0) | 190,712/13,468,462 (man:2026-12-01) | 19 (1813.97 MB) | 0 | 3,038,057 | 31/0 | 28/54,198 | 0 | 0/237 (0/31) | 176(0%) / 227(0%) / 234(0%) / 234(0%) / 237(92%) / 237(100%) (NOT_STATED(2017)/TALUK) |
| Kerala | 2118/470 (2,140,436) | 93,536/1,579,239 (man:2026-04-22) | 0 (0.0 MB) | 4,756,376 | 330,247 | 14/152 | 14/27,104 | 152 | 104/152 (152/14) | 152(0%) / 152(0%) / 152(0%) / 152(0%) / 152(0%) / 152(0%) (NOT_STATED(2017)/BLOCK) |
| Ladakh | 0/0 (0) | 0/0 (man:-) | 1 (0.0 MB) | 0 | 318 | 2/19 | 2/3,868 | 0 | 0/18 (19/2) | - / 2(0%) / 8(0%) / 18(0%) / 18(0%) / 18(94%) (NOT_STATED(2017)/DISTRICT/VALLEY/BLOCK) |
| Lakshadweep | 0/0 (0) | 0/0 (man:-) | 0 (0.0 MB) | 0 | 212 | 1/10 | 0/0 | 0 | 4/5 (10/1) | 9(0%) / 9(0%) / 9(0%) / 5(0%) / 5(0%) / 5(0%) (NOT_STATED(2017)/ISLAND/BLOCK) |
| Madhya Pradesh | 7040/3402 (7,022,065) | 139,883/5,557,270 (man:2025-11-30) | 0 (0.0 MB) | 9,441,356 | 822,024 | 55/313 | 51/98,583 | 313 | 264/340 (282/0) | 313(0%) / 317(0%) / 317(0%) / 317(100%) / 318(100%) / 340(93%) (NOT_STATED(2017)/BLOCK) |
| Maharashtra | 0/0 (0) | 15,812/5,638,498 (man:2023-08-10) | 10 (820.96 MB) | 0 | 1,426,206 | 36/0 | 35/67,690 | 0 | 0/359 (0/36) | 353(0%) / 353(0%) / 353(0%) / 353(0%) / 359(0%) / 359(0%) (NOT_STATED(2017)/TALUK) |
| Manipur | 0/0 (0) | 0/44,308 (man:-) | 3 (6.5 MB) | 0 | 43,597 | 16/37 | 16/30,928 | 0 | 2/9 (37/16) | 9(0%) / 9(0%) / 9(0%) / 9(0%) / 9(0%) / 9(0%) (NOT_STATED(2017)/BLOCK) |
| Meghalaya | 0/0 (0) | 471/98,772 (man:2024-01-31) | 10 (13.0 MB) | 0 | 122,335 | 12/39 | 11/21,263 | 0 | 5/40 (39/12) | 11(0%) / 12(0%) / 12(0%) / 39(0%) / 40(0%) / 40(0%) (NOT_STATED(2017)/DISTRICT/BLOCK) |
| Mizoram | 0/0 (0) | 0/83,880 (man:-) | 2 (10.1 MB) | 0 | 150,334 | 11/26 | 7/13,538 | 0 | 14/26 (26/11) | 26(0%) / 26(0%) / 26(0%) / 26(0%) / 26(0%) / 26(0%) (NOT_STATED(2017)/BLOCK) |
| Nagaland | 0/0 (0) | 74/693,480 (man:2023-08-31) | 9 (92.03 MB) | 0 | 103,363 | 17/74 | 11/21,274 | 0 | 35/52 (74/17) | 11(0%) / 11(0%) / 11(0%) / 52(0%) / 52(0%) / 52(0%) (NOT_STATED(2017)/DISTRICT/BLOCK) |
| Odisha | 4498/1922 (5,521,172) | 26,939/4,265,955 (man:2025-01-10) | 0 (0.0 MB) | 9,655,151 | 374,154 | 30/314 | 30/58,020 | 314 | 211/314 (211/0) | 314(0%) / 314(0%) / 314(0%) / 314(98%) / 314(98%) / 314(0%) (NOT_STATED(2017)/BLOCK) |
| Puducherry | 0/0 (0) | 234/172,957 (man:2024-11-30) | 8 (23.18 MB) | 0 | 2,705 | 2/0 | 2/3,868 | 0 | 0/8 (0/2) | 4(0%) / 4(0%) / 4(0%) / 8(0%) / 8(0%) / 8(0%) (NOT_STATED(2017)/REGION/TALUK) |
| Punjab | 0/0 (0) | 5,624/2,708,878 (man:2024-01-01) | 12 (1177.32 MB) | 0 | 83,096 | 23/146 | 21/40,593 | 0 | 51/153 (146/23) | 138(0%) / 150(0%) / 153(0%) / 153(0%) / 153(0%) / 153(0%) (NOT_STATED(2017)/BLOCK) |
| Rajasthan | 5416/2947 (5,521,039) | 131,566/3,432,309 (man:2024-11-10) | 0 (0.0 MB) | 17,258,005 | 304,888 | 41/347 | 33/63,822 | 347 | 91/307 (200/0) | 295(0%) / 295(0%) / 302(0%) / 298(0%) / 302(0%) / 307(96%) (NOT_STATED(2017)/BLOCK) |
| Sikkim | 0/0 (0) | 0/0 (man:-) | 0 (0.0 MB) | 0 | 168,491 | 6/24 | 0/0 | 0 | 2/38 (24/6) | 4(0%) / 4(0%) / 6(0%) / 6(0%) / 38(100%) / 38(100%) (NOT_STATED(2017)/DISTRICT/BLOCK) |
| Tamil Nadu | 5090/1501 (9,005,240) | 282,612/7,973,657 (man:2026-06-13) | 0 (0.0 MB) | 16,454,999 | 601,416 | 38/387 | 37/71,644 | 0 | 0/1513 (0/0) | 1154(0%) / 1165(0%) / 1166(0%) / 313(0%) / 1513(78%) / 1513(77%) (NOT_STATED(2017)/FIRKA/TALUK/TALUK(nat)+FIRKA(state)) |
| Telangana | 0/0 (0) | 11,338/6,154,106 (man:2026-05-01) | 13 (814.24 MB) | 0 | 151,393 | 33/0 | 33/63,822 | 0 | 0/620 (0/33) | 584(0%) / 589(0%) / 594(0%) / 612(0%) / 620(0%) / 620(0%) (NOT_STATED(2017)/MANDAL) |
| The Dadra And Nagar Haveli And Daman And Diu | 0/0 (0) | 102/0 (man:2022-01-30) | 2 (0.13 MB) | 0 | 19,535 | 0/0 | 1/1,933 | 0 | 0/3 (0/3) | 3(0%) / 3(0%) / 3(0%) / 3(0%) / 3(0%) / 3(0%) (NOT_STATED(2017)/DISTRICT) |
| Tripura | 0/0 (0) | 543/103,165 (man:2023-08-31) | 7 (13.78 MB) | 0 | 43,470 | 8/58 | 8/15,464 | 0 | 47/59 (58/8) | 59(0%) / 59(0%) / 59(0%) / 59(0%) / 59(0%) / 59(0%) (NOT_STATED(2017)/BLOCK) |
| Uttar Pradesh | 0/0 (0) | 7,799/12,159,294 (man:2024-01-10) | 11 (1727.4 MB) | 0 | 294,856 | 75/822 | 71/137,314 | 0 | 502/836 (822/75) | 830(0%) / 830(0%) / 836(0%) / 836(100%) / 836(100%) / 836(100%) (NOT_STATED(2017)/BLOCK) |
| Uttarakhand | 0/0 (0) | 1,371/321,373 (man:2024-01-30) | 8 (41.01 MB) | 0 | 152,870 | 13/95 | 10/19,330 | 0 | 19/20 (95/13) | 18(0%) / 18(0%) / 18(0%) / 18(0%) / 20(0%) / 20(0%) (NOT_STATED(2017)/BLOCK) |
| West Bengal | 0/0 (0) | 10,108/3,052,201 (man:2023-11-30) | 8 (522.29 MB) | 0 | 321,900 | 23/344 | 16/30,928 | 0 | 218/345 (344/23) | 268(0%) / 268(0%) / 345(0%) / 345(0%) / 345(100%) / 345(100%) (NOT_STATED(2017)/BLOCK) |

## 5. Groundwater Plan (31 Non-5 States)
### 5a. NWDP CKAN Catalogue vs Local Archive & SQLite
- **Live CKAN catalogue:** `574` total packages (`action/package_search`).
- **Local NWDP checkpoint (`nwdp_bulk.sqlite`):** `157` selected packages, `866/866` resources downloaded.
- **Normalized vs raw remaining:** `779` resources normalized; **`87` newly downloaded resources remain raw** (including Punjab `776 MB` manual quarterly). Additionally, raw NWDP CSVs already on disk hold **`7,834,856` pre-2020 GW rows** skipped by the `>=2020` normalizer filter.
- **Live GW dataset missed by regex (`catalogue.py`):** `andhra-pradesh-gw-sf` (`Ground Wate Level Manual Monthly Andhra Pradesh (2002 - 2026)`, `38,002,140` bytes / `36.24 MiB`, resource `7df4b96d-3af5-4b16-b714-74ff6426ff5f`, updated `2026-08-24`).
- **Missing/weak GW states in NWDP:** `Ladakh` (`0` files), `Sikkim` (`0` files), `Lakshadweep` (`1` legacy 1-row empty file), and `Manipur` / `Mizoram` (`0` normalized manual rows; telemetry only).

### 5b. India-WRIS Dry Run (`agencyName=CGWB`, 0.5 req/s)
- **API behavior:** `POST /Dataset/Ground Water Level` accepts `agencyName=CGWB` and **has no API `mode` parameter** (Manual vs Telemetric is separated per record on receipt).
- **Planner note:** `src/m3_time.py` defines `COLLECTION_START = 2020-01-01`; `2018-01-01..2019-12-31` adds `24` extra monthly windows per CGWB district.
- **States missing from India-WRIS `geo_states`:** `Ladakh`, `Lakshadweep`, `Mizoram`, `Sikkim` (require metadata discovery check if queried).

| State (`geo_states`) | CGWB Dists | 2018-19 Win | 2020-26.11 Win | Done >=2020 | Pending Base Win (18-26) | Gap Pre-20 + Tail Win (Opt B) |
|---|---|---|---|---|---|---|
| Andaman & Nicobar | 2 | 48 | 166 | 166 | 48 | 0 |
| Andhra Pradesh | 17 | 408 | 1,411 | 17 | 1,802 | 646 |
| Arunachal Pradesh | 4 | 96 | 332 | 4 | 424 | 132 |
| Assam | 25 | 600 | 2,075 | 14 | 2,661 | 836 |
| Bihar | 45 | 1,080 | 3,735 | 1 | 4,814 | 1,574 |
| Chandigarh | 2 | 48 | 166 | 0 | 214 | 68 |
| Chhattisgarh | 37 | 888 | 3,071 | 0 | 3,959 | 814 |
| Dadra & Nagar Haveli | 1 | 24 | 83 | 0 | 107 | 58 |
| Delhi | 8 | 192 | 664 | 1 | 855 | 383 |
| Goa | 2 | 48 | 166 | 0 | 214 | 54 |
| Gujarat | 31 | 744 | 2,573 | 1 | 3,316 | 1,208 |
| Haryana | 41 | 984 | 3,403 | 0 | 4,387 | 1,394 |
| Himachal Pradesh | 7 | 168 | 581 | 0 | 749 | 238 |
| Jammu & Kashmir | 16 | 384 | 1,328 | 0 | 1,712 | 672 |
| Jharkhand | 26 | 624 | 2,158 | 0 | 2,782 | 624 |
| Karnataka | 31 | 744 | 2,573 | 0 | 3,317 | 0 |
| Maharashtra | 35 | 840 | 2,905 | 0 | 3,745 | 1,365 |
| Manipur | 2 | 48 | 166 | 0 | 214 | 166 |
| Meghalaya | 7 | 168 | 581 | 0 | 749 | 238 |
| Nagaland | 6 | 144 | 498 | 0 | 642 | 234 |
| Puducherry | 3 | 72 | 249 | 0 | 321 | 72 |
| Punjab | 33 | 792 | 2,739 | 0 | 3,531 | 1,122 |
| Telangana | 33 | 792 | 2,739 | 0 | 3,531 | 198 |
| Tripura | 5 | 120 | 415 | 0 | 535 | 195 |
| Uttar Pradesh | 76 | 1,824 | 6,308 | 0 | 8,132 | 2,584 |
| Uttarakhand | 5 | 120 | 415 | 0 | 535 | 170 |
| West Bengal | 33 | 792 | 2,739 | 0 | 3,531 | 1,188 |
| **TOTAL (27 states)** | **533** | **12,792** | **44,239** | **204** | **56,827** | **16,233** |

- **Full 2018–2026 Backfill (`56,827` pending windows):** `31.6 hours` at single-page (`56,827` reqs), **`161.8 hours` (`6.7 days`)** at `m2_sample_like` (`291,239` reqs). At measured `287,427` mean body bytes (`540,534` total bytes/resp in `groundwater.sqlite`), full paged backfill would demand `~50–150 GB` -> **exceeds `43.92 GB` free on `E:`**.
- **Option B Incremental Gap Backfill (`16,233` base windows):** queries `2018–2019` only for states lacking pre-2020 NWDP rows (`0` win) + post-NWDP manual tail (`16,233` win; reduced further once Punjab `776 MB` & remaining `87` CSVs normalize). `~9.0h` (1p) to `~42.8h` (m2-like); fits inside `43.92 GB` free on `E:`.

## 6. Polygon Plan (Unit Types Without Certified Polygons)
- **State-year assessment rows lacking certified geometry (`missing_official_geometry.csv`):** `31,808` rows:
  - `BLOCK`: `8,092` | `NOT_STATED_2017`: `6,869` | `MANDAL`: `6,393` | `TALUK`: `5,225` | `FIRKA`: `4,731` | `DISTRICT`: `182` | `TEHSIL`: `170` | `ISLAND`: `90` | `VALLEY`: `48` | `REGION`: `8`.
- **Metadata Probes (No Feature Downloads):**
  - **BharatMaps (`mapservice.gov.in`, CA `data/raw/geography/tls/root-yr-by-x1.pem`):** `Panchayat/AdminGPHierarchy/MapServer/2` = national `Block`; `BharatMapService_Karnataka/Admin_Boundary_Village/MapServer/2` = **`SubDistrict` (Karnataka `TALUK`)**. `Matribhoomi` / `MatribhoomiNewGoa` have pilot sub-districts only; `FSI_Admin` has Forest Beats only. **No unified national `MANDAL`/`TEHSIL`/`TALUK`/`FIRKA`/`VALLEY` layer exists on BharatMaps.**
  - **Census of India:** `censusindia.gov.in/census.website/data/census-maps` -> `404`; `nada` search `shapefile` -> `0`; `boundary` -> `48` (2011 Administrative Atlas PDFs only).
  - **Survey of India (`onlinemaps.surveyofindia.gov.in`):** `200`, gated behind registration/login.
  - **Local Government Directory (`lgdirectory.gov.in`):** `200`, directory/GIS-status reports only, no bulk shapefile/GeoJSON endpoint.
  - **TN Firkas:** `tngis.tn.gov.in` Revenue FIRKA layer (per `LEVEL8B_TAMIL_NADU_FIRKAS.md`, deferred until explicitly authorized).

## 7. Static Layers Plan
- **ESA WorldCover (`2020 v100` & `2021 v200`):** **`0` tiles missing for India** (`64/64` v100 = `4.888 GB`; `64/64` v200 = `4.852 GB`). Pending work is **offline Level 7C zonal computation** for `32` remaining states/certified polygons (currently done only for `4` states).
- **WorldPop (`2020 1km UNadj`):** All-India raster already archived (`0.017 GB`); pending **offline Level 7C zonal density** for `32` states.
- **Aquifer Maps:** `indiawris.gov.in/v3/api-docs` (`200`) exposes **0** aquifer endpoints; `/wris/services/wms` returns `404`; `india-wris.nrsc.gov.in` fails DNS. `cgwb.gov.in/en/aquifer-mapping-management` (`200`) hosts methodology/SOP PDFs; `cgwb.gov.in/en/principal-aquifers-india` returns `404`. No open national shapefile/WFS URL verified.
- **Minor Irrigation Census (`data.gov.in` / `mowr.nic.in/irrigationcensus/`):** `micensus.gov.in` fails DNS, `mowr.gov.in` times out, `jalshakti-dowr.gov.in` fails TLS verify. Working metadata endpoints: `https://mowr.nic.in/irrigationcensus/` (`200`), **`data.gov.in` 6th MI Census** (`/catalog/7694349`, `/catalog/603868590`), and **7th MI Census 2023-24** (`/catalog/604713950`, state CSV NIDs e.g. `605419344`, `605419336`, `605418899`).

## 8. STOP 2 Request-Budget Options (Awaiting User Approval)
1. **Option 1 — Full India-WRIS `agencyName=CGWB` (`2018–2026`):** `56,827` base windows (`31.6h` 1p / `161.8h` `m2_sample_like`). **Not recommended without storage pruning:** ~50–150 GB projected exceeds `43.92 GB` free on `E:`.
2. **Option 2 (Recommended) — NWDP-First + Gap-Only India-WRIS + Offline Zonal + Karnataka TALUK Polygons:** Normalize `87` existing raw NWDP CSVs + extract pre-2020 NWDP GW rows + download `andhra-pradesh-gw-sf` (`38 MB`) + query India-WRIS CGWB only for uncovered pre-2020 & post-NWDP tail windows (`16,233` base windows before Punjab normalization savings; `~9.0h` 1p / `~42.8h` paged) + check `Ladakh/Lakshadweep/Mizoram/Sikkim` discovery + fetch BharatMaps Karnataka `SubDistrict` (`TALUK`) & pending `BLOCK` polygons + compute offline Level 7C zonal IMD/WorldCover/WorldPop for all certified India polygons (`~12–28 GB`, fits `E:`, 1 collector at a time).
3. **Option 3 — Zero India-WRIS / NWDP + Offline Zonal Only:** Normalize `87` NWDP CSVs + pre-2020 NWDP extraction + `andhra-pradesh-gw-sf` (`38 MB`) + BharatMaps Karnataka `TALUK` / pending `BLOCK`s + Level 7C offline zonal features (`< 500` requests, `~4–6h`, `< 2 GB` new disk).

## 9. Verification Commands
- `.venv\Scripts\python.exe tools\verify_m0.py` -> see output run after generating these files.

