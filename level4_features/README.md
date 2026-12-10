# level4_features — M8 environmental fusion and feature engineering

Turns the collected groundwater, rainfall and ET partitions and the M6/M7 label and geography outputs into
leakage-safe ML feature tables and training-dataset candidates. **No model is trained here.**

Run everything with the isolated geo environment (shapely 2.2.0, pyproj 3.8.0, pyarrow 26.0.1). Never use the
collectors' `.venv`:

```powershell
.\.venv_geo\Scripts\python.exe -B level4_features\build_features.py --validate-offline   # synthetic fixtures
.\.venv_geo\Scripts\python.exe -B level4_features\build_features.py --status             # read-only
.\.venv_geo\Scripts\python.exe -B level4_features\build_features.py --check-readiness    # gates and blockers
.\.venv_geo\Scripts\python.exe -B level4_features\build_features.py --build              # refused while gates fail
.\.venv_geo\Scripts\python.exe -B level4_features\build_features.py --resume             # continue an interrupted build
.\.venv_geo\Scripts\python.exe -B -m unittest level4_features.tests.test_feature_pipeline -v
```

`--build --exploratory-snapshot <dir>` builds from a verified read-only snapshot (`SNAPSHOT_MANIFEST.json` with
sha256 per file). The output goes to `ml_features/_exploratory_snapshot/<name>/` and is never final.

## Modules (`src/`)
| Module | Role |
|---|---|
| `source_inventory` | Input contracts, schema-version checks, writer detection (lock / progress PID alive, export in progress), file stability, snapshot verification. Never opens a collector checkpoint. |
| `groundwater_features` | Partition → station-day values (semantics registry, QC exclusions, duplicate/conflict rules) → station-month → features. |
| `rainfall_features` | Partition → station-day totals for known observation types only → window, season, monthly, dry-spell features; no zero-filling. |
| `evapotranspiration_features` | District-day series; coverage always; numeric ET only when unit and quantity are verified. |
| `spatial_alignment` | Coordinate validation, STRtree point-in-polygon, edge / multiple / outside flags, certified request-district fallback. |
| `temporal_alignment` | Cutoff per year, history windows, `TimeGuard` that refuses any date after the cutoff. |
| `assessment_labels` | Label rows, unit ids (Trichy-safe), Saline separation, conflict exclusion, series merge. |
| `feature_fusion` | Unit + `ctx_district_*` features per row. |
| `coverage_validator` | Eligibility per dataset with reasons; exclusion records with resolvability. |
| `dataset_builder` | Column roles, missing indicators, quality report, split manifests, leakage assertions. |
| `dataset_manifest` | Output checksums, final status. |
| `pipeline` | Readiness gates, resumable partition processing, the build. |
| `fixtures` | SYNTHETIC offline fixtures (20 scenarios). |

## Key rules (details in the module docstrings and `config/m8_feature_config.json`)
- **Measurement semantics.** A value enters a feature only through a semantics entry:
  - VERIFIED values can be used in strict datasets;
  - PROVISIONAL values in the exploratory dataset only;
  - UNKNOWN values are excluded and counted.
- **Current groundwater status.** Telemetric GGZ is PROVISIONAL: negated to depth below ground, with the M1/M2 evidence in the config. Manual groundwater is UNKNOWN until the real export is inspected.
- **Groundwater canonical quantity.** `depth_bgl_m` (positive = below ground).
  - Manual and telemetric readings are never mixed (`gwl_*` = the primary mode, `gwl_telemetric_*` = the other).
  - Telemetry is reduced to station-days and station-months, so a 6-hourly station weighs the same as a quarterly well.
- **Rainfall.**
  - Daily interval totals: one reading per day; differing readings on one day form a conflict.
  - Accumulated types: used only with a declared reset rule.
  - Station totals: only with ≥ 90 % daily coverage; missing days are never zero.
  - Anomaly: excluded, because the baseline needs at least 10 years.
- **ET.** District level only (`ctx_district_et_*`). There are no numeric ET features while the unit or the physical quantity is unverified; it is never assumed to be mm.
- **Spatial assignment.** Point-in-polygon only. Edge, multiple-match and outside points are never assigned to the nearest polygon.
  - Blocks use the LGD 2017 layer; historical geometry makes a row PROVISIONAL (exploratory only).
  - Units without a polygon (e.g. TN firkas) get district context only.
- **Temporal.**
  - Every row carries `feature_start_date` and `feature_cutoff_date`. The 31 March cutoff stays EXPERIMENTAL until the user sets `temporal.cutoff_user_approved`.
  - 2020 rows have insufficient history, and earlier data is never invented.
- **Labels.**
  - Four classes; Saline goes to `saline_exclusion_records.csv`.
  - Conflicting sources: every record is excluded unless the user verifies precedence.
  - Agreeing series rows of the same certified unit and year are merged.
- **Datasets.**
  - A `strict_unit_level` (needs verified ET);
  - D `gwl_rainfall_variant`;
  - C `exploratory_partial`;
  - B `district_level_if_supported` is not built, because no official district target exists.
  - A dataset with no eligible row is not written.
- **Splits.** Manifests only (chronological, district-grouped k-fold, spatio-temporal), with leakage assertions and fold-only preprocessing rules. No scores.

## Outputs
- `data/processed/ml_features/{groundwater,rainfall,evapotranspiration,combined,training}/*.parquet`
- `data/audit/m8/*`
- `logs/m8/*`
- `_work/` (resumable intermediates)

Offline synthetic results are under `data/processed/ml_features/_offline_validation_SYNTHETIC/`.

## Dependency
`pyarrow` 26.0.1 is installed only in the isolated `.venv_geo`, used for Parquet output. Without it, the code falls back to gzip CSV plus `.meta.json`. The collectors' `.venv` is unchanged.
