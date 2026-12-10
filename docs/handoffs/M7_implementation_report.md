# Handoff Report — M7 (part 1): Geographic reference and boundary data preparation

## 1. Summary
- **Milestone ID:** M7 (geographic reference preparation only; the final alignment of
  environmental data is not started).
- **Responsible session:** Claude Code implementation session. **Role:** implementation.
- **Date and time:** 2026-12-04 01:05 +05:30.
- **Resulting status:** the user decides. `MILESTONES.md` was not edited, because the groundwater
  collector reads project status files while it runs. The M7 prompt asked for no separate
  verification phase.
- **Outcome:** PARTIALLY COMPLETE. Source gaps are documented in section 7.

## 2. Files created
| Path | Purpose |
|---|---|
| `config/geography_four_state_config.json` | States, sources, pacing, allowed hosts, TLS chain pin, layers, sources checked |
| `level4_geography/prepare_geography.py` | CLI: `acquire` (resumable) and `build` (offline) |
| `level4_geography/src/official_boundary_sources.py` | LGD API and Bharat Maps ArcGIS REST fetch, raw storage with metadata |
| `level4_geography/src/georef_registry.py` | Checkpoint `data/checkpoints/geographic_references.sqlite` |
| `level4_geography/src/boundary_loader.py` | Esri JSON → GeoJSON (exact EPSG:3857 → 4326), geometry checks, point-in-polygon |
| `level4_geography/src/geographic_matcher.py` | Rule-ordered name matching (similarity never certifies) |
| `level4_geography/src/district_crosswalk.py` | LGD district reference, India-WRIS crosswalk |
| `level4_geography/src/assessment_unit_reference.py` | Unit references by state, source family and series; LGD block/taluk ids; boundaries |
| `level4_geography/src/geographic_coverage.py` | Administrative changes, unresolved items, coverage |
| `level4_geography/src/build.py` | Writes all outputs |
| `level4_geography/tests/test_geography.py` | 8 offline tests |
| `level4_geography/README.md`, `docs/m7_final_alignment_specification.md` | Usage; final-alignment specification |
| `data/raw/geography/**` (195 MB) | LGD responses, Bharat Maps pages and metadata, TLS chain certificate, each with `.meta.json` |
| `data/processed/geography/**` (251 MB) | GeoJSON layers and crosswalk CSVs |
| `data/audit/m7/*` | Inventories, geometry checks, changes, unresolved items, coverage, summary |

No file was modified outside these paths. Environmental code, configs, checkpoints and data, M6
labels, `MILESTONES.md` and `config/project.json` are unchanged.

## 5. Commands executed
```text
.venv\Scripts\python.exe -B level4_geography\prepare_geography.py --steps acquire   -> exit 0; 0 HTTP errors
    LGD: 4 states, 164 districts, 1,504 sub-districts, 1,392 blocks
    Bharat Maps: 4 state, 164 district (current), 153 district (2017), 1,361 block (2017) features
.venv\Scripts\python.exe -B level4_geography\prepare_geography.py --steps build     -> see m7_summary.json
.venv\Scripts\python.exe -B -m unittest discover -s level4_geography/tests -t .      -> Ran 8 tests, OK
```

## 6. Checks performed
| Check | Result |
|---|---|
| Unit tests (Mercator inverse, ring grouping and orientation, flags not repairs, matching rules, series separation, TLS pin) | PASS 8/8 |
| Geometry validity (closure, ≥ 4 points, area, finite, India extent, holes, duplicate ids and geometries) | 1,529 of 1,682 features OK. 153 flagged `SOURCE_IDENTIFIER_MISSING`: 152 in the 2017 district layer, where `Dist_LGD` = 0 in the source, and 1 block. Self-intersection and overlap NOT checked (no geometry library) |
| Block representative point inside the current polygon of its 2017 district code | 1,277 inside, 55 outside, 28 with no interior point. All 55 sampled outside cases are blocks moved to districts created after 2017 (MP: Maihar, Mauganj, Pandhurna; RJ: 2023 districts) |
| Layer completeness (object ids listed = features stored) | complete for all 16 layer × state queries (`official_boundary_inventory.csv`) |
| M6 reference keys covered | 3,067 / 3,067 |
| Exact-match spot check (6 random rows) | correct LGD block, district and polygon |

## 7. Blockers and source gaps (none bypassed)
- **IN-GRES** (official assessment-unit GIS): DNS failure. No official assessment-unit polygons.
- **Tamil Nadu:** no public firka or taluk polygons and no official firka identifiers.
  - TNGIS has no public OGC endpoint, and its terms restrict republication.
  - The TN Revenue Commissionerate firka list returns 404.
  - Firka → district relations come from the official GWRA report.
- **Survey of India and Bhuvan:** downloads require registration. Not used.
- **India-WRIS GeoServer:** the redirect is broken.
- **Block polygons are LGD 2017:**
  - 43 Rajasthan and 6 Tamil Nadu current LGD blocks have no polygon;
  - every unit polygon carries a 2017-versus-assessment-year temporal note.
- **No LGD district codes in the 2017 district layer:** it is kept, but not linked by identifier.
- **M6 defect found:** `official_labels.csv` has empty `district_normalized` and
  `assessment_unit_name_normalized` columns. M7 recomputes them in memory with M6's
  `normalize_name`. The M6 file was not changed; it needs an M6 fix.
- **M6 parsing artifacts surfaced by M7:** they appear as uncertified parents in
  `administrative_changes.csv` (`LABEL_DISTRICT_SET_CHANGED`):
  - RJ-2023 district names "MADHOPURSAWAI", "MADHOPURSIKAR" and "SAWAI" (a wrapped "SAWAI
    MADHOPUR");
  - OD-2023 "GOPABANDHU";
  - MP state-report district carry-over (PANNA/SHAHDOL between years).
  M7 did not certify these. They need an M6 parser fix.

## 8. Pending tasks
- Manual review queues:
  - 804 candidate units, 133 unresolved units;
  - 8 candidate and 3 unresolved India-WRIS districts;
  - all listed in `data/audit/m7/unresolved_geography.csv`.
- Obtain firka and taluk polygons (TNeGA permission, or IN-GRES from another network).
- A geometry library check (self-intersection, overlap) before the point-in-polygon step.
- The rainfall and ET district registries have not been collected yet. Extend the India-WRIS
  crosswalk when they exist; RF/ET district ids may differ from the GWATERLVL ids.
- Final alignment after collection, per `docs/m7_final_alignment_specification.md`.

## 10. Changes requiring review
- `VERIFIED_BY_UNIT_CONSISTENCY` parent rule.
- Count-based Tamil Nadu series level:
  - 2023–2025 = taluk level: counts equal LGD taluk counts in 30/34 districts;
  - 2020–2022 = sub-taluk: 4.0× the LGD taluk count.
- Block equivalence codes: `BLOCK_VERIFIED_*` only where the source text defines its units as
  blocks or prints the type BLOCK.

## 11. Addendum 2026-12-04: M6/M7 data correction and mapping readiness
Implementation session, same role. Full details: `docs/m7_mapping_readiness_and_m8_feature_specification.md`.
- M7 rebuilt on `official_labels_corrected.csv`. The config input `m6_labels` was changed; the
  first M7 crosswalks and audit are kept in `data/processed/geography/m7_original_20261204/`
  (SHA256SUMS).
  - Unit references: 4,818 → 4,765. Wrongly split references merged, and 61 defective M6 keys
    (e.g. `MADHOPURSAWAI`) are gone.
  - No surviving reference changed status.
- New code:
  - `level4_geography/src/wris_crosswalk_review.py`;
  - `level4_geography/prepare_mapping_readiness.py`;
  - `level4_geography/validate_geometry.py`, which runs only in the new isolated `.venv_geo`;
  - 2 tests added (10/10 pass).
- New dependency, isolated: `.venv_geo` with shapely 2.2.0 and pyproj 3.8.0, created from
  `.python313`. Justification: the prompt requires validity, self-intersection, overlap and CRS
  checks, which the pure-Python M7 code could not do. The shared `.venv` is unchanged (it still
  has no shapely). `/.venv_geo/` was added to `.gitignore`.
- One network request: the LGD district list for Chhattisgarh (state 22), as evidence that
  India-WRIS id 596 "Rajnandgaon" belongs to Chhattisgarh. It is stored under
  `lgd/districts_out_of_scope/` with `.meta.json`.
- Results:
  - India-WRIS: 188/194 certified (+5), 5 candidates, 1 out-of-state discrepancy.
  - Geometry: CRS check PASS; 5 invalid blocks repaired in a derived copy only (area change 0 %); no overlaps.
  - Units: 551 `CERTIFIED_IDENTITY_AND_GEOMETRY`; 815 `HISTORICAL_GEOMETRY_REVIEW`.
- New M7 defect found: unit keys use the normalized name. TN firkas "TRICHY NORTH" and
  "TRICHY-NORTH" (and SOUTH) are distinct but share a reference. They are marked
  `UNRESOLVED_CONFLATED`; fixing the key is pending.
- `MILESTONES.md` and `config/project.json` were not edited.
