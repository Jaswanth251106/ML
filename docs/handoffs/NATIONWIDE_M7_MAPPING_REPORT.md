# Nationwide geographic mapping of the official labels (M7 extended to 36 states/UTs)

## 1. Summary
| Item | Value |
|---|---|
| Scope | Every primary label record of the nationwide label database: 36,538 recent (2020–2025) and 6,869 historical (2017), 36 states/UTs |
| Session | Claude Code implementation session (the same session that built the labels), 2026-12-04 IST |
| Status | **REVIEW PENDING.** Needs independent verification (ADR-0013) and the user's authorization. Not COMPLETED. |
| Network | Only the operator-approved plan (LGD block and sub-district lists, Bharat Maps BM_BLOCK_2017 and BM_DISTRICT_CURRENT), at least 3 s between requests, allowed hosts only |
| M6/M7 outputs | Unchanged. The four-state M7 decisions are read, never rewritten. |
| Collectors | Not stopped, restarted, duplicated or reconfigured. Their checkpoints, rate limits, safety config and authorization files were not touched. |

### Headline result (recent 2020–2025, 36,538 primary records)
| Measure | Records |
|---|---:|
| State identity (LGD state code) | 36,538 (100 %) |
| District verified (LGD district code) | 32,628 (89.3 %) |
| Unit verified against an official identifier (LGD block, sub-district or district) | 21,226 (58.1 %) |
| Unit as published, parent district verified (unit types with no LGD entity, M7 firkas, M7 parent-only) | 4,442 |
| Similarity candidate or ambiguous (never certified) | 9,289 |
| Unresolved (including 8 collision records) | 1,581 |
| Unit polygon certified (BM_BLOCK_2017 block, or BM district polygon for district-type units) | **11,599** (31.7 %) |
| Geometry needs review (vintage or district-cover risk) | 2,169 |
| Verified four-class labels (Part A) with a verified unit identity | 20,821 of 33,459 |
| **Verified four-class labels with verified identity and certified unit polygon** | **11,385** |
| District polygon available (declared approximation only) | 32,855 |

By year, records with a certified unit polygon (all / verified four-class):

| Year | Records | All | Verified four-class |
|---|---:|---:|---:|
| 2020 | 6,964 | 2,087 | 2,084 |
| 2022 | 7,089 | 2,232 | 2,184 |
| 2023 | 6,548 | 2,379 | 2,331 |
| 2024 | 7,947 | 2,438 | 2,390 |
| 2025 | 7,990 | 2,463 | 2,396 |

## 2. Method
1. **Unit type comes from the official statement, never from the name.**
   - Each National Compilation (2020, 2022, 2023, 2024, 2025) prints a note listing the unit type of every state (e.g. CGWB-NAT-2025 PDF page 213: "Blocks- …, Taluks- …, Mandals- …, Firka- …, Valley- …, Islands- …, District- …, Tehsil- …, UT- …, Region- Puducherry").
   - The note was parsed for all 36 states × 5 years: `audit/geography_nationwide/official_unit_types.csv`, 180 rows, each with its document and page.
   - When the record's own source prints a type, that printed type wins: the TN state reports print FIRKA, and RJ 2025 prints BLOCK. Column `unit_type_basis`.

   | Year | Unit types across the 36 states/UTs |
   |---|---|
   | 2020 | Block 15 · District 8 · Taluk 4 · Mandal 2 · Island 2 · UT, Tehsil, Valley, Region, Firka 1 each |
   | 2022 | Block 15 · District 7 · Taluk 4 · Mandal 2 · Island 2 · Valley 2 · UT, Tehsil, Region, Firka 1 each |
   | 2023 | Block 22 · Taluk 6 · District 3 · Mandal 2 · UT, Tehsil, Valley 1 each |
   | 2024 | Block 24 · Taluk 6 · Mandal 2 · UT, Tehsil, Valley, District 1 each |
   | 2025 | Block 25 · Taluk 6 · Mandal 2 · UT, Tehsil, District 1 each |

2. **Identity**, stages in fixed order, using the M7 `geographic_matcher.Reference` rules:
   - exact official ID (four-state records via M7);
   - exact name under the same verified parent district;
   - official alternate name (Bharat Maps `dtname` / `New_Name` / `d_pan_name` / 2017 `block_name`, attached to the same LGD code);
   - historical (M7 four-state);
   - candidate.

   Rules applied:
   - **Similarity alone only ever yields CANDIDATE.**
   - A name found only in another district of the state is a CANDIDATE; no district reorganisation is assumed.
   - Two published units of one state-year and series that reach the same LGD ID are **both** left `UNRESOLVED_COLLISION` (8 records: Assam Nowboicha/Telahi 2023–2025 on LGD block 2648; Meghalaya 2020 East Khasi Hills printed twice).
   - Units sharing a name are never collapsed: identity is keyed by state, series, type, district and name.
   - Certified identities came only from `EXACT_NAME_SAME_PARENT` (17,140), M7 `UNIT_ID_CERTIFIED` (3,971) and `OFFICIAL_ALTERNATE_NAME` (115).

3. **Unit to LGD entity:**
   - BLOCK → LGD blocks of the district.
   - TALUK / MANDAL / TEHSIL → LGD sub-districts.
   - DISTRICT / UT → LGD districts.
   - VALLEY / ISLAND / FIRKA / REGION have no LGD entity, so the unit stays "as published" with a verified parent.

4. **Geometry** (no synthetic boundaries; a district polygon is never a unit polygon):
   - **BLOCK units:** certified only when all of these hold:
     - the Bharat Maps 2017 block polygon carries the same LGD block code;
     - the type is BLOCK by the official statement;
     - the polygon is valid;
     - the block is still in the same LGD district;
     - the district has no LGD block missing from the 2017 layer (otherwise `GEOMETRY_REVIEW`, risk MEDIUM).
   - **DISTRICT/UT units:** certified only when every LGD district of the state is matched by exactly one unit that year.
   - **Sub-district units** (taluk, mandal, tehsil): no public official polygon was available, so `GEOMETRY_UNAVAILABLE_NO_OFFICIAL_SUBDISTRICT_POLYGON`.
   - **Four-state M7 records:** the only upgrade applied is where M7's sole open reason was "block equivalence only probable", the temporal risk is LOW, and the National Compilation now states the type as Blocks.
   - **Validity** (`audit/geography_nationwide/geometry_validity.csv`, shapely 2.2.0 in `.venv_geo`):
     - 3,620 valid and 10 invalid BM 2017 block polygons; 622 valid district polygons. The invalid ones are reported, not repaired in place.
     - 42 blocks lie less than 90 % inside the current polygon of their 2017 district, which shows boundary change since 2017.
     - Polygons are exact inverse spherical-Mercator conversions of the stored EPSG:3857 pages, with no simplification.

## 3. Coverage by state/UT (recent 2020–2025)
Columns:
- **Primary:** primary label records.
- **V4:** verified four-class labels (Part A).
- **District:** district verified.
- **Unit ID:** unit verified against an LGD identifier.
- **As-published:** unit as published, parent verified.
- **Candidate:** candidate or ambiguous.
- **Unresolved:** unresolved, including collisions.
- **Geometry:** unit polygon certified.
- **Review:** geometry needs review.
- **V4 + geometry:** verified four-class with certified polygon.
- **District polygon:** district polygon available as an approximation.

| State/UT | Primary | V4 | District | Unit ID | As-published | Candidate | Unresolved | Geometry | Review | V4 + geometry | District polygon |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Andaman And Nicobar Islands | 99 | 97 | 29 | 3 | 20 | 18 | 58 | 3 | 0 | 3 | 29 |
| Andhra Pradesh | 3,358 | 3,164 | 3,021 | 1,965 | 0 | 1,194 | 199 | 0 | 0 | 0 | 3,021 |
| Arunachal Pradesh | 148 | 148 | 143 | 99 | 0 | 37 | 12 | 25 | 71 | 25 | 143 |
| Assam | 791 | 790 | 748 | 469 | 0 | 215 | 107 | 291 | 178 | 290 | 748 |
| Bihar | 2,674 | 2,674 | 2,319 | 1,811 | 0 | 781 | 82 | 1,723 | 88 | 1,723 | 2,319 |
| Chandigarh | 5 | 5 | 5 | 5 | 0 | 0 | 0 | 5 | 0 | 5 | 5 |
| Chhattisgarh | 730 | 727 | 670 | 531 | 0 | 161 | 38 | 509 | 22 | 509 | 670 |
| Delhi | 170 | 170 | 150 | 44 | 0 | 28 | 98 | 0 | 0 | 0 | 150 |
| Goa | 60 | 60 | 35 | 10 | 0 | 45 | 5 | 0 | 0 | 0 | 35 |
| Gujarat | 1,256 | 1,194 | 1,206 | 1,080 | 0 | 148 | 28 | 0 | 0 | 0 | 1,206 |
| Haryana | 713 | 713 | 654 | 624 | 0 | 74 | 15 | 584 | 40 | 584 | 654 |
| Himachal Pradesh | 66 | 66 | 48 | 23 | 24 | 3 | 16 | 5 | 18 | 5 | 48 |
| Jammu And Kashmir | 358 | 358 | 338 | 312 | 0 | 40 | 6 | 132 | 164 | 132 | 338 |
| Jharkhand | 1,311 | 1,311 | 1,139 | 893 | 0 | 362 | 56 | 754 | 139 | 754 | 1,139 |
| Karnataka | 1,169 | 1,169 | 952 | 560 | 0 | 516 | 93 | 0 | 0 | 0 | 952 |
| Kerala | 760 | 760 | 682 | 534 | 0 | 211 | 15 | 529 | 5 | 529 | 682 |
| Ladakh | 64 | 64 | 64 | 41 | 8 | 15 | 0 | 0 | 29 | 0 | 64 |
| Lakshadweep | 33 | 33 | 15 | 12 | 0 | 3 | 18 | 12 | 0 | 12 | 15 |
| Madhya Pradesh | 1,609 | 1,583 | 1,494 | 1,263 | 19 | 291 | 36 | 1,236 | 27 | 1,221 | 1,564 |
| Maharashtra | 1,777 | 1,772 | 1,536 | 1,206 | 0 | 499 | 72 | 0 | 0 | 0 | 1,536 |
| Manipur | 45 | 45 | 40 | 15 | 0 | 5 | 25 | 10 | 5 | 10 | 40 |
| Meghalaya | 143 | 143 | 139 | 124 | 0 | 14 | 5 | 15 | 109 | 15 | 139 |
| Mizoram | 130 | 130 | 130 | 95 | 0 | 35 | 0 | 70 | 25 | 70 | 130 |
| Nagaland | 178 | 178 | 167 | 130 | 0 | 42 | 6 | 105 | 25 | 105 | 167 |
| Odisha | 1,570 | 1,540 | 1,410 | 1,055 | 0 | 455 | 60 | 1,055 | 0 | 1,045 | 1,510 |
| Puducherry | 32 | 27 | 28 | 18 | 4 | 3 | 7 | 0 | 0 | 0 | 28 |
| Punjab | 762 | 762 | 698 | 554 | 0 | 183 | 25 | 244 | 295 | 244 | 698 |
| Rajasthan | 1,504 | 1,480 | 1,504 | 960 | 10 | 377 | 157 | 453 | 507 | 446 | 1,504 |
| Sikkim | 92 | 92 | 70 | 50 | 0 | 30 | 12 | 16 | 22 | 16 | 70 |
| Tamil Nadu | 5,670 | 3,183 | 5,189 | 693 | 4,357 | 589 | 31 | 0 | 0 | 0 | 5,246 |
| Telangana | 3,035 | 3,035 | 2,519 | 1,796 | 0 | 1,153 | 86 | 0 | 0 | 0 | 2,519 |
| The Dadra And Nagar Haveli And Daman And Diu | 15 | 15 | 9 | 11 | 0 | 4 | 0 | 3 | 8 | 3 | 9 |
| Tripura | 295 | 295 | 295 | 235 | 0 | 50 | 10 | 235 | 0 | 235 | 295 |
| Uttar Pradesh | 4,174 | 4,174 | 3,814 | 2,808 | 0 | 1,183 | 183 | 2,503 | 289 | 2,503 | 3,814 |
| Uttarakhand | 94 | 94 | 94 | 76 | 0 | 14 | 4 | 76 | 0 | 76 | 94 |
| West Bengal | 1,648 | 1,408 | 1,274 | 1,121 | 0 | 511 | 16 | 1,006 | 103 | 825 | 1,274 |
| **Total** | **36,538** | **33,459** | **32,628** | **21,226** | **4,442** | **9,289** | **1,581** | **11,599** | **2,169** | **11,385** | **32,855** |
| *2017 (historical)* | *6,869* | – | *5,960* | *0* | *5,960* | *0* | *909* | *0* | *0* | – | *5,960* |

Per state, year and unit type: `processed/geography/nationwide/state_year_mapping_coverage.csv`.

**Why some states have no unit polygon:**
- Taluk, mandal and tehsil states (Andhra Pradesh, Telangana, Gujarat, Karnataka, Maharashtra, Goa, Delhi, Tamil Nadu 2023+, Puducherry) have no public official sub-district polygon. Their identities are still verified against LGD sub-districts.
- Tamil Nadu 2020/2022 and the TN state-report firkas, Himachal valleys and island units have no LGD entity at all.

**2017:** the unit type is not stated by any parsed source (the 2017 compilation has no text layer), so 2017 units are kept as published with a verified district only. No identity is certified across years by name.

## 4. Tamil Nadu: unit systems kept apart
| Series | Years | Printed / stated type | Records | Treatment |
|---|---|---|---:|---|
| CGWB national list | 2020, 2022 | Firka (compilation statement) | 2,331 | as published, parent verified (no LGD entity) |
| CGWB national list | 2023–2025 | Taluk (compilation statement; 313 units) | 939 | LGD sub-districts: 693 verified, 219 candidate, 27 unresolved |
| TN state GWRA report | 2024, 2025 | **Firka (printed in source)** | 2,400 | as published, parent verified (M7). Never typed as taluk; never given a block or sub-district ID. |

A defect found during this work was fixed before the final build. The first build pass typed the 2,400 state-report firkas as TALUK, from the compilation's statement for that state-year. A record's printed type now takes precedence, recorded in the `unit_type_basis` column, and a regression test guards it.

## 5. Acquisition
| Item | Value |
|---|---|
| Plan | `audit/geography_nationwide/acquisition_plan.json`, recorded before the first request. Scope: LGD block or sub-district lists for every district of the 32 non-M7 states plus the Chhattisgarh district list; Bharat Maps BM_BLOCK_2017 for block states; BM_DISTRICT_CURRENT for 32 states. |
| Requests | 900 logged in `data/checkpoints/geographic_references_nationwide.sqlite`. 887 were HTTP 200; 13 timed out (WinError 10060) and **each succeeded on its retry**. No other HTTP errors. |
| Rate | At least 3 s between requests (config); allowed hosts lgdirectory.gov.in, mapservice.gov.in, letsencrypt.org (TLS chain completion, as in M7) |
| Raw storage | `data/raw/geography/nationwide/{lgd,bharatmaps,tls}`; every response has a `.meta.json` with sha256, URL and time. Raw files are not modified. |
| Retrieved | 610 LGD block lists and 344 sub-district lists (with M7's); BM 2017 blocks 4,982 features; BM districts 785 features (with M7's) |
| Re-run | One resumable re-run fetched only 2 new resources (below). Everything already present was reused (`PRESENT_UNCHANGED`). |

The re-run was needed for one territory:
- **Problem:** Bharat Maps spells it "Dadra,Nagar Haveli,Daman & Diu", which the state matcher does not recognise, so the first pass skipped its district layer.
- **Fix:** an exact alias, read from the layer's own `distinct_states.json`, was added to `config/geography_nationwide_config.json` → `layer_state_aliases`, and used only by the acquisition.
- **Result:** 2 requests, 3 district features. The label state matcher is unchanged.

Puducherry has only 2 districts (Karaikal, Puducherry) in **both** LGD (`state_34.json`) and the Bharat Maps district layer. No Mahe or Yanam district entity or polygon exists in these sources, and none was created.

## 6. Environmental linkage readiness (Part C)
File: `processed/geography/nationwide/label_environmental_linkage_readiness.csv` (one row per label record).

| Linkage basis | Four collected states (MP, Odisha, RJ, TN) | Other 32 states |
|---|---:|---:|
| Unit polygon (point-in-polygon for GWL stations; area aggregation for RF/ET) | 2,744 | 8,855 |
| District level only, **declared approximation** | 7,023 | 14,182 |
| Not possible (no verified geography) | 586 | 3,148 |

- **Data:** environmental data (India-WRIS GWL/RF/ET and the NWDP pilot) is collected or being collected **only** for MP, Odisha, Rajasthan and Tamil Nadu. For the other 32 states linkage is *geographically* ready but has **no data**. No collection outside the authorized scope was started.
- **District approximation:** district-level linkage gives every unit in a district the same environmental values. It must be reported as an approximation and never presented as unit-level.
- **Temporal safety:** features for assessment year Y must come only from data before the assessment's reference period ends, as M8 already enforces.
- **Leakage safety:** stage of extraction and category (and anything derived from them) are never predictors. The crosswalk carries the category only as the label.

## 7. Outputs
| Path | Content |
|---|---|
| `data/processed/geography/nationwide/label_geography_crosswalk.csv` | One row per primary label record (43,407): state, district, unit, type and its basis, official ID, match rule and evidence, identity, geometry, vintage, temporal risk, district approximation, review reason, linkage, source reference |
| `.../assessment_unit_identity_registry.csv`, `assessment_unit_aliases.csv` | 21,414 unit identities across years and series; aliases with their evidence |
| `.../mapping_candidates_for_review.csv` | 10,077 candidate, ambiguous or collision records with the candidate and evidence (for human review; never auto-certified) |
| `.../missing_official_geometry.csv` | 31,808 records without a certified unit polygon, with the reason |
| `.../state_year_mapping_coverage.csv` | per state, year and unit type |
| `.../label_environmental_linkage_readiness.csv` | Part C |
| `.../lgd_districts.csv`, `lgd_blocks.csv`, `lgd_subdistricts.csv` | flat official reference tables with source files |
| `.../boundaries/BM_BLOCK_2017/*.geojson`, `BM_DISTRICT_CURRENT/*.geojson` | EPSG:4326 conversions of the stored pages, one feature per line, non-M7 states |
| `data/audit/geography_nationwide/official_unit_types.csv`, `geometry_validity.csv`, `acquisition_plan.json`, `acquisition_summary.json`, `build_summary.json` | audit |

## 8. Safety and RAM
- **RAM checks:** the build and the geometry check use the same RAM guard as the label re-verification. They refuse to start below 1,300 MiB available and abort below 1,150 MiB, so the collectors keep their own 1,024 MiB margin.
- **Two build attempts were stopped by the guard**, while another session's NWDP job was processing large files: free RAM fell to 912 MiB (at 22:23:17, not caused by this build) and later to 1,124 MiB. One further start was refused. In each case nothing was written, and the build was re-run when RAM had been at least 1,700 MiB for a minute.
- **Memory reduction:** the build was then trimmed (only 13 M7 columns kept, labels streamed, GeoJSON not re-converted when present). The final build's lowest observed free RAM was 1,420 MiB.
- **No full merge:** no full nationwide join with environmental data was performed.

## 9. Tests
| Suite | Result |
|---|---|
| `level4_geography/tests` (nationwide 25, including the firka regression and real-output checks; M7 tests) | **OK** |
| `level4_labels/tests` (63) | **OK** |
| `tools/tests` (119) | 3 failures, 2 errors, all **unrelated to this work**: M1 audit expects legacy files in `E:\Aqua\data\raw\agriculture_historical\` that are no longer there; M0 "no collected data in project" fails because collected data and `.venv_geo` now exist. No real queue or authorization file was modified: the "approval recorded" lines are test fixtures. |

## 10. Open items and decisions
1. **Independent verification** of this mapping and of Part A by a separate session.
2. **9,289 candidates** (`mapping_candidates_for_review.csv`), largest in Andhra Pradesh (1,194), Uttar Pradesh (1,183), Telangana (1,153) and Bihar (781). Most are spelling variants that a reviewer can confirm against LGD; none is certified automatically.
3. **8 collision records** (Assam Nowboicha/Telahi; Meghalaya East Khasi Hills 2020).
4. **Sub-district polygons** (taluk/mandal/tehsil) need an official source, e.g. state GIS portals or the Survey of India. Not available publicly here; previously blocked sources stay blocked.
5. **Boundary change since 2017:** 2,006 block records have geometry under review (blocks were later re-divided); 42 blocks lie less than 90 % inside their district's current polygon.
6. **Puducherry Mahe/Yanam:** no district entity in LGD or Bharat Maps.
7. **Tamil Nadu unit system for training:** taluk or firka (a user decision; see the Part A report).
8. **Environmental collection for 32 more states:** not authorized and not started.

## 11. Files created or modified (Part B)
Created:
- `config/geography_nationwide_config.json`
- `level4_geography/nationwide/__init__.py`, `unit_types.py`, `acquire.py`, `build.py`, `geometry_check.py`
- `level4_geography/collect_nationwide_geography.py`
- `level4_geography/tests/test_nationwide_geography.py`
- the outputs in Section 7
- `logs/geography_nationwide/*`
- `data/checkpoints/geographic_references_nationwide.sqlite` (this job's own checkpoint)

Modified: none of M6/M7, the collectors, `MILESTONES.md` or `config/project.json`.
