# Handoff Report — Level 7C: H12 feature set v2 (no model training)

## 1. Summary
- **Milestone ID:** Level 7C (training phase; feature set v2 under ADR-0019).
- **Responsible session:** Claude Code implementation session.
- **Role:** implementation.
- **Date and time:** 2026-12-11, IST (+05:30). The build finished at 14:00:16 UTC.
- **Resulting status:** **REVIEW PENDING.** Independent verification (ADR-0013) and the operator's approval are needed.
- **Nothing is committed or pushed.** Level 7C did not authorize a commit.
- **Release:** `data/processed/h12/level7c_features_v2_20261211/`, status `BUILT_PENDING_INDEPENDENT_VERIFICATION`.
  - `h12_feature_dictionary_v2.csv`: sha256 `571fe55c253fd01b3168db741333957259049e305feed5171656e180a279f1c2`.
  - `GWL_IMD_PRIMARY/h12_v2_feature_table_gwl_imd_primary.csv.gz`: 1,462 rows, sha256 `ec566ff2df01bd738b66a43850595d4544d2df2d2c2d831350b0c256822c508b`.
  - `GWL_ONLY_SENSITIVITY/h12_v2_feature_table_gwl_only_sensitivity.csv.gz`: 1,462 rows (same rows, without the IMD columns), sha256 `c78d69ad4dc1b3bb63fafa1795c21d1e62e7d95e1a6cdccecd00540e9291daf7`.
  - `manifest.json` (top level): sha256 `24347b433c333cc4b9666754b45fd6a45b2586d29bb1d827d1209d0c99bfe1c1`. It records the input, code and static-layer hashes and the checks.
- **Rows:** the Level 7B GWL + IMD design.
  - MP, Odisha, Rajasthan and Kerala, target years 2022–2025.
  - Classes: Safe 1,102, Semi-Critical 142, Critical 29, Over-Exploited 189.
  - Rebuilt with the unchanged Step 4 code on the Level 7B label file, which is pinned by the sha256 in its manifest.
- **The two tables are never pooled.**

## 2. Columns (full detail in the dictionary: source, vintage, publication date, unit, time span, availability)

| Group | Columns | Role | Availability rule / status |
|---|---|---|---|
| v1 groundwater depth (unchanged), per mode (manual, telemetric) | `gwl_{m}_pre_monsoon_depth_m`, `_post_monsoon_depth_m`, `_fluctuation_m`, `_window_median_depth_m`, `_march_recession_depth_m` | FEATURE | observations ≤ C(T), asserted per row (Step 4) |
| state-year z-scores | `<each v1 depth column>_state_year_z` (within state × target year, sample sd, missing if fewer than 5 values) | FEATURE | derived from the above |
| multi-year trend (Sen's slope) | `gwl_{m}_pre_monsoon_trend_m_per_yr`, `gwl_{m}_post_monsoon_trend_m_per_yr`: the median over the block's stations of each station's Theil–Sen slope of its yearly seasonal median, years 2020..T-2, at least 2 years per station; positive = deepening | FEATURE | observations ≤ C(T) |
| station counts | `gwl_{m}_n_stations`, `gwl_{m}_trend_n_stations`, `gwl_{m}_trend_max_years` | **QUALITY** (station count is removed as a predictor, brief step 2) | — |
| prior category | `prior_published_category`: the latest official category of the same certified block with approved availability ≤ C(T); otherwise `MISSING` | FEATURE (the single ADR-0019 D1 allowlisted name) | `config/label_availability_approved.json`, asserted per row |
| prior age | `years_since_prior` | **ADR_BLOCKED** (see §7) | ADR-0019 D1 forbids "the age of that category" |
| IMD rainfall (GWL_IMD_PRIMARY only) | `imd_monsoon_jjas_total_mm`, `imd_water_year_total_mm`, `imd_water_year_anomaly_pct`, `imd_monsoon_anomaly_pct` (anomaly vs the block's own 2018..T-2 mean of full years); `imd_land_area_fraction` is QUALITY | **FEATURE_PENDING_AVAILABILITY** | publication dates UNKNOWN (ADR-0019 D3; Level 7B §7.1) |
| land use | `worldcover_cropland_share` (class 40 / pixels with any class); `worldcover_vintage` is QUALITY | FEATURE | latest vintage published ≤ C(T): none for 2022, 2020 v100 for 2023, 2021 v200 for 2024–2025 |
| population | `worldpop_density_per_km2` (WorldPop 2020 1 km, UN-adjusted / geodesic block area) | FEATURE | published 2020-06-20 ≤ C(2022) |
| state | `state_categorical` | FEATURE | ADR-0019 D2, static administrative |
| flags | `kerala_label_review_pending` (Level 7B §7.3; Level 8A is under review) | QUALITY | — |

The ID, GROUP, TARGET and AUDIT_ONLY columns are the Step 4 set, plus `label_availability_approved` and `fit_eligible_heldout_2023/2024/2025`.

**Predictors (28, identical in both tables):**
- 20 depth and z-score columns;
- 4 trend columns;
- `prior_published_category`, `worldcover_cropland_share`, `worldpop_density_per_km2` and `state_categorical`.

**Layers asked for but left out:**

| Requested layer | Result | Reason |
|---|---|---|
| Irrigated-cropland share | **left out** | WorldCover has no irrigated class. Bhuvan LULC needs a login, which the earlier sessions found blocked. |
| Minor Irrigation Census well density | **left out** | The brief's rule. The 5th census (reference 2013-14, published 2017) has no block-level table: its published tables are district- or village-wise. The 6th census (published Aug 2023) would qualify only for T = 2025. A one-year feature is not useful, and it also has no block table. |
| Aquifer type (CGWB principal aquifer map) | **left out** | Two probe requests failed. India-WRIS WMS `GetCapabilities` returned HTTP 404, and `india-wris.nrsc.gov.in` does not resolve. No other approved host exists. |

## 3. Static layers downloaded (the only network use; plan `config/level7c_static_layers_plan.json` was written before the first request)
- **Archive:** `data/raw/static_layers/`. Every request is logged with sha256 in `download_manifest.jsonl` (52 entries).
  - Files are written to `.part`, hashed, then renamed. Nothing is overwritten.
  - Host allowlist enforced, including on redirects.
- **WorldPop 2020 1 km UN-adjusted, India** (doi 10.5258/SOTON/WP00671, published 2020-06-20):
  - 1 file, 18,313,124 bytes, sha256 `27d08e3e…` (full hash in the manifest).
- **ESA WorldCover 2020 v100** (doi 10.5281/zenodo.5571936, published 2021-10-20) and **2021 v200** (doi 10.5281/zenodo.7254221, published 2022-10-28):
  - 23 three-degree tiles each: 45 archived plus one test tile already present (`EXISTS_NOT_REFETCHED`). About 4.0 GB.
- **Plan revision before the bulk download, recorded in the plan:**
  - The COG overviews are MODE-resampled. A check showed they bias cropland toward the dominant class by about 4 points.
  - So whole level-0 tiles were downloaded and counted exactly over 8 × 8-pixel cells, each assigned by its centre.
- **Other requests:**
  - 2 failed aquifer probes;
  - one IFD probe and one resampling check, which were range reads.
- **No India-WRIS time-series request** was made, and no other host was contacted.

## 4. Zonal statistics (`level7c_features/static_zonal.py`; outputs in `data/interim/level7c/static/`)
- **Blocks:** 1,126 BM_BLOCK_2017 polygons: MP 313, Odisha 314, RJ 347, Kerala 152.
  - 6 invalid polygons were repaired with `make_valid` (flag `polygon_repaired`).
  - Area is geodesic (pyproj).
- **Sanity checks:**
  - **WorldPop 2020 state totals:** MP 84.06 M, Odisha 46.47 M, RJ 80.20 M, Kerala 33.91 M, in line with 2020 projections.
  - **Block areas** sum to the official state areas: 308k, 156k, 342k and 38.9k km².
- **WorldCover pixel coverage** (assigned pixels × pixel area / block area) is 1.003–1.005 at minimum. Assigning cells by centre slightly overcounts at block edges. The share is a ratio, so this cancels.
- **Kerala cropland share is about 1% (median).** WorldCover maps coconut, rubber and other plantations as tree cover (class 10), so this column means something different in Kerala. **Interpret Kerala's cropland share with care.**
- **The two WorldCover versions use different algorithms** (ESA's v200 notes). A 2023 row (2020 v100) and a 2024 row (2021 v200) are not strictly comparable. State medians fall 2–5 points from v100 to v200.

## 5. Checks performed by the builder (all passed; `logs/level7c/build_v2.log`)
- **Dictionary contract** (`checks.dictionary_problems`):
  - every predictor has role FEATURE, an OK availability status, and a name that clears the ADR-0017 / Step 4 forbidden patterns;
  - the only ADR-0019 allowlisted name is `prior_published_category`;
  - no ADR-0019 D1 deny pattern matches (`years_since`, `prior2`, `category_prev`, `neighbour`, `transition`, `target_enc`, …);
  - no MS4/MSL datatype is used.
- **Row set** equals the Level 7B GWL + IMD candidate set (1,462).
- **v1 groundwater values and station counts** reproduce the Level 2 GWL_ONLY table exactly on all 1,165 MP/OD/RJ rows.
- **Observation dates ≤ C(T)** for every row (the Step 4 `_feature_row` assertion), and `feature_observation_dates.csv` was written.
- **Prior:** for every non-MISSING row, the approved availability of the chosen label is ≤ C(T). The 2017 date is UNKNOWN, so priors from 2017 are never used.
- **Static vintage:** the WorldCover vintage is the latest one published ≤ C(T), and WorldPop's publication date is ≤ C(T). Both asserted per row.
- **Inputs:** the IMD daily files are hash-checked against the Level 7B IMD manifest, and the static covariates against their own manifest.

## 6. Tests and verification commands (actual results)

| Test / check | Command | Result |
|---|---|---|
| Level 7C tests (19) | `.venv_geo\Scripts\python.exe -m unittest discover -s level7c_features/tests -t . -v` | **PASS** (19/19) |
| Same, in `.venv` (no shapely) | `.venv\Scripts\python.exe -m unittest discover -s level7c_features/tests -t .` | **PASS**, with 1 skip: the `build_v2` dictionary test needs `.venv_geo` imports |
| Foundation check | `.venv\Scripts\python.exe tools\verify_m0.py` | **PASS** |
| EDA | `.venv_ml\Scripts\python.exe -m level7c_features.eda_v2` | done → `reports/level7c_features_v2_eda.md`, CSVs in `data/audit/level7c/eda/` |

**The tests cover:**
- C(T);
- the WorldCover vintage per year, and publication on the cutoff day;
- the Minor Irrigation Census rule;
- forbidden and denied names (`years_since_prior`, `category_prev2`, …) and the prior allowlist;
- refusal of pending-availability predictors and of station counts as predictors;
- duplicate columns;
- the full `build_v2.dictionary()` contract;
- the prior gate: the approved dates, unknown dates and same-year conflicts;
- Sen's slope, including robustness to an outlier;
- z-scores with fewer than 5 values and with zero spread.

## 7. Open operator decisions
1. **IMD publication dates (ADR-0019 D3).** The four IMD columns are built but are not predictors.
   - The water-year columns include Jan–Mar T-1. Those days sit in yearly files that cannot have been published by C(T) = 31 Mar T-1.
   - A version ending 31 Dec T-2 would need evidence that IMD released the year-(T-2) file before 31 Mar T-1.
   - The Level 7D rainfall sensitivity tests this lag without claiming the dates.
2. **`years_since_prior`** conflicts with ADR-0019 D1, which forbids "the age of that category". It is kept only as an ADR_BLOCKED audit column.
   - Under the approved dates it is nearly a constant of T: 3 in 2023 (where a prior exists), 2 in 2024 and 2025.
   - So it adds little beyond the year in any case.
3. **Coverage limits that matter for modelling:**
   - 2022 has no prior for any row, no trend (a single year), and no WorldCover map;
   - Kerala 2022–2023 has no prior;
   - manual-mode coverage in 2025 is 22%.
4. **Kerala label review:** Level 8A (another session) is REVIEW PENDING. The rows carry `kerala_label_review_pending = True`.

## 8. Files created (none modified outside new files; Level 7B files untouched)

| Path | Purpose |
|---|---|
| `config/level7c_static_layers_plan.json` | collection plan, with the scope revised before the bulk download |
| `level7c_features/__init__.py`, `static_download.py` | allowlisted, hashed downloader and minimal TIFF IFD reader |
| `level7c_features/static_zonal.py` | WorldPop and WorldCover block statistics |
| `level7c_features/checks.py` | pure dictionary and availability checks |
| `level7c_features/build_v2.py` | v2 builder (Step 4 code reused unchanged) |
| `level7c_features/eda_v2.py` | descriptive EDA, no training |
| `level7c_features/tests/` | 19 tests |
| `reports/level7c_features_v2_eda.md` | EDA report |
| `docs/handoffs/LEVEL7C_FEATURES_V2.md` | this report |
| `data/raw/static_layers/…`, `data/interim/level7c/…`, `data/processed/h12/level7c_features_v2_20261211/…`, `data/audit/level7c/…`, `logs/level7c/…` | git-ignored data and logs |

**New dependencies:** none. The existing `.venv_geo` (shapely, pyproj) and `.venv_ml` (pandas, Pillow) were used.

## 9. Next recommended action
- An independent verification session reproduces the build and checks the leakage and availability rules.
- The operator rules on §7 items 1–2.
