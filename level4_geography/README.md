# Level 4 geography — M7 geographic reference preparation

Builds the geographic reference layer for Madhya Pradesh, Odisha, Rajasthan and Tamil Nadu:
- official identifiers;
- official boundary polygons;
- the India-WRIS district crosswalk;
- assessment-unit references built on the M6 labels.

It is independent of the environmental collectors. It never opens their SQLite checkpoints; the
India-WRIS district registry is read from the groundwater collector's archived responses. It
writes no environmental file and adds no dependency (standard library only, plus `certifi`, which
is already installed).

## Commands
```powershell
.\.venv\Scripts\python.exe -B level4_geography\prepare_geography.py                  # acquire (resumes; stored responses are not re-fetched) + build
.\.venv\Scripts\python.exe -B level4_geography\prepare_geography.py --steps build    # offline rebuild
.\.venv\Scripts\python.exe -B -m unittest discover -s level4_geography/tests -t .     # tests
```

## Sources
| Source | Used for | Access |
|---|---|---|
| LGD web services (`lgdirectory.gov.in/webservices/lgdws`: `stateList`, `districtList`, `subdistrictList`, `blockList`) | Official state, district, sub-district and block codes; Census 2011/2001 codes | Public POST API |
| NIC Bharat Maps, `BharatMapService/Admin_Boundary_District` (layers 0 and 1) | State and district polygons (current service; per-feature `year_stat`) | Public ArcGIS REST query |
| NIC Bharat Maps, `Panchayat/AdminGPHierarchy` (layers 1 and 2) | District and block polygons, "LGD 2017", SOI-derived | Public ArcGIS REST query |
| India-WRIS master districts (archived by the groundwater collector) | India-WRIS district ids (GWATERLVL registry) | Read-only files |
| M6 labels | Assessment units, printed districts, years | Read-only |

**TLS:** `mapservice.gov.in` sends a Let's Encrypt chain that ends at "ISRG Root YR", which the
local trust stores don't contain yet. The Let's Encrypt certificate of Root YR cross-signed by
ISRG Root X1 completes the chain. Its fingerprint is pinned in the config. Certificate and
hostname verification always stay on.

Sources checked but not usable are listed in the config and in
`data/audit/m7/sources_checked_without_usable_download.csv`: IN-GRES, the India-WRIS GeoServer,
Bhuvan, the Survey of India portal, TNGIS and the TN Revenue Commissionerate.

## Outputs
- `data/processed/geography/state_boundaries/`, `district_boundaries/` and `block_boundaries/`:
  GeoJSON in EPSG:4326, converted exactly from EPSG:3857, with no repair or simplification.
- `data/processed/geography/assessment_unit_boundaries/assessment_unit_block_polygons_4326.geojson`
- `data/processed/geography/crosswalks/`:
  - `india_wris_district_crosswalk.csv`
  - `official_assessment_units.csv`
  - `assessment_unit_versions.csv`
  - `assessment_unit_district_crosswalk.csv`
  - `lgd_districts.csv`, `lgd_subdistricts.csv`, `lgd_blocks.csv`
- `data/audit/m7/`:
  - `official_boundary_inventory.csv`
  - `geographic_source_inventory.csv`
  - `geometry_checks.csv`
  - `administrative_changes.csv`
  - `unresolved_geography.csv`
  - `geographic_coverage.csv`
  - `assessment_unit_type_evidence.csv`
  - `m7_summary.json`
- Raw responses: `data/raw/geography/`. Each has a `.meta.json` with URL, parameters, headers,
  sha256 and time.
- Checkpoint: `data/checkpoints/geographic_references.sqlite`.

## Matching rules
Matching is rule-ordered (`src/geographic_matcher.py`):
1. Identical official identifier.
2. Government crosswalk.
3. Exact name (ignoring case, spacing and punctuation) inside the same parent.
4. Exact name equal to an official alternate spelling attached to the same LGD code in a
   boundary layer.
5. Similarity: a candidate only, never certified.

Additional rules:
- A parent district that only resembles an LGD name is accepted
  (`VERIFIED_BY_UNIT_CONSISTENCY`) only when the unit's exact name is an LGD block that appears
  once in the state, inside that candidate district.
- Units are kept apart by state, source family (national list vs. state report) and unit series.
  Tamil Nadu's firka reports, its 2020/2022 national list and its 2023–2025 national list are
  separate series and are never merged.

Final station or ET alignment is **not** done here. See
`docs/m7_final_alignment_specification.md`.

## Correction and readiness (2026-12-04)
Run in this order (all offline except as noted):
1. `.venv\Scripts\python.exe -B level4_labels\correct_labels.py`: corrected labels and the corrections log.
2. `.venv\Scripts\python.exe -B level4_labels\review_flagged_labels.py`: review of the flagged labels.
3. `.venv\Scripts\python.exe -B level4_geography\prepare_geography.py --steps build`: M7 on the corrected labels.
4. `.venv_geo\Scripts\python.exe -B level4_geography\validate_geometry.py`: Shapely/pyproj checks, in the
   isolated environment only.
5. `.venv\Scripts\python.exe -B level4_geography\prepare_mapping_readiness.py`: corrected India-WRIS crosswalk,
   series compatibility, historical geometry review, mapping confidence, readiness table, TN reference.

`.venv_geo` is created with `.python313\python.exe -m venv .venv_geo` and then
`.venv_geo\Scripts\python.exe -m pip install "shapely>=2.0" "pyproj>=3.6"`. Never install these into `.venv`.
