# Handoff Report — ALL-INDIA Level 5: package, integrate, and test on the future

## 0e. 2026-12-12, operator request: folium map uses `tiles=None` on a white background (OpenStreetMap removed; this supersedes the tile choice in 0d). Notebook rerun. Tag `v3.0.4`.

## 0d. Colab map fix, 2026-12-12 (operator approved; same session as 0c)

No model or prediction change, no download. New `allindia_l5/export_outlines.py` (run with `.venv_geo`) writes `reports/aquaviz_state_outlines.geojson` (36 States/UTs, merged from district boundaries, because the named `state_boundaries` file holds 4 states only) and `reports/aquaviz_districts_tier_c.geojson` (606 districts, 4,176 of 4,194 Tier C units; 18 unplaced, listed in the file). Sources: the nationwide BM_DISTRICT_CURRENT folder plus the 4-state file. Districts are matched by LGD code, then by name, then by the crosswalk's published spellings, then by a hand-reviewed `ALIAS` table (display only; please review it). A district's colour is its Tier C units' most common last official category, tie to the more stressed.

The map cell uses OpenStreetMap tiles and adds the legend; the unused geopandas fallback was removed (folium, then static matplotlib). Bundle 2.7 MB. Notebook check passed, 23 L5 tests and `verify_m0` pass. The folium branch was run against a stand-in module only, not real folium or Colab. Tag `v3.0.3`.

## 0c. Level 6 v3 demo upgrade, 2026-12-12 (operator approved; same session as 0 and 0b)

No retraining, no model or prediction change, no network request from project code. `reports/prospective_2026/` is byte-identical to the freeze `e6d596e` (`git diff e6d596e -- reports/prospective_2026` is empty).

- `demo_bundle.zip` now also carries `reports/aquaviz_units_v3.geojson` and `reports/predictions_2026.csv` (a copy of the frozen file), each with its SHA-256 in the bundle manifest. The notebook checks the predictions hash against the frozen manifest before using the file.
- After section (d) the notebook adds:
  - (d.1) a matplotlib chart of Tier A SEALED 2025 macro-F1 and accuracy per method, with persistence highlighted;
  - (d.2) a map: folium, then geopandas, then a static matplotlib fallback. It is coloured by served category, and the top-20 change-risk units are outlined in red;
  - (d.3) a top-20 watch list with a note that the risk is uncalibrated.
  
  Each visual is followed by a "How to read this" cell.
- The BUNDLE_SOURCE comment explains that the Drive path varies. The pip cell prints the restart hint when it changed versions.
- Executed locally with nbconvert (`allindia_l5/demo.py check`):
  - 0 cell errors;
  - 14 metric rows, all equal to FINAL_MODEL_REPORT.md;
  - GOLDEN 40/40;
  - refusal shown, contract validated, chart and map shown;
  - watch list 20 rows.
- **Not tested:** the folium branch. folium is not installed in any local venv, so the executed copy shows the static matplotlib fallback. The interactive map runs only in Colab, and Colab itself is still untested.
- Tag `v3.0.2` is on this commit.

## 0b. Follow-up, 2026-12-12 20:20–20:40 IST (second set of operator decisions; same session as section 0)

- **Tags:**
  - `v3.0` is unchanged: annotated tag `7898afa` → `fb722ba`. The first session made it at 18:25:31 IST, before the
    persistence decision.
  - New annotated tag **`v3.0.1` → `45c7820`**, pushed, message "v3 corrected: persistence served in all tiers, Tier
    A change-risk score (post hoc after 2025 result)".
  - README and the v3 model card say: "Use v3.0.1; v3.0 (fb722ba) predates the persistence decision."
  - The tag points to `45c7820`, as the operator specified. The commit made after it adds this line and the
    Saline status below.
- **Network allowlist (operator-approved):** `level7b_more_data/imd_download.py` and
  `level7c_features/static_download.py` are added to `APPROVED_OTHER_SOURCE_CLIENTS`. A comment beside each cites
  its approval: IMD gridded rainfall (Level 7B); ESA WorldCover and WorldPop (Level 7C, as stated by the operator).
  `level1_groundwater` now: Ran 590, OK.
- **Saline prior:**
  - Still no prediction, but the API now returns status **`ABSTAIN_SALINE_PRIOR`**. The status is contract-valid,
    `confidence.basis` names Saline, and `warnings[0]` gives the year and the reason.
  - `ABSTAIN_NO_PUBLISHED_PRIOR` is now used only when nothing was published by C(T).
  - For T = 2026 this affects 48 Tier A units (Saline); another 10 have no prior.
  - Tests: `test_saline_prior_is_no_four_class_prior` (Tiers A and B, plus the no-prior case) and
    `test_api_returns_saline_status_not_an_empty_answer`. The golden test and the notebook check expect the right
    status.
- **Tests (20:23–20:38 IST):** 21 suites, **1,296 tests, 0 failures, 0 errors**.
  - allindia_l5 22, level1_groundwater 590, tools 142 (1 skipped).
  - The other counts are as in section 0.6, and gec_labels runs 0 tests.
  - `verify_m0`: **PASS**.
  - `demo check`: 0 cell errors, GOLDEN 40/40, contract validated.

## 0. Addendum, 2026-12-12 19:00–20:20 IST: operator decisions after the final audit

**Who:** the session that wrote `docs/milestone_reports/ALLINDIA_FINAL_AUDIT.md`. The operator gave it the
decisions below. Before writing, it checked that the first Level 5 session was idle: no Python process, and no
project file changed after 18:26. That session's files were then edited by this session alone. **This session is no
longer independent of Level 5.** A third session must verify. Sections 1–10 below are the first session's
original record. Where they disagree with this section, this section is current.

**1. Freeze: already done before the decisions arrived.**
- Commit `e6d596ed07e2102371d98ec1af740c9011d02c46`, 2026-12-12 **18:13:02 IST = 12:43:02 UTC**, pushed 18:13:05 IST.
- It contains only the three files.
- `predictions_2026.csv` SHA-256 `30539510…f3` equals its manifest.
- No later commit touches `reports/prospective_2026/`.

**2. v3 package decision (POST HOC, after the 2025 result).**
- `allindia_l5.package amend` recorded the decision in `metadata.json` (`decision`, `decision_history`,
  `tiers.*.statement`, `tiers.A.change_risk`, `rulings`) and regenerated `MODEL_CARD.md`.
- `TIER_A_model.joblib`, `units.csv` and `golden_requests.json` are byte-identical (SHA-256 checked before and after).
- `predict.ClassifierV3`:
  - Tiers A and B return the last published four-class category (`method` `persistence_plus_change_risk` /
    `persistence`).
  - Tier A adds `change_risk` = 1 − P(prior class) from rf|none, **raw**. Level 4 calibrated only inside CV, where
    calibration did not help (Brier 0.0546 → 0.0552), and the 2025 PR-AUC was measured on the raw score.
  - The model's class probabilities sit in `details.change_risk_model_probabilities`, never in
    `prediction.probabilities`.
  - Tier C returns official history, "no evaluated model".
  - Every response's `warnings[0]` states its tier's method in plain words. Tier A's warning carries 0.630 vs 0.798.
- Evidence, read from files: change PR-AUC 0.376 vs 0.071 in development (`reports/allindia_l4_metrics.csv`, fold
  mean) and 0.173 vs 0.080 on 2025 SEALED (`reports/allindia_l4_test_results.json`).
- The frozen 2026 file is unchanged. Its `predicted_category` stays rf|none's. The one-shot 2026 score reports it
  next to `baseline_persistence`, and records `v3_served_prediction`.

**3. Rulings.** They are recorded in ADR-0020 (note of 2026-12-12) and in `metadata.json` `rulings`.
- **2025 label:** "one-shot, not blind".
- **Kerala 2025:** SEEN_ONCE. The rf|none results can't be re-split; Kerala's own block shows rf|none 0.564 vs
  persistence 0.974.
- **Near-boundary:** 10 points, with 5 points as sensitivity. Both counts are in the report: A 2025 144 / 79.
- **Saline prior:** treated as MISSING in `prior_at`, so Tiers A/B abstain. The Level 2 release, the L4 results and
  the frozen file are not rebuilt.
- **`.venv_graphify`:** exempt in `tools/verify_m0.py` `SKIP_DIRS` and in the level1 source scan, like `.venv_ml`.
  `/.venv_graphify/` and `/graphify-out/` are git-ignored.
- **Level 1 open decisions:** conservative defaults kept.

**4. Level 5 finished.**
- `verify_m0` knows the v3 package:
  - its exact file list;
  - the Tier A joblib must equal `metadata`;
  - the only allowed copies are `data/processed/allindia/prospective_2026/TIER_A_model.joblib` and the demo copy,
    both byte-identical;
  - a new test, `test_v3_package_and_identical_copies_only`, covers it.
- **API tests:** `ApiTests` now requires 200 `OK` for Tier A and B units that have a prior and 200
  `OFFICIAL_HISTORY_ONLY` for Tier C, all contract-valid, and 422 for a refused input. New tests:
  - `test_tier_a_is_persistence_plus_change_risk`;
  - `test_every_tier_states_its_method`;
  - `test_saline_prior_is_no_four_class_prior`;
  - `test_geojson_map_matches_package`;
  - `test_score_saves_per_row_results`.
- **GeoJSON:**
  - `predicted_category_2026` is now the served category (persistence; none for Tier C or without a four-class
    prior). `frozen_rf_category_2026` keeps the frozen rf|none value.
  - Coordinates are snapped with `set_precision(1e-4)`. The committed export had **11 invalid (self-intersecting)
    geometries**; now there are 0. `make_valid` is kept as a fallback; repaired units are listed in the manifest
    (none were needed).
  - 2,560 features = Tier A 2,289 + B 271; 5.89 MB.
- FINAL_MODEL_REPORT, slide numbers, demo script, notebook and `demo_bundle.zip` were regenerated from files.
  `demo check`: 0 cell errors, GOLDEN 40/40 (persistence + change risk), contract validated. It now deletes its
  scratch `notebooks/aquaviz_demo/` itself.
- **Per-row predictions:** `prospective score` writes `score_2026_rows.csv` (truth + every scored column), with its
  SHA-256 in `score_2026.json`, and refuses if that file exists. It has not been run.

**5. Housekeeping.**
- Added `tests/__init__.py` to `gec_labels` and `level8b_tn_firkas`. `gec_labels/tests` holds no test file, so it
  runs 0 tests.
- `test_source_immutability` now accepts the post-L0 crosswalk only if it equals the Level 2 manifest pin. The note
  is in the test.
- The L2/L4 verification reports were already committed in `fb722ba`.
- `MILESTONES.md` has an ALL-INDIA L0–L5 paragraph. The M-statuses are unchanged.
- README v3 text is updated, and every relative link resolves.
- Reverted the unclaimed one-newline change to `level8a_kerala_review/tests/__init__.py`.

**6. Tests (2026-12-12 19:49–20:13 IST, each suite with its own venv).** 21 suites, **1,295 tests: 1 failure**, 0
errors. `verify_m0`: **PASS**.

| Suite | Result |
|---|---|
| allindia_l2 / l3 / l4 / l5 | 8 / 6 / 6 / 21 OK |
| model3_classification | 65 OK (7 skipped: v1-era bundle/notebook tests) |
| level7d_model / level7b / level7c | 12 / 13 / 19 OK |
| level2_rainfall / level3_ET / level4_features / level4_geography / level4_labels | 27 / 28 / 33 (22 skipped) / 35 / 63 OK |
| level8a / level8b / level_nwdp_bulk / offline_followup / offline_preparation | 5 / 4 / 34 / 162 / 22 OK |
| tools | 142 OK (1 skipped) |
| gec_labels | 0 tests |
| **level1_groundwater** | 590, **1 failure**: `test_j_only_the_transport_module_imports_a_network_library` |

The remaining failure predates Level 5. `level7b_more_data/imd_download.py` and
`level7c_features/static_download.py` import `urllib.request` but are not in `APPROVED_OTHER_SOURCE_CLIENTS`. The
`.venv_graphify` mismatch used to hide this. Both handoffs (LEVEL7B, LEVEL7C) describe them as authorized
downloaders. Adding them to this security allowlist is an operator/reviewer decision, so it was **not** done.

**7. Still open.**
- The allowlist decision above.
- The off-disk robocopy backup (not run).
- Independent verification of L0, L1, L3 and L5.
- The first Level 5 session also wrote the L2 and L4 verification reports (section 2 below), so those verifications
  are not independent of the Level 5 implementation.
- Docker is not built (not installed).
- The Colab run is not tested in Colab.
- The 2026 score waits for the official release.

## 1. Summary
- **Milestone ID:** ALL-INDIA Level 5 (work recorded under M11 and M12 in `MILESTONES.md`)
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date and time:** 2026-12-12, 17:00–18:30 IST (UTC+05:30)
- **Resulting milestone status:** REVIEW PENDING (M9–M12 statuses unchanged). Independent verification and operator
  authorization are still needed.
- **Model choice unchanged** (operator brief): Tier A `rf|none`; Tier B persistence ("persistence; no gridded model
  beat it", operator-approved 2026-12-12); Tier C has no model and returns official history only.
- **Headline, from files:** on the one-shot 2025 test (Tier A, SEALED, 1,694 rows), persistence beat the model:
  macro-F1 0.798 vs 0.630, Critical recall 0.590 vs 0.164. No nationwide accuracy claim is made.

### Prospective 2026 test (done first)
- **2026 publication status at the freeze:** not published. The operator confirmed this on 2026-12-12, and my
  searches found no PIB or CGWB release. Evidence and the NOT PROSPECTIVE rule are in
  `reports/prospective_2026/release_status.md`.
- **Freeze:** `reports/prospective_2026/predictions_2026.csv` (6,754 units, SHA-256 `30539510867b918de0bb050a989a32264e243b930e291f19372c03bc90f8edf3`)
  and `manifest.json` were generated 2026-12-12T12:42:46Z. They were committed alone with `release_status.md` in
  **`e6d596e`** and pushed to origin before any other Level 5 work was committed.
- **Units by tier and method:** A `rf|none` 2,289; B persistence 271; C `NONE_TIER_C` 4,194.
- **Fit rows:** the Tier A refit used only development rows whose labels were published by C(2026) = 2025-03-31,
  which are all 2022–2024 rows. The 2026 prior is the 2024 label. The 2026 GWL/IMD feature window is
  2024-04-01..2025-03-31.
- **Feature self-check:** before building 2026, the run rebuilds T=2025 with the same code and compares it with the
  Level 2 release. Result: 6,754 rows, 236,390 cells compared, **0 differ**. Log: `data/audit/allindia_l5/features_log.txt`.
- **Scoring:** `python -m allindia_l5.prospective score --labels <official 2026 labels> --published <date>` runs once
  only. It refuses if the predictions' hash changed. It also refuses if their first commit is not earlier than the
  official publication date it is given.

## 2. Files created
| Path | Purpose |
|---|---|
| `allindia_l5/prospective.py` | 2026 features (two passes plus the T=2025 self-check), frozen predict, one-shot score |
| `allindia_l5/package.py` | builds `models/model3_allindia_v3/` and `MODEL_CARD.md`; marks v2 SUPERSEDED |
| `allindia_l5/export_geojson.py` | `reports/aquaviz_units_v3.geojson` (runs in `.venv_geo`) |
| `allindia_l5/report.py` | `FINAL_MODEL_REPORT.md`, `sih_slide_numbers.md`, `sih_demo_script.md`, `final_model_metrics_v3.csv`, all from result files |
| `allindia_l5/demo.py` | `demo_bundle/` and `demo_bundle.zip`, the notebook, and the notebook check |
| `allindia_l5/tests/` | contract, v3 classifier, API, golden and guard tests |
| `reports/prospective_2026/{predictions_2026.csv, manifest.json, release_status.md}` | the freeze (commit `e6d596e`) |
| `models/model3_allindia_v3/` | `TIER_A_model.joblib` (1.8 MB), `metadata.json`, `MODEL_CARD.md`, `units.csv`, `golden_requests.json` |
| `docs/contracts/aquaviz_model_response_v1.json` | shared response JSON Schema (classification, forecasting, recharge) |
| `Dockerfile`, `.dockerignore`, `requirements-api.txt` | container for the API, pinned to `metadata.json` versions |
| `reports/aquaviz_units_v3.geojson` (5.75 MB) and its manifest | 2,560 unit polygons, simplified at 0.002° |
| `reports/final_model_metrics_v3.csv`, `reports/sih_demo_script.md` | report outputs |
| `docs/milestone_reports/ALLINDIA_L2_VERIFICATION.md`, `ALLINDIA_L4_VERIFICATION.md` | written earlier by this session in its verification role |

## 3. Files modified
| Path | Change |
|---|---|
| `model3_classification/src/predict.py` | `ClassifierV3` (default), `to_response`/`respond` map every model into the contract, `FORBIDDEN_INPUT` refusal |
| `model3_classification/api/app.py` | `/classify` returns the contract; `/health` names the contract |
| `model3_classification/tests/test_h12_level5.py`, `test_h12_level7e.py` | compare against `to_response`; v2 still loads explicitly |
| `model3_classification/tests/test_h12_level6.py` | v1 bundle and notebook tests skip once Level 5 replaced them with v3 (now covered by `allindia_l5.demo check`) |
| `models/model3_h12_v2/MODEL_CARD.md` | SUPERSEDED banner only; the model and metadata are unchanged |
| `notebooks/aquaviz_model3_demo.ipynb`, `.executed.ipynb`, `demo_bundle.zip` | v3 demo (no raw data) |
| `reports/FINAL_MODEL_REPORT.md`, `reports/sih_slide_numbers.md` | regenerated for v3 |
| `README.md`, `MILESTONES.md`, `.gitignore` | v3 docs, container notes (Render / HF Spaces), ALL-INDIA work-done lines, v3 file allowlist |

## 4. Files removed
| Path | Reason |
|---|---|
| `notebooks/aquaviz_demo/` | scratch folder the notebook created when `demo check` executed it locally; now git-ignored |

## 5. Commands executed
```text
.venv_ml python -m allindia_l5.prospective features   -> exit 0; T=2025 check cells_differ 0; 6,754 rows
.venv_ml python -m allindia_l5.prospective predict    -> exit 0; A 2,289 / B 271 / C 4,194
git commit (3 freeze files) ; git push                -> e6d596e on origin/main
.venv_ml python -m allindia_l5.package build ; card   -> model_sha256 5c6d5fb72352...
.venv_geo python -m allindia_l5.export_geojson        -> 5,753,091 bytes, 2,560 features
.venv_ml python -m allindia_l5.report                 -> 4 files, 14 metric rows
.venv_ml python -m allindia_l5.demo bundle|notebook|check -> zip 610,836 bytes; 0 cell errors; GOLDEN 40/40; contract validated
```

## 6. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| Level 5 tests | `.venv_ml … -m unittest allindia_l5.tests.test_level5` | PASS (17) | golden tolerance set to 1e-4 because the frozen file stores 4 decimals |
| Model 3 tests | `.venv_ml … -m unittest discover -s model3_classification/tests -t .` | PASS (65, 7 skipped) | skips = v1 demo bundle/notebook tests |
| Notebook check | `allindia_l5.demo check` | PASS | every METRIC row appears in `FINAL_MODEL_REPORT.md` |
| Foundation tests | `.venv … -m unittest discover -s tools/tests -t .` | FAIL (2) | both are the known `.venv_graphify` files in the tree (not Level 5) |
| `verify_m0` | `.venv\Scripts\python.exe tools\verify_m0.py` | FAIL | same `.venv_graphify` cause only |
| Docker build | — | NOT RUN | Docker is not installed. **Not deployed** (operator brief) |

## 7. Blockers
- None for this delivery. The prospective score must wait for the official 2026 assessment.

## 8. Pending tasks and known problems
- **Open fixes from my verification reports:**
  - **L2 V11 (FAIL):** the sealed 2025 summaries in the L2 manifest and `reports/allindia_l2_eda.md` are not fixed.
    For that reason every v3 report calls the 2025 test "one-shot, not blind".
  - **V12:** near-boundary uses 10 points vs ADR-0020's 5.
  - **V13:** "Saline" prior level.
  - **L4 T10:** per-row 2025 test predictions are not saved.
- **NWDP partition span (found here):** station QA depends on which NWDP partitions and target windows are read.
  Level 2 read partitions through T-1. Reading 2025 for T=2025 changed 344 cells. The 2026 build therefore follows
  the same T-1 rule (partitions through 2025, targets 2022–2026), and the T=2025 pass reproduces Level 2 exactly.
- **Not checked:** Colab may ship a different Python or scikit-learn version than the pins (Python 3.13, sklearn
  1.10.0). A mismatch can stop the joblib file from loading. The notebook installs the pins, and I did not run it
  in Colab.
- **Tier C:** 4,194 units have no certified polygon. They are absent from the GeoJSON and get official history only.
- **Independence:** the same session family trained, tested and packaged this work, so M11's independence criterion
  is not met.
- **`docs/milestone_reports/ALLINDIA_FINAL_AUDIT.md`** (`fb95a1c`) was written by another session at about
  17:19 IST, before this delivery existed. Its Level 5 "missing" findings refer to that earlier state.
- **Off-disk backup:** still not done (audit check 3).

## 9. Next recommended action
- A separate verification session reviews this delivery.
- When CGWB/PIB publishes the 2026 assessment, run `prospective score` once and apply the `release_status.md` rule.

## 10. Changes requiring independent review
- The freeze: compare the hashes in `e6d596e` with the manifest; confirm the commit time precedes any 2026 release;
  confirm the feature window ≤ 2025-03-31.
- `predict.py` refusal regex and Tier B/C responses against the contract.
- The model card and reports numbers against `reports/allindia_l4_*.json`.
