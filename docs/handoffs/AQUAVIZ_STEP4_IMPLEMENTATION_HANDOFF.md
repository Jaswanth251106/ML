# Handoff Report — Step 4 of 5: H12 dataset construction (scientific safety and integration)

## 1. Summary
- **Milestone ID:** Step 4 `step4_h12_20261210` (ADR-0017 H12 BLOCK pilot: MP, Odisha, Rajasthan; target years 2022–2025)
- **Responsible session:** Claude Code implementation session (2026-12-10). It did not write or verify Step 2 v2 or Step 3 v3.
- **Role:** implementation
- **Date and time:** 2026-12-10, about 19:15–20:40 IST (UTC+05:30)
- **Resulting status:** **PARTIALLY BUILT — BLOCKED ON OPERATOR APPROVALS; REVIEW PENDING.**
  - Built: the geographic QA, the exclusion manifests, the quality-eligibility manifests, the F4 test fix, the feature dictionary, the approval-gated builder, and a recommended-policy dry run of BLOCK attrition and class support.
  - **Not built:** the H12 feature table. No approval-dependent dataset was generated.
  - No model was trained, and no preprocessor was fitted.
- **Ownership and safety (Phase 0):**
  - Only two `headroom` MCP helpers were running; there was no collector or other project process.
  - No other session had written to `data/audit`, `docs/handoffs` or `docs/milestone_reports` since 16:27.
  - Resources: 1.6 GB free RAM of 16 GB; 58 GB free on E:, 1.6 GB on C:. The QA run took about 3.5 min.
  - Checkpoints were hashed (read only) before and after the run and are identical (§6).
  - Run 477 is untouched.

## 2. Approvals (Phase 0)
- **No V3-D1…D8 approval exists in any versioned artifact.**
  - The only mentions are the v3 register, the v3 handoff and the v3 verification, all of which say "pending".
- This session created the versioned decision artifact `config/step4_h12_operator_decisions.json`, with **every status `PENDING`**. It also wrote the register `docs/handoffs/AQUAVIZ_STEP4_OPERATOR_DECISION_REGISTER.md`.
- **Still missing (mandatory for the build):**
  - V3-D1 (GGZ sign)
  - V3-D3 (pre-monsoon)
  - V3-D5 (90% rainfall)
  - V3-D6 (Tier A primary)
  - V3-D7 (pin, no run 477)
  - S4-D2 (strict polygon matching)
  - S4-D3 (aggregation and feature dictionary v1)
- **Optional, with conservative defaults:**
  - V3-D2 (default: exclude)
  - V3-D4 (default: ≥ 4 only)
  - V3-D8 (recommended before the build)
  - S4-D1 (default: do not apply corrections)
  - S4-D4 (default: GWL-only not authorized)
- **Recommended design:** the conservative restricted design in the register §"Conservative restricted research design".

## 3. Conditions C1–C7 (v3 verification §H)
| # | Condition | Status | Evidence |
|---|---|---|---|
| C1 | Assign stations to BLOCKs by validated coordinates; abstain on defective stations; never use the partition state | **Satisfied in code and QA outputs** | `station_location_qa()`, `decide_location()`, `assign_block()`. 22,163 GWL and 838 rainfall stations classified. Only `LOCATED_IN_FILED_STATE` stations in exactly one 2017 polygon are usable. Tests cover (0,0), lat = lon, swap, cross-state and near-boundary cases. |
| C2 | Exclude `CONFLICT_FLAGGED` | **Satisfied** | Row filter for every date (`gwl_row_admissible`). 627 excluded, 0 inside 2022–2025 windows. Fixture test with a flagged row inside a window. Mutation check: removing the filter fails 3 tests. |
| C3 | Enforce the v3 contract via `check_feature_codes()` | **Satisfied** | Called on every station-window's code set. The row filter refuses MS4, MSL and unknown codes before the depth test. The predictor-name guard refuses `ms4`/`msl` and ADR-0017 forbidden names. The legacy `config/m8_feature_config.json` is not used. |
| C4 | Manual Tier A only; `primary_eligible`; never zero-filled | **Satisfied** | Tier/flag consistency is checked on every row (0 inconsistencies). Coverage counts accepted days only; missing days stay missing. Tier B is reported in `*_SENSITIVITY_ONLY` columns. |
| C5 | Pin the inputs | **Satisfied** | `verify_inputs()` checks pinned hashes: the v3 GWL file, the v3 MPS `manifest.json` and the Step 2 v2 labels. It checks the 21 pilot GWL partitions against the export manifest and the 21 MPS daily partitions against the v3 manifest. It runs before and after the build (`inputs_unchanged: true`). |
| C6 | EMPIRICAL / PROVISIONAL labels, `polygon_vintage = 2017` on every row | **Satisfied (candidate rows and feature schema)** | Every candidate row carries `gwl_sign_convention=SIGN_CONVENTION_EMPIRICAL`, `rf_daily_total_semantics=TIER_A_24H_PROVISIONAL`, `rf_completeness_threshold=GE90_PROVISIONAL`, `boundary_limitation`, and `assembly=RETROSPECTIVE_ASSEMBLY_DEC2026_NOT_OPERATIONAL`. `polygon_vintage` is 2017, or `NO_CERTIFIED_POLYGON` for ineligible rows. |
| C7 | BLOCK abstention by state, year, mode and class before training | **Satisfied as a dry run** | `h12_block_attrition_by_state_year_DRY_RUN.csv`, `h12_class_distribution_by_state_year_DRY_RUN.csv` (including the split by GWL mode), and the per-row reasons in the candidate manifest. These must be recomputed by the approved `build` and independently verified. |

## 4. Results
### 4.1 Geographic station corrections (Phase 1)
**Rainfall** (838 Manual stations): 823 are located in their filed state and each falls in exactly one block. The other 15 are excluded from matching:

| Status | Stations | Detail |
|---|---:|---|
| Cross-state relocation **proposed, not applied** (S4-D1) | 6 | 4 RJ SW filed under MP: RJBLR0675, RJCHR1053, RJJPR1668, RJPAR2555. 2 MP SW filed under Odisha: 026MP31Rjngr, 110MP41Krnja. All HIGH confidence: coordinates, operating agency and code namespace agree. |
| Outside all pilot polygons | 5 | 4 Maharashtra SW (Bhanwad, Khadakwagh, Malunja, Solegaon). RJJLR1852 plots 60 km west of Rajasthan, so its coordinate is wrong; excluded, not corrected. |
| Within 2 km outside the filed state's polygon | 4 | 033-wgdngp (0.13 km), 047-LYDAGRA (0.05), 035-LYDAGRA (0.00), 028MP42Amktk (0.53, Amarkantak). Polygon precision limits; no block contains them. |

**Mechanism.** The raw pages (read only) show that India-WRIS returned these stations through **tehsil-name homonyms**:
- RJ Shahpura for the MP Dindori query;
- MP Rajnagar for Odisha Kendrapara/Rajnagar;
- MP Karanjia for Odisha Mayurbhanj/Karanjia;
- Maharashtra Gangapur for Rajasthan Sawai Madhopur/Gangapur.

Its `state` and `district` fields echo the query. They are not location evidence.

**Groundwater** (22,163 pilot stations; 20,608 with an H12 window):

| Status (stations with a window / all) | Stations |
|---|---|
| (0,0) | **292** / 365. With windows: 291 RJ GW and 1 MP; 729 Manual and 279 Telemetric windows, including **636 RJ ≥ 2 Manual** windows. |
| Lat/lon swapped (all Odisha GW Telemetric) | **11** / 15. Swap proposed, not applied: 10 HIGH (swapped point in Odisha and in the source district) and 5 MEDIUM. |
| Lat = lon | 1 / 1 (PCSTAMP0169) |
| Out of range | 0 / 3 |
| Coordinates in another pilot state | 7 / 7. 6 are evidence conflicts (agency or namespace contradicts the coordinates; RJ GW wells plotting in MP, and 1 MP well in RJ). 1 is a proposed relocation (CGWB 231801076194501, RJ-filed, located and code-encoded in MP). |
| Outside all pilot polygons | 19 / 20. For example, 6 CGWB "MP" wells whose 15-digit codes encode locations east of the MP border (consistent with Chhattisgarh; no Chhattisgarh polygon is loaded), and MP telemetric wells whose coordinates are consistent with Maharashtra and Uttar Pradesh. |
| Within 2 km outside the filed state | 14 / 14 |
| Usable (one block) | 20,264 / 21,738 |

- **Windows lost.** Location QA removes **41** primary sign-restricted station-windows. 0 primary windows are lost to (0,0): those stations never pass the four-reading gate.
- **CGWB code caveat.** A CGWB well code matches its reported coordinates to the arc-second. It confirms the coordinate was transmitted unchanged, not that it is right.

### 4.2 Groundwater conflicts and contract (Phase 2)
- **Conflict rows.** All **627 `CONFLICT_FLAGGED` RJ rows** are excluded (`gwl_conflict_flagged_exclusions.csv`):
  - they are dated 2025-12-31..2026-03-31;
  - 0 fall inside a 2022–2025 window;
  - no other quality flag occurs.
- **Agreement with v3.** The filtered re-evaluation reproduces the v3 station-window file exactly for all **53,191 pilot windows**, with 0 differences in `n_readings`, primary gate, sign class, datatype codes and the restricted flag.
- **Datatype guard.** MS4, MSL and unknown codes are refused at the row level. The fixture asserts the 4 MS4 rows are counted as `EXCLUDED_CODE_DERIVED_FROM_GGZ_RESTRICTED` and never depth-tested.

### 4.3 Rainfall coverage after geographic QA (Phase 3; stations with ≥ 90% Tier A days)
"Filed" is the v3 basis. "Located" is the basis after geographic QA. Proposed relocations are reported separately in `rainfall_temporal_coverage_audit.csv`.

| State | 2022 filed → located | 2023 | 2024 | 2025 |
|---|---|---|---|---|
| MP | 144 → 140 | 131 → 126 | 59 → 53 | 49 → **46** |
| Odisha | 37 → 35 | 16 → 15 | 17 → 16 | 1 → **0** |
| Rajasthan | 327 → 326 | 331 → 329 | 327 → 325 | 231 → 230 |

- **80% and 95% thresholds.** The located counts at 80% and 95% are in the audit file. For example, 2025 at 80 / 90 / 95% is MP 47 / 46 / 46, OD 0 / 0 / 0, RJ 258 / 230 / 159.
- **Tier A+B** is sensitivity only. In 2025 it gives MP 90 and OD 9.
- **Daily partitions.** All 1,096,160 Tier A/B daily rows pass the checks:
  - no duplicate station rain-day;
  - 0 inconsistent Tier/primary flags;
  - every period ends at 08:30;
  - no negative values;
  - 903,681 explicit zero days.
- **Missing-day manifest.** Accepted-day counts agree with the v3 missing-day manifest for all 2,339 pilot station-windows (0 differences).

### 4.4 Safe test isolation (Phase 4, F4)
**Finding.** The v3 version of the test was not safe, and passing a sandbox `--config` alone would not have fixed it:
- `load_config()` and `load_queue()` bind `root=ROOT` at definition time.
- `inside_root()` refuses any path outside the real project.

**New tests** in `level2_rainfall/tests/test_rainfall_collector.py`:
- **The test environment:**
  - The config and queue are rooted in a temporary directory and built from literals. No live file is read.
  - The CLI loaders are patched to return them.
  - The network is blocked at `HttpsTransport.__call__`, `socket.socket.connect` and `socket.create_connection`.
  - `Checkpoint` is replaced by a recorder.
  - A `sys.addaudithook` recorder captures every `open`, `sqlite3.connect` and socket event while the CLI runs.
- `test_cli_refuses_without_approval_and_sends_nothing`: exit 2 with the `REFUSED (no request sent)` text and no `CONFIG ERROR`. No checkpoint, sqlite, socket or production-path event occurs, and nothing is written in the sandbox.
- `test_isolated_sandbox_never_resolves_production_paths_even_if_the_guard_regressed`: an approved sandbox queue simulates a regressed guard. The only checkpoint path requested is inside the sandbox; no production path is opened; the log goes to the sandbox.
- `test_isolated_sandbox_config_contains_no_production_path`: every storage path is inside the sandbox and outside the project. The detector itself flags the production db, WAL, log folder and any `sqlite3.connect`.
- **Historical record preserved:** `test_recorded_live_approval_is_preserved` still reads the 2026-12-04 approval record (read only).
- Result: rainfall suite 27 tests OK.

### 4.5 H12 feature policy (Phase 5/6)
- **Status.** The policy is **proposed in the dictionary, not approved**: `data/audit/step4_h12_20261210/h12_feature_dictionary.csv`.
- **Features.** There are 16 FEATURE columns:
  - per GWL mode (Manual, Telemetric): station count, pre-monsoon depth, post-monsoon depth, fluctuation, window-median depth, March recession depth;
  - rainfall: station count, mean daily rate over accepted days, Jun–Sep rate (only with ≥ 90% season completeness), wet-day fraction.
- **Non-feature roles:** ID, GROUP (district LGD), TARGET, AUDIT_ONLY (publication dates), STATUS and BASELINE_ONLY (publication-gated persistence prior). `check_predictor_columns()` refuses any non-FEATURE column and any ADR-0017 forbidden pattern.
- **Window and cutoff:** feature window 1 Apr T-2..31 Mar T-1; cutoff 31 Mar T-1, the whole day counted (tested).
- **Label timing.**
  - Labels use `earliest_verified_availability` only to decide chronological fit eligibility; it is never a feature. The 87 RJ-2023 witnesses are preserved through that field.
  - Unknown dates are never treated as available.
- **Build gate.** `build` is implemented and tested on a synthetic fixture (reproducible SHA-256). On real data it refuses with exit 2 until approvals are recorded.

### 4.6 Attrition, class distribution and 2025 populations (Phase 7; dry run)
Full tables are in `docs/handoffs/AQUAVIZ_STEP4_H12_FEASIBILITY_AND_CLASS_SUPPORT.md`.

**Attrition:** 3,757 candidates → 3,643 with a valid label → 2,183 with valid geography → 1,165 GWL-eligible and 579 rainfall-eligible → **233 joint**. The joint rows are 2022: 35, 2023: 46, 2024: 100, 2025: 52, covering 130 BLOCKs in 62 districts.

**Joint classes:** Safe 78, Semi-Critical 17, Critical **12**, Over-Exploited 126.
- **All Critical and Over-Exploited joint rows are in Rajasthan.**
- MP joint rows are 58 Safe and 5 Semi-Critical; Odisha joint rows are 18 Safe.
- Odisha 2025: **0** joint.

**2025 chronological populations:**
- Fit: **81** rows (S 24 / SC 2 / C 4 / OE 51; 61 blocks, 32 districts), down from 1,090 before environmental matching.
- Test: **52** rows (S 14 / SC 5 / C 2 / OE 31; MP 15, RJ 37, OD 0).
- Held-out 2023 and 2024 have 0 fitting rows.

### 4.7 Evaluation readiness (Phase 8)
The candidate rows carry everything later evaluation needs:
- `district_lgd_code` (group), `block_lgd`, `source_record_id`, `official_report`, `source_page` and `source_document_sha256`;
- publication dates, `fit_eligible_when_heldout_{2023,2024,2025}`;
- the persistence prior (BASELINE_ONLY) and the state.

These support district-grouped, chronological, combined, majority, state-majority and persistence evaluation. Nothing is fitted or scored.

## 5. Files
### Created
| Path | SHA-256 | Purpose |
|---|---|---|
| `offline_followup/step4_h12_dataset.py` | `1598cf62…ea97` | Step 4 QA, dry run and approval-gated builder (stdlib + numpy; no new dependency) |
| `offline_followup/tests/test_step4_h12_dataset.py` | `32f7f13a…f7fb` | 30 tests (synthetic fixture project) |
| `config/step4_h12_operator_decisions.json` | `465a5ceb…c2b5` | Versioned decision record, all PENDING |
| `docs/handoffs/AQUAVIZ_STEP4_OPERATOR_DECISION_REGISTER.md` | — | Operator decisions V3-D1…D8, S4-D1…D4 |
| `docs/handoffs/AQUAVIZ_STEP4_H12_FEASIBILITY_AND_CLASS_SUPPORT.md` | — | Attrition, class support, training/test feasibility |
| this file | — | Implementation handoff |
| `logs/step4/qa_run.log`, `checkpoints_before.json`, `checkpoints_after.json` | `d419b734…a0fd`, `fc33af37…71c7` (both) | Run log and checkpoint fingerprints |

**`data/audit/step4_h12_20261210/`.** Hashes are also in `provenance_manifest.json` (SHA-256 `ef66b00c…12e7`), which lists the 50 input hashes.

| File | SHA-256 | Rows |
|---|---|---:|
| `geographic_station_qa_manifest.csv` | `71b58525…6aa5` | 23,001 |
| `coordinate_correction_crosswalk_and_quarantine.csv` | `7f395b65…93a3` | 28 |
| `geographic_exclusion_manifest.csv` | `2ac9eb99…d4d9` | 440 |
| `gwl_quality_eligibility_manifest.csv.gz` | `5c064ddb…e171` | 53,191 |
| `gwl_conflict_flagged_exclusions.csv` | `88e4fdac…1561` | 627 |
| `rainfall_state_assignment_corrections.csv` | `64870ec5…fad4` | 15 |
| `rainfall_temporal_coverage_audit.csv` | `07a7f84d…26f9` | 48 |
| `h12_feature_dictionary.csv` | `7379426a…eeee` | 34 |
| `h12_candidate_abstention_manifest_DRY_RUN.csv` | `30281983…9f74` | 3,757 |
| `h12_block_attrition_by_state_year_DRY_RUN.csv` | `954554eb…a276` | 12 |
| `h12_class_distribution_by_state_year_DRY_RUN.csv` | `483c7e51…248b` | 72 |
| `step4_qa_summary.json` | `808a36d0…466d` | — |

The **final feature table was not created** (approvals missing).

### Modified
| Path | Change |
|---|---|
| `level2_rainfall/tests/test_rainfall_collector.py` (`843e5363…5b97`) | F4: the isolated CLI tests in §4.4 replace the v3 test, which resolved the live config. The approval-record test is unchanged. |

### Not modified
- v1, v2 and v3 code and outputs;
- the Step 2 releases;
- all other `config/*`, including the 2026-12-04 rainfall approval;
- `MILESTONES.md`, `config/project.json` and ADR-0017;
- raw data, all checkpoints and the WAL, and run 477.

No file was removed.

## 6. Commands executed
```text
python -B -m offline_followup.step4_h12_dataset qa --out <scratchpad>   -> exit 0 (development run, outside the repo)
python -B -m offline_followup.step4_h12_dataset qa                       -> exit 0; inputs_unchanged true (logs/step4/qa_run.log)
checkpoint fingerprints (v3.sqlite_file_set_digest, hash only) before/after -> identical:
  rainfall.sqlite fb1a41c8…4740 / -wal 959b59d4…6613 / groundwater.sqlite c78020b2…9b2e  (= v3 baseline)
python -B -m unittest discover -s offline_followup/tests -t .            -> Ran 133, OK (103 earlier + 30 Step 4)
python -B -m unittest discover -s level2_rainfall/tests -t .             -> Ran 27, OK (25 earlier + 2 new isolation tests)
python -B -m unittest discover -s level3_evapotranspiration/tests -t .   -> Ran 28, OK
python -B -m unittest discover -s tools/tests -t .                       -> Ran 119: 2 failures, 2 errors (see §7)
python -B tools/verify_m0.py                                             -> 18 PASS, 1 FAIL (historical "no collected data")
```
```text
python -B -m offline_followup.step4_h12_dataset build   -> exit 2 "REFUSED: the H12 feature build needs operator approvals"
                                                           (lists V3-D1, D3, D5, D6, D7, S4-D2, D3 as PENDING);
                                                           data/processed/h12/ was not created
```
The `build` command is therefore exercised on real data only as this refusal. It runs end-to-end only on the synthetic fixture.

## 7. Tests passed and failed
| Suite | Result | Notes |
|---|---|---|
| Step 4 (30) | PASS | Covers every Phase 9 test area. Mutation checks: removing the conflict filter fails 3 tests; allowing MS4 at row level fails 1. |
| `offline_followup` (133) | PASS | |
| `level2_rainfall` (27) | PASS | |
| `level3_evapotranspiration` (28) | PASS | |
| `tools/tests` (119) | **2 FAIL, 2 ERROR — not caused by Step 4** | (a) The 2 errors are `test_m1_audit` reading `E:\Aqua\data\raw\agriculture_historical\*.csv`; that legacy folder no longer exists, and it is read-only and outside this project. (b) The 2 M0 failures are the expected historical "no collected data" check. (c) `test_rainfall_and_et_run_concurrently_and_share_the_pacer` is timing-flaky: a 1 µs margin (0.04999899 vs 0.049999); 1 of 3 reruns passed. It is in `collection_parallel`, which Step 4 does not touch. |

## 8. Source preservation
- All inputs were re-hashed after the run and are unchanged. The checkpoint db and WAL are byte-identical before and after.
- Raw rainfall pages were read for 15 stations' metadata only. No SQLite file was opened.
- No collector, network call, OCR, package installation, commit or push.
- All outputs are new versioned files. `run_qa` refuses to overwrite a published release, which is tested.

## 9. Blockers
- The operator approvals in §2 block the feature table.
- Training is blocked until this report and the class-support report are independently verified and explicitly accepted.
- Class support itself is a scientific blocker for reliable four-class evaluation: Critical has 12 rows, all in Rajasthan, and the 2025 test has 2.

## 10. Independent verification required (fresh session)
1. Run `python -B -m unittest offline_followup.tests.test_step4_h12_dataset level2_rainfall.tests.test_rainfall_collector -v`. Review the F4 isolation design, including the audit hook and the patched loaders.
2. Rerun `qa` into a scratch `--out`. Confirm that every CSV and gz SHA-256 equals §5 (the writers are deterministic) and that `inputs_unchanged` is true.
3. Independently re-derive the geographic checks:
   - the 15 rainfall exclusions, against the raw-page fields;
   - the 292 / 11 / 1 GWL coordinate defects with windows;
   - point-in-polygon for a sample of stations with another library (e.g. shapely in `.venv_geo`);
   - the tehsil-homonym mechanism for the 6 relocations.
4. Independently recompute:
   - the 627 conflict exclusion;
   - the 53,191-window agreement with v3;
   - the 90% coverage table, filed and located;
   - BLOCK-year attrition and class counts for at least one state-year per state;
   - the 2025 fit/test populations (81 / 52).
5. Confirm `build` refuses on the live decision file, and that the checkpoint db and WAL hashes equal §6.
6. Do not trust these numbers without rerunning them. Step 5 (training) is **not** started and is not authorized by this report.
