# Handoff Report — M8: Environmental data fusion and feature engineering

## 1. Summary
- **Milestone ID:** M8
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date and time (local, with UTC offset):** 2026-12-04 02:30 +05:30
- **Resulting milestone status:** REVIEW PENDING (implementation and offline validation only). `MILESTONES.md` and `config/project.json` were **not** edited (prohibited in the M8 brief while the groundwater runner is active); the status must be recorded by the owner of those files.
- **Outcome:** M8 FEATURE PIPELINE IMPLEMENTED — AWAITING ENVIRONMENTAL COLLECTION. The real-data build is gated and refused today. No model was trained and no score was computed.

## 2. Files created
| Path | Purpose |
|---|---|
| `config/m8_feature_config.json` | Paths, input schemas, measurement-semantics registry, temporal / eligibility / spatial / label / split settings with justification |
| `level4_features/__init__.py`, `src/__init__.py`, `tests/__init__.py` | Package markers |
| `level4_features/build_features.py` | CLI: `--validate-offline`, `--status`, `--check-readiness`, `--build` (gated), `--resume`, `--exploratory-snapshot` |
| `level4_features/src/io_utils.py` | Atomic writes, hashing, Parquet (pyarrow) / gzip-CSV fallback, partition readers |
| `level4_features/src/source_inventory.py` | Contracts, schema checks, writer detection (PID query only), stability, snapshot verification, input manifest |
| `level4_features/src/temporal_alignment.py` | Cutoffs, history windows, `TimeGuard` |
| `level4_features/src/groundwater_features.py` | GW partition processing and features |
| `level4_features/src/rainfall_features.py` | Rainfall partition processing and features |
| `level4_features/src/evapotranspiration_features.py` | ET district series and features |
| `level4_features/src/spatial_alignment.py` | Coordinate validation, STRtree point-in-polygon, district resolver |
| `level4_features/src/assessment_labels.py` | Label rows, unit ids, Saline separation, conflict exclusion, series merge |
| `level4_features/src/feature_fusion.py` | Unit + district-context feature assembly |
| `level4_features/src/coverage_validator.py` | Eligibility per dataset and exclusion records |
| `level4_features/src/dataset_builder.py` | Column roles, missingness indicators, quality report, split manifests, leakage assertions |
| `level4_features/src/dataset_manifest.py` | Output checksums, final status |
| `level4_features/src/pipeline.py` | Readiness gates, resumable partition processing, build |
| `level4_features/src/fixtures.py` | SYNTHETIC offline fixtures (20 scenarios) |
| `level4_features/tests/test_feature_pipeline.py` | 22 offline tests with hand-derived expected values |
| `level4_features/README.md` | Module guide |
| `data/processed/ml_features/_offline_validation_SYNTHETIC/**` | Synthetic offline-validation trees (labelled SYNTHETIC in every output) |
| `data/audit/m8/readiness_report.json` | Readiness gates written by `--check-readiness` / refused `--build` |
| `logs/m8/m8_build_*.log` | Log of the refused build |

## 3. Files modified
| Path | Change |
|---|---|
| none outside the new M8 files | Collectors, orchestrator, queues, authorizations, checkpoints, `MILESTONES.md`, `config/project.json` untouched |

## 4. Files removed (if any)
| Path | Reason |
|---|---|
| `data/processed/ml_features/_smoke_real_format_m2_sample/` | Temporary output of this session's real-format smoke test (results recorded in section 6); removed to avoid confusion with the real build |

## 5. Commands executed
```text
.venv_geo\Scripts\python.exe -B level4_features\build_features.py --validate-offline   -> exit 0
  verified semantics: strict_unit_level 3 rows, gwl_rainfall_variant 3, exploratory_partial 6; 16 partitions
  default semantics : strict_unit_level NOT written (ET unverified), gwl_rainfall_variant NOT written (no eligible
                      row: manual GW semantics UNKNOWN), exploratory_partial 6
  interrupted/resume: "simulated interruption after 3 partition(s)"; resume processed 13, skipped 3; same row counts
.venv_geo\Scripts\python.exe -B -m unittest level4_features.tests.test_feature_pipeline -v  -> Ran 22 tests, OK
.venv_geo\Scripts\python.exe -B level4_features\build_features.py --status            -> exit 0 (read-only)
.venv_geo\Scripts\python.exe -B level4_features\build_features.py --check-readiness   -> ready_for_final_build: false
.venv_geo\Scripts\python.exe -B level4_features\build_features.py --build             -> exit 2, BUILD REFUSED (5 blockers)
.venv_geo\Scripts\python.exe -B level4_features\build_features.py --resume            -> exit 2 (no work state; use --build)
```

## 6. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| 20 fixture scenarios + 2 extra (22 tests) | unittest (above) | PASS | expected values derived by hand from the fixture definitions |
| GW features | test_01 | PASS | mean 11.5, std of [14,10,9,13], seasonal change −5, change_1y 1.0, Theil–Sen equal to an independent pairwise median |
| Manual vs telemetry | test_02 | PASS | separate columns; telemetry counted as 365 station-days rather than 1,460 readings |
| Accumulated vs interval rain | test_03 | PASS | counter decrease inside a day → day excluded; MPM (unknown) excluded (31 rows); 365-day total 1463 mm |
| No zero-fill | test_03b | PASS | 80 % coverage → total null; coverage 292/365 |
| ET district only | test_04 | PASS | conflicting district-day excluded; total 4.0×364 |
| Boundaries / edge / outside / multiple | test_05 | PASS | |
| Historical geometry | test_06 | PASS | exploratory only, PROVISIONAL |
| Missing coordinates | test_07 | PASS | district via certified request district; never a block |
| Cross-state duplicate names | test_08 | PASS | |
| Unit without polygon | test_09 | PASS | district context only |
| Conflict | test_10 | PASS | both sides excluded |
| Series sharing names | test_11 | PASS | not treated as a conflict |
| After cutoff | test_12 | PASS | 99 m and −500 readings refused; counts recorded |
| Missing history | test_13 | PASS | 2020 excluded from strict; not resolvable |
| Duplicates | test_14 | PASS | 1 exact duplicate collapsed, 1 conflicting time excluded |
| Incomplete partitions | test_15 | PASS | schema problem / export-in-progress / no partitions → blockers |
| Unverified ET | test_16 | PASS | no numeric ET columns; no empty datasets |
| Saline | test_17 | PASS | |
| District context | test_18 | PASS | |
| Split leakage | test_19 | PASS | |
| Interrupt and resume | test_20 | PASS | identical rows; second resume reprocesses 0 of 16 |
| Real-format smoke: labels | ad hoc, read-only | PASS | see below |
| Real-format smoke: polygons | ad hoc, read-only | PASS | see below |
| Real-format smoke: M2 telemetric sample | ad hoc | PASS | see below |
| Collectors undisturbed | Get-Process / CIM | PASS | 33588 / 27900 running since 2026-12-03 22:00:25 with m3 children; runner.lock pid 27900; M8 never opened any checkpoint |
| Existing tools test suite | not run | NOT RUN | M8 did not modify `tools/` |

Details of the real-format smoke tests:
- **Labels** (real files, 12,523 rows):
  - 214 Saline; 25 excluded:
    - 10 conflict rows: the 5 RJ-2023 state/national pairs; for Kota Urban, all three records (national, state p44 and the M7 duplicate p64);
    - 8 conflated Trichy rows, which keep distinct ids;
    - 7 M7 duplicates.
  - 10,735 candidates after merging agreeing series (1,550 merged).
- **Polygons:** 1,361 block polygons load, 5 of them repaired.
- **M2 telemetric sample:**
  - 13,012 readings → 3,249 station-days across 64 stations;
  - all 64 stations INSIDE a block polygon;
  - 13 Tamil Nadu wells requested as Coimbatore fall in Tiruppur, which was carved out of Coimbatore. They are flagged `POLYGON_DISTRICT_DIFFERS_FROM_REQUEST_DISTRICT`, and the polygon is used.

## 7. Blockers (real build refused; exact gate output)
- `source_ready:groundwater`: no finalized partitions; the writer lock and the progress file are held by live PID 27900.
- `source_ready:rainfall`: no finalized partitions.
- `source_ready:evapotranspiration`: no finalized partitions.
- `groundwater_semantics_primary_mode`: manual `*/m` = UNKNOWN. No manual rows have been inspected yet.
- `rainfall_semantics_any_type_verified`: MPS is PROVISIONAL; IPC, GPC, MPM and GPR are UNKNOWN.
- Non-blocking:
  - ET unit and quantity are unverified, so `strict_unit_level` is not built and `gwl_rainfall_variant` is.
  - The 31 March cutoff is not approved by the user, so datasets are marked EXPERIMENTAL.

## 8. Pending tasks
- **After collection finishes:** inspect the real manual groundwater export. Then decide the manual semantics entry: quantity, sign, and `transform_to_depth_bgl_m`.
- **Telemetric GGZ sign:** confirm it from an official field definition to move it from PROVISIONAL to VERIFIED.
- **Rainfall:** verify MPS daily interval semantics. Verify the reset rules of the accumulated types, or keep them excluded.
- **ET:** verify the unit and the physical quantity (actual vs reference ET).
- **User decisions:** approve or change the 31 March cutoff. Decide RJ-2023 source precedence, which is currently both excluded.
- **District-level dataset (B):** stays unbuilt unless an official district-level target is obtained.
- **Known limitation:** India-WRIS station coordinates are assumed to be EPSG:4326, because no CRS field is served.

## 9. Next recommended action
- **Independent verification** in a separate Claude Code session:
  - review the modules;
  - run `--validate-offline` and the unit tests with `.venv_geo`;
  - confirm that `--build` refuses.
- **When the collectors finish and the semantics are verified:**
  1. Run `--check-readiness`.
  2. Run `--build` (or `--resume`).
  3. Review `data/audit/m8/m8_final_summary.json` and `excluded_training_records.csv`.

## 10. Changes requiring independent review
- **Semantics registry and its evidence** (`config/m8_feature_config.json`): especially the telemetric negation, and the decision to leave manual groundwater UNKNOWN.
- **Eligibility thresholds and their justification:**
  - GW: ≥1 station, ≥3 observed months, pre- and post-monsoon readings;
  - rain: ≥90 % daily coverage;
  - ET: ≥90 % coverage.
- **Conflict rule:** every record of a disagreeing unit-year is excluded. This includes the Kota Urban duplicate pattern.
- **Series merge:** agreeing national and state rows of one certified LGD block and year become one row. The merged row takes the weakest geography status of its members.
- **Rainfall from district context:** the 365-day rainfall total may come from district context (`rainfall_allow_district_context`), because gauges are sparse.
- **Exploratory scope:** rows without unit geometry enter the exploratory dataset only with CERTIFIED_IDENTITY_NO_GEOMETRY status and a verified parent district.
- **Dependency:** `pyarrow` 26.0.1 is in the isolated `.venv_geo` only, used for Parquet output. A gzip-CSV fallback exists, and the collectors' `.venv` is unchanged.
