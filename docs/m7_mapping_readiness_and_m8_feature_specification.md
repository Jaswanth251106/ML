# M6/M7 data correction, mapping readiness and M8 feature specification

Status: implementation output, 2026-12-04. Awaiting independent verification and the user's decision.
No environmental observation has been mapped, no feature calculated and no model trained.

## 1. What was corrected (M6)

The corrected labels are in `data/processed/groundwater_labels/official_labels_corrected.csv`:
- label version `M6-corrected-2026-12-04`;
- 12,523 records, the same record ids as M6;
- columns `label_version` and `correction_ids` added.

The original M6 outputs are unchanged. A hash-checked copy is in `data/processed/groundwater_labels/m6_original_20261203/`.

Every change is in `data/audit/m6/label_corrections.csv`, with:
- source page and line;
- evidence;
- reason;
- method;
- verification status.

| Cause (root cause in the parser) | Document | Field changes | Evidence |
|---|---|---|---|
| A wrapped unit-name line ("GOPABANDHU", no serial) was read as a district heading. | OD-2023 p314 | 19 district, 1 unit ("NAGAR" → "GOPABANDHU NAGAR") | Heading "22 MAYURBHANJ" on p313 l49; the national lists print "Gopabandhu Nagar" under Mayurbhanj. |
| The row loop overwrote the section district when a heading was the last line of a page. | MP-2023 p199, MP-2024 p208 | 5 + 5 district (NIWARI → PANNA, SEONI → SHAHDOL) | Headings "34 PANNA" (end of p198) and "43 SHAHDOL" (p207 l59). |
| Wrapped names were joined in a fixed direction, so the wrong neighbouring row received the line. | RJ-2023 | 7 district, 10 unit (MADHOPURSAWAI / MADHOPURSIKAR / SAWAI → SAWAI MADHOPUR / SIKAR; PEESANGAN_RURAL; KHARCHI (MARWAR JUNCTION); …) | The joined text is in the source lines. Each name equals an LGD name or a CGWB national-list name. |
| Multi-line wraps above the row were only partly joined. | RJ-2025 | 6 district, 12 unit (MADHOPUR → SAWAI MADHOPUR; KABARWARA → CHAUTH KA BARWARA; spacing such as BARI SADRI) | as above |
| A unit name that is also a type word ("MANDAL") was read as the unit type. | RJ-2023 p58 l71 | district BARMER → BHILWARA, unit BHILWARA → MANDAL, type MANDAL → none | The page has no type column (header "District  Block"). |
| Normalized-name columns were empty. | all | 12,523 records | `normalize_name` applied to the corrected printed names. |

Totals and rules:
- 61 records were corrected: 67 name changes and 1 unit-type change.
- Every name change has status `VERIFIED_SOURCE_TEXT_AND_OFFICIAL_NAME`, and the type change `VERIFIED_SOURCE_LAYOUT`.
- None was rejected, and no record was dropped or added.
- Category, category text, SOE, resource values, year, state and provenance did not change for any record.
- The corrected parser reproduces all national-list records unchanged.

Line ownership for wraps (`assessment_extractor.assign_wrapped_fragments`):
- Each fragment line between two rows goes to the row above or the row below.
- The choice maximises the number of name cells that equal an official name of the state: LGD district, block or sub-district names, or a unit name printed on one line in a CGWB national list.
- Ties keep the document's configured direction.
- Spacing comes from the official name only when exactly one spelling matches. Otherwise it is flagged `NAME_SPACING_UNVERIFIED`.
- The printed letters are never changed.

### Flagged-record review

The review is in `data/audit/m6/label_review_results.csv`: 85 records, and every category kept.

The prompt expected 24 category/SOE-band disagreements. The data contains **10**, as follows.

| Result | n | Meaning |
|---|---|---|
| `CONFIRMED_SALINE_UNIT_RESOURCE_NOT_ASSESSED` | 75 | Saline units print zeros, so no SOE was assigned. Saline is kept as its own class. |
| `CONFIRMED_PRINTED_SOE_ROUNDED` | 5 | RJ-2025 prints the SOE as an integer (70, 100). Extraction ÷ resource from the same row gives 70.23–100.42 %, which is in the printed category's band. |
| `OFFICIAL_SOURCES_DISAGREE` | 5 | RJ-2023: Keshorai Patan, Sayla, Udaipurwati, Kota Urban, Reodar. The state report's category differs from its own SOE band and from the national list (and, for Kota Urban, from its own p44 row). |

Checks on all 85 rows:
- every row is at the cited line;
- year and unit type match the document;
- every computable SOE agrees with the row's own extraction and resource values.

The 5 conflicting records and the conflicting Kota Urban primary record are held out with `LABEL_REVIEW_REQUIRED`. A source-precedence rule is the user's decision.

### Remaining M6 ambiguities

These were not changed:
- RJ printed names that match no official name: JAISALMERURBAN, GADRARO, ADGIRA (joined from "AD" + "GIRA", spacing unverified).
- District spellings that differ from LGD but are resolved through LGD alternates in M7: Khandwa/Khargone/Narsinghpur, Bolangir/Khurda/Jagatsinghpur, Sivagangai/Thoothukudi/Tiruvallur/Villupuram.
- Tamil Nadu 2024 and 2025 each print two distinct firkas named "TRICHY NORTH" / "TRICHY-NORTH" (and the same for SOUTH). M7 keyed units by the normalized name and merged them. They are marked `UNRESOLVED` (8 records) until M7 keys units by the printed name.

## 2. Unit series

Pair-level records are in `data/processed/groundwater_labels/unit_series_compatibility.csv`. Unit-level records (1,895) are in `unit_series_links.csv`.

| State | Series pair | Shared keys / Jaccard | Result |
|---|---|---|---|
| Madhya Pradesh | national 2020–25 (414) vs state report 2023–25 (326) | 326 / 0.79 | partially compatible: exact-key units only |
| Odisha | national (314) vs state report 2023–24 (314) | 314 / 1.00 | compatible |
| Rajasthan | national (323) vs state report 2023–25 (308) | 302 / 0.92 | compatible |
| Tamil Nadu | national 2020–22 (sub-taluk, 1,244) vs national 2023–25 (taluk, 313) vs state report firkas 2024–25 (1,209) | 0.11–0.32 | **incompatible**: different unit systems |

Rules:
- Labels are never transferred between series.
- 953 TN same-name links are explicitly `SAME_NAME_DIFFERENT_UNIT_SYSTEM_NOT_THE_SAME_AREA`.
- A firka label is never replaced by a taluk label, and district labels are never copied to firkas.

## 3. India-WRIS district crosswalk (corrected)

The corrected crosswalk is `data/processed/geography/crosswalks/india_wris_district_crosswalk_corrected.csv`. It has 194 ids: 188 certified (M7: 183), 5 candidates and 1 out-of-state discrepancy.

| id | India-WRIS name | Result | Evidence |
|---|---|---|---|
| 133101 | Tiruvallur | CERTIFIED → LGD 589 | Bharat Maps `d_pan_name` on the LGD-589 polygon; GEC name verified by unit consistency |
| 133120 | Tiruvarur | CERTIFIED → LGD 590 | Bharat Maps `d_pan_name` on the LGD-590 polygon |
| 434 | Villupuram | CERTIFIED → LGD 596 | Bharat Maps `d_pan_name`; GEC name verified by unit consistency |
| 432 | Thoothukudi (Tuticorin) | CERTIFIED → LGD 594 | the name part "Thoothukudi" is a GEC name verified by unit consistency |
| 133128 | Tuticorin | CERTIFIED → LGD 594 | India-WRIS itself states "Tuticorin" as the alternate of id 432 |
| 596 | Rajnandgaon (listed under MP) | OUT_OF_STATE_DISCREPANCY, not moved | LGD: district 388 of Chhattisgarh (one LGD request, stored in `data/raw/geography/administrative_references/lgd/districts_out_of_scope/state_22.json`); no MP district of that name |
| 121108 DEBAGARH, 121129 SONAPUR, 133130 Kanyakumari, 133111 Nilgiris, 427 Thiruchirapalli | | CANDIDATE | Similarity only. These need an official document that uses the exact spelling for the LGD district. |

Other ids:
- ANUGUL was already certified, by Bharat Maps `d_pan_name` "Anugul" on LGD 344 (LGD name "Anugola").
- Same-name pairs (a 3-digit and a 6-digit id, including the Rajasthan pairs that differ only in letter case) are each certified on their own. Their equivalence is recorded as not established, and they are not merged.

## 4. Geometry validation

Validation ran with Shapely 2.2.0 (GEOS 3.14.1) and pyproj 3.8.0 (PROJ 9.8.1), in the isolated `.venv_geo`. The collectors' `.venv` was not changed. The command is `.venv_geo\Scripts\python.exe -B level4_geography\validate_geometry.py`.

| Check | Result |
|---|---|
| CRS | 5.05 M stored EPSG:3857 vertices re-projected with pyproj. Maximum difference from the M7 conversion: 2.8e-14° (about 3e-9 m). PASS for all four layers. |
| Presence, type, closure, empty, zero area | 1,682 / 1,682 features present, Polygon or MultiPolygon, closed, non-empty, non-zero area |
| Validity | 1,677 valid. 5 blocks have a ring self-intersection at a single touching point: Chhatarpur, Jhabua, Rasgovindpur, Dharakote, Ajmer Rural. |
| Repair | `make_valid(method='structure')` written only to `data/processed/geography/derived_repaired/bm_block_2017_repaired_4326.geojson`. Area change 0.0 %, logged in `geometry_repairs.csv`. Originals unchanged. |
| Duplicates | no duplicate geometries. 153 features without a source LGD code (152 in the 2017 district layer, 1 block). |
| Overlaps | none ≥ 0.01 km². Largest: 5.5 m² (district edges); blocks 0. |
| Block in district | 1,297 within, 2 mostly, 12 partly, 50 outside the current polygon of their 2017 district (districts reorganised after 2017) |
| District in state | 164 / 164 within |

### Historical compatibility

`data/audit/m7/historical_geometry_review.csv` covers 1,366 unit polygons: 1,134 LOW and 232 MEDIUM risk.

All block geometry is LGD 2017 vintage; the assessments are from 2020–2025. A unit is MEDIUM risk when any of these holds:
- its current district has LGD blocks without a 2017 polygon, which suggests a split (208);
- its parent district changed after 2017;
- its polygon is not within its 2017 district's current polygon;
- it was renamed under the same code: Laundi → Lavkush Nagar, Babai → Makhan Nagar, Hoshangabad → Narmadapuram.

LOW still means 2017 geometry with no evidence of change, not a verified boundary for the assessment year.

## 5. Mapping confidence

The confidence report is `data/audit/m7/mapping_confidence_report.csv`. Identity certainty, geometry certainty, validity and temporal risk are separate fields. No category is promoted automatically.

| Category | Rule | Units | Label records |
|---|---|---|---|
| CERTIFIED_IDENTITY_AND_GEOMETRY | LGD block certified, the source defines its units as blocks, valid polygon, LOW temporal risk | 551 | 1,346 |
| CERTIFIED_IDENTITY_NO_GEOMETRY | unit id certified (TN taluks) or parent certified with the unit as published (firkas, urban units), no polygon | 2,507 | 5,095 |
| HISTORICAL_GEOMETRY_REVIEW | polygon exists, but block equivalence is only probable (national lists) or the temporal risk is MEDIUM | 815 | 3,492 |
| CANDIDATE_ONLY | similarity candidates (polygons listed only in `geometry_candidates.csv`, 517 rows, not for use) | 765 | 2,184 |
| UNRESOLVED | no match, or conflated units | 127 | 394 |

Also excluded: 7 records as duplicates (`NOT_USED_DUPLICATE`) and 5 that need label review (`LABEL_REVIEW_REQUIRED`).

## 6. Mapping readiness table

The table is `data/processed/geography/mapping_readiness/assessment_unit_mapping_readiness.csv`, with one row per label record (12,523). Columns include:
- the stable `mapping_record_id` (unique per state, series, year, document and printed names);
- the label record id and unit reference id;
- the published and normalized names;
- the LGD district id and certified India-WRIS ids;
- unit id and type (published and inferred, with evidence);
- year, source family and series;
- category and source reference;
- verified parent, geometry identity, source, year and validity;
- identity, geometry and historical status;
- overall status, and the exact reason when not certified.

### Readiness by state (primary records)

| | MP | OD | RJ | TN |
|---|---|---|---|---|
| Label records (primary) | 2,536 | 2,198 | 2,108 | 5,674 |
| Corrected in this task | 10 | 19 | 32 | 0 |
| Still needing label review | 0 | 0 | 5 | 0 |
| Unit references | 740 | 628 | 631 | 2,766 |
| Certified identity (unit id or parent) | 554 | 422 | 402 | 2,495 |
| Validated polygons | 546 | 422 | 398 | 0 |
| Historical geometry review | 297 | 211 | 307 | 0 |
| Geometry unavailable | 194 | 206 | 233 | 2,766 |
| Candidate only / unresolved | 163 / 23 | 182 / 24 | 160 / 69 | 260 / 11 |
| Units ready for exact spatial alignment | 249 | 211 | 91 | 0 |
| Records ready for district-level alignment | 2,471 | 2,114 | 2,103 | 5,250 |
| Records ready for unit-level alignment | 746 | 422 | 178 | 0 |

The figures are taken from `final_mapping_readiness_summary.json`, which is authoritative if a re-run changes them.

### Readiness by join type

| Join | Status |
|---|---|
| District-level alignment | READY for 11,938 / 12,516 primary records: verified LGD parent, 164/164 valid current district polygons |
| Unit-level alignment | PARTIAL: 1,346 records (CERTIFIED_IDENTITY_AND_GEOMETRY) |
| Groundwater station spatial matching | SPEC READY, DATA PENDING: station coordinates come from the running Level 1 collector, which was not read |
| Rainfall station spatial matching | NOT READY: rainfall not collected; its district ids need their own crosswalk |
| District-level ET joins | NOT READY: ET not collected; its district registry needs an LGD crosswalk |

## 7. Tamil Nadu (non-spatial reference)

The reference is `data/processed/geography/mapping_readiness/tamil_nadu_unit_reference.csv`, with 2,766 references. Each has its series, years, documents, published district and LGD district, parent status, published name and type, series level with evidence, LGD taluk code (taluk series only), alternate names and evidence.

Limitations:
- No polygons exist and none were invented.
- No firka-to-taluk relation was found officially, so the parent taluk is `UNKNOWN`.
- A firka named like a taluk is noted as not being the taluk.

### Data-access request specification: TNeGA / TNGIS

This is a specification only. No one has been contacted; sending it is the user's decision.

- **Addressee:** Tamil Nadu e-Governance Agency (TNeGA), TNGIS team. Copy: Water Resources Department, State Ground and Surface Water Resources Data Centre (the GEC assessment agency).
- **Data requested:**
  1. Firka (revenue firka) boundary polygons for all 38 districts, with official firka codes, names and the parent taluk and district codes. The vintage should be the one used for GWRA 2024 and GWRA 2025.
  2. Taluk boundary polygons with LGD sub-district codes, at the same vintage.
  3. The firka list used in the 2020 and 2022 assessments, if it differs, or a crosswalk between the assessment units of 2020/2022 and 2024/2025.
  4. Metadata: CRS, vintage or effective date, source scale, and the change log since 2017.
- **Format:** GeoPackage or Shapefile (EPSG:4326 or a stated CRS), with attribute codes. CSV for the lists.
- **Use:** non-commercial research and evaluation of groundwater-stress screening. Data stays internal and is not republished. Attribution as specified by TNeGA.
- **Licence questions to settle first:** redistribution of derived products, citation text, and the retention period.
- **Acceptance checks on receipt:**
  - firka names match the 1,209 firkas of the GWRA 2024/25 reports;
  - the polygons tile each taluk without overlap;
  - codes are unique;
  - the validity checks in section 4 pass.

This gap does not block Madhya Pradesh, Odisha or Rajasthan.

## 8. M8 feature schema (schema only)

The schema is `data/processed/geography/mapping_readiness/feature_schema.json`. It specifies:
- **eligible rows:** unit-level features only for CERTIFIED_IDENTITY_AND_GEOMETRY; district-level features for verified parents. Candidates, unresolved records, duplicates and label-review records are excluded.
- **temporal rules:** assessment year Y is "as on 31 March Y". Features use only observations up to that date (monsoon Y-1, non-monsoon, water year, and a 10-year long-term window). Normals use only earlier years. Evaluation is chronological.
- **leakage rules:** SOE, extractable resource, extraction, recharge, every other GEC table value and the category itself are never predictors. Neither are other-source categories for the same unit and year. Spatial folds group by LGD district.
- **feature groups:**
  - groundwater level: pre- and post-monsoon median depth, fluctuation, trend, station count;
  - rainfall: monsoon and water-year totals, anomaly;
  - ET at district level;
  - static area.
- **missing data:** null plus a flag, no silent imputation; the district fallback is flagged.
- **evaluation metrics** as required by the project rules.

## 9. Remaining work after collection

1. The user decides a source-precedence rule for the 5 RJ-2023 state-report vs national-list conflicts. Optionally, review the 5 candidate India-WRIS ids and the 765 candidate units.
2. Key M7 unit references by the printed name, so that TRICHY NORTH and TRICHY-NORTH are kept apart. Then rebuild M7 and this readiness step.
3. Obtain TN firka and taluk polygons (section 7), or IN-GRES unit polygons from another network.
4. Review the 815 HISTORICAL_GEOMETRY_REVIEW units: confirm block equivalence for the national-list series and check the post-2017 block splits against LGD change records.
5. After the Level 1 collection finishes:
   - read station coordinates;
   - match by point-in-polygon on certified units and districts, per `docs/m7_final_alignment_specification.md`;
   - crosswalk station district codes through the corrected India-WRIS crosswalk.
6. Once rainfall and ET are collected (when authorized), crosswalk their district registries to LGD.
7. M8 feature construction per the schema, only after the user authorizes M8.
