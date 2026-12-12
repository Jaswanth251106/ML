# Handoff Report — ALL-INDIA Level 5: package, integrate, and test on the future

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
