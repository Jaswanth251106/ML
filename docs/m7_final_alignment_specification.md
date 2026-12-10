# M7 — Specification for the final environmental-to-assessment-unit alignment

**Status:** specification only. It will be executed once the groundwater, rainfall and ET
collections are complete. Nothing in this document has been run yet.

**Inputs (M7 reference layer):**
- `data/processed/geography/crosswalks/*.csv`
- `data/processed/geography/*/*.geojson`
- `data/audit/m7/*.csv`

## 1. Matches that can use official identifiers
These matches go through codes, with no geometry involved.

| Link | Identifier route | Condition |
|---|---|---|
| India-WRIS district id → official district | `india_wris_district_crosswalk.csv` → `lgd_district_code` | `review_status = ACCEPTED_BY_RULE` only |
| Assessment unit → parent district | `assessment_unit_district_crosswalk.csv` | `parent_district_status` `VERIFIED` or `VERIFIED_BY_UNIT_CONSISTENCY` |
| Assessment unit → LGD block / sub-district | `official_assessment_units.csv` (`official_unit_id`) | `match_status = EXACT` |

District-level sources (India-WRIS rainfall and ET district series, if they are district
aggregates) can be joined to districts only through these codes. They are **never** pushed down to
blocks, taluks or firkas.

## 2. Matches that need point-in-polygon
- Groundwater well coordinates and rainfall station coordinates are tested against:
  - `block_boundaries/bm_block_2017_4326.geojson`, for MP, OD and RJ blocks;
  - `assessment_unit_boundaries/assessment_unit_block_polygons_4326.geojson`, which links each
    polygon to its unit references.
- Only units whose `boundary_availability` is `AVAILABLE_ADMIN_BLOCK_POLYGON` (block equivalence
  verified) count as exact. Units with `..._EQUIVALENCE_PROBABLE` are joined but flagged.
- Polygon tests use EPSG:4326 coordinates as published by the source. Station coordinates are
  never snapped or moved.
- The result must be checked against the station's own India-WRIS district. A station that falls
  in a polygon of a different district is flagged, not reassigned.
- A geometry library is needed for this step (polygon tests and validity). The M7 checks did not
  cover self-intersection or overlap; that check is owed before the join.

## 3. Matches that need verified geographic aggregation
- **Tamil Nadu firkas** (state reports 2024/2025, 1,202 units): there are no polygons and no
  official identifiers. The only verified relation is firka → printed district.
  - Environmental data can be aggregated to the district only, and the result labelled as a
    district-level feature. It must not be presented as a firka observation.
  - Firka-level features require official firka boundaries first (TNGIS/TNeGA with permission,
    or IN-GRES).
- **Tamil Nadu 2023–2025 national list** (313 units, taluk names): taluk polygons are not
  available. The route is district-level aggregation until sub-district boundaries are obtained.
- **ET:** if ET is delivered per India-WRIS district, it stays a district feature. Splitting
  district ET across units by area or any other weight is not allowed.

## 4. Matches without enough spatial evidence (excluded until resolved)
- Rows with these `match_status` values in `official_assessment_units.csv`:
  `PROBABLE_CANDIDATE`, `AMBIGUOUS`, `UNRESOLVED`.
- Rows with these `review_status` values in `india_wris_district_crosswalk.csv`:
  `MANUAL_REVIEW_REQUIRED`, `UNRESOLVED`.
- Urban assessment units (MP 4, RJ 7): no administrative block polygon exists.
- All are listed in `data/audit/m7/unresolved_geography.csv`.

## 5. Boundary versions
| Use | Version | Limitation |
|---|---|---|
| Blocks (MP, OD, RJ) | Bharat Maps `BM_BLOCK_2017` (LGD 2017) | Precedes every assessment year (2020–2025). Blocks created after 2017 have no polygon (`administrative_changes.csv`, `NO_POLYGON_IN_BM_BLOCK_2017`) |
| Districts | `BM_DISTRICT_CURRENT` where present, otherwise `BM_DISTRICT_2017` | `year_stat` gives the vintage. Rajasthan's layer still has the 33 census-2011 districts |
| Assessment year Y | Record `boundary_version` and `temporal_note` on every joined row | A 2017 polygon applied to a 2025 assessment is a recorded mismatch, not an exact historical boundary |

## 6. Ambiguous matches
Ambiguous matches are never resolved automatically:
- Every joined row carries:
  - the unit's `match_status`;
  - the WRIS row's `review_status`;
  - the boundary equivalence code.
- Training-set builders select `EXACT` + `ACCEPTED_BY_RULE` + `AVAILABLE_ADMIN_BLOCK_POLYGON` for
  the primary dataset.
- Anything else goes into a separate, flagged sensitivity set, or is excluded.
- Units of different series are never merged, for example Tamil Nadu national 2020/2022,
  national 2023–2025 and the firka reports. Labels from one series are never copied to another
  series, even when names match.

## 7. Preventing future-data leakage
- An assessment year Y uses environmental observations only up to the end of that assessment's
  data period. The GWRA year Y is based on the hydrological year ending in March/June of Y; the
  exact cut-off is to be confirmed from each report.
- Observations after the cut-off are never used for an earlier label.
- Station membership is fixed from coordinates. It does not change when a later year shows a
  label change.
- Features from a unit series are computed only for the years in which that series exists.
- Official SOE and resource values are not predictors (M6 leakage rule).
