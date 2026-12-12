# Final Audit — ALL-INDIA Levels 0–5 (AquaViz Model 3)

- **Session:** independent final-audit Claude Code session (ADR-0013). I built none of this work. I worked
  read-only. The only file I wrote in the repository is this report. Scratch scripts are in this session's temp folder.
- **Date:** 2026-12-12, audit started 17:19 IST (11:49 UTC). Repository state audited: `main` = `origin/main` =
  `2f1515d` (2026-12-12T16:20:57+05:30) plus the uncommitted working tree.
- **Network:** `git fetch` only. One local uvicorn server on 127.0.0.1 (stopped afterwards). No install, no download.
- **Not run, on purpose:** any `allindia_l4.run` command, any `allindia_l5.prospective` command, any model fit,
  `docker build` (Docker is not installed).

## Verdict: NOT READY

ALL-INDIA Levels 0–4 hold up under recomputation. Raw-file hashes, the Level 2 table hashes and counts, the leakage
screen, the district-grouped folds, every development metric and every 2025 baseline score reproduce exactly. But
**Level 5 does not exist yet as a deliverable.** There is no prospective 2026 freeze, no v3 package, no GeoJSON, no
v3 report, slide numbers, notebook or demo bundle, and no `v3.0` tag. The API starts but answers 503 to every request,
because `models/model3_allindia_v3/` is missing. During this audit a **Level 5 implementation session was still
writing**: `allindia_l5/prospective.py` was saved at 17:17:49 IST, two `.venv_ml` Python processes started at
17:17:50, and `README.md` changed at 17:19:59. So this verdict describes a project in the middle of Level 5, not a
finished one. Also: the working tree is not clean, there is no off-disk backup, `MILESTONES.md` has no ALL-INDIA entry,
the Level 2 verification is a FAIL, and the 2025 test was not blind (sealed label counts were published in Level 2).
The headline science is clear and honest: **persistence beats the selected Tier A model on the 2025 test (macro-F1
0.798 vs 0.630).** Nothing here may be presented at SIH as a model that beats the last published category.

## Checks 1–35

| # | Check | Result | Command / method | Evidence |
|---|---|---|---|---|
| 1 | Clean tree; local main = origin/main | **FAIL** | `git fetch`; `git status --short`; `git log -1` on both | Both at `2f1515df47bf…` (16:20:57 IST). Tree not clean: 6 modified (`README.md`, `model3_classification/api/app.py`, `src/predict.py`, 2 model3 tests, `level8a_kerala_review/tests/__init__.py`) and 8 untracked paths (`allindia_l5/`, `Dockerfile`, `.dockerignore`, `requirements-api.txt`, `docs/contracts/`, both ALL-INDIA verification reports, `graphify-out/`) |
| 2 | Tag `v3.0` local and on origin | **FAIL** | `git tag -l`; `git ls-remote origin 'refs/tags/*'` | No tags at all, locally or on origin |
| 3 | Off-disk backup MATCH | **FAIL** | `ls logs/level7a/robocopy_raw.log logs/allindia_l1/`; `find logs -iname '*robocopy*'` | Neither log exists. ALLINDIA_L1 §2.1: "NOT YET RUN" (no external drive attached). Only the on-disk `data_backup/20261212T121824+0530/` checkpoint copy exists, on the same physical disk |
| 4 | No raw/checkpoint/large data in Git | **PASS** | `git ls-files \| grep ^data/`; size scan of tracked files | Under `data/` only `.gitkeep`, 4 README stubs and `m1_deliverables.schema.json`. No tracked file > 5 MB. `.gitignore` covers `/data/**`, `/models/**`, `/logs/**`, `/data_backup/`. Largest tracked binaries: `demo_bundle.zip` 343 kB, three `model.joblib` |
| 5 | L0 handoff exists; coverage table matches disk | **PASS (spot check)** | Read `ALLINDIA_L0_DATA.md`; counted raw files | Handoff exists (36-row table, tiers A 25 / B 2 / C 9). On disk: 116 BharatMaps files + 1 AP NWDP CSV written 12 Dec, as in §3 (116 + 2 requests). Tier assignment and certified-polygon counts are carried into the L2 registry, which the L2 verification re-hashed (1,024 inputs). Not re-derived cell by cell: the groundwater/rainfall row counts per state need the 25-min streaming build, which I did not run while another session was using RAM (~710 MiB free) |
| 6 | SHA-256 for every new raw file; 10 re-hash | **PASS** | scratch `b6.py` (seed 20261212) | 117 L0-era raw files, 0 without a `sha256` in their `.meta.json`. 10/10 sampled files re-hash to the recorded value (e.g. `BM_BLOCK_2017/Maharashtra/features_0002912_0002936.json` `22105912a819…`) |
| 7 | No India-WRIS request in Level 0 | **PASS** | scratch `b7.py` over the read-only checkpoint copies in `data_backup/20261212T121824+0530/` (taken 12:18 IST, after L0 ended 12:10) | The only WRIS requests dated 12 Dec are the ET-remaining run: 11 Dec 21:41 → 12 Dec 06:23 IST, `QUEUE_FINISHED`, which ended before L0's `plan.json` (10:31 IST). No WRIS groundwater or rainfall request on 12 Dec. `config/option2_cgwb_gap_queue_deferred.json` records 0 sent |
| 8 | ADR-0020 APPROVED with approval recorded | **PASS (with note)** | Read ADR-0020 line 3 | "APPROVED 2026-12-12 by the operator (ALL-INDIA Level 2 brief …)". The brief itself is not on disk, so the approval rests on that quotation. §8 "Open points for the operator (before approval)" still reads as open text |
| 9 | Availability config covers every state-year used; every date sourced | **PASS (with note)** | scratch `d.py` | `allindia.state_year` covers all 36 states × 2017–2025. All 36 tier state-years for 2022–2025 have an entry. 0 dated entries without evidence. 2017 is UNKNOWN for all 36 (never used as a prior). Block status is still `IMPLEMENTED_PENDING_OPERATOR_DECISIONS` |
| 10 | Two-stage fallback fix has a passing regression test | **PASS** | `.venv_ml … -m unittest level7d_model.tests.test_model_v2 -k stage2_alone` | `test_no_prior_in_fit_rows_uses_stage2_alone` (`level7d_model/tests/test_model_v2.py:76`): Ran 1, OK. Full `level7d_model` suite: Ran 12, OK |
| 11 | Tier/TRANSITIONS SHA-256 = manifest | **PASS** | scratch `d.py` | All 6 release files and `unit_registry.csv` match `manifest.json`: TIER_A `06aa94e275ae`, TIER_B `e18aefd20261`, TIER_C `3d410c5c28e1`, TRANSITIONS `e0df239839be`, station_qa `1289a452451d`, dictionary `03ec4bcaf98e`, registry `8502e6c7fdc6` |
| 12 | Row/class/change/near-boundary counts = handoff | **PASS (one definition deviation)** | scratch `d.py` | Rows A 9,098 (2,279/2,277/2,253/2,289), B 830, C 17,203. Classes A: Safe 6,465, Semi-Critical 1,138, Critical 287, OE 1,015, Saline 193; B: 827 Safe + 3 Semi-Critical; C: 12,171/1,907/577/2,202, Saline 346. Change A: 2023 189/1,744, 2024 104/2,094, 2025 147/2,077 (= manifest). Near-boundary 144 (A 2025) and 1 (C 2025) at 10 points, as reported. At the ADR-0020 §7 limit of 5 points it is **79** and 1 (L2 verification V12) |
| 13 | Leakage, forbidden names, unit/state, unit/polygon | **PASS** | scratch `d.py` (`assert_no_leakage` per row, own pattern screen) | `assert_no_leakage` on 27,131 rows with prior-availability and WorldCover dates against C(T): 0 failures; `prediction_cutoff` = 31 Mar T-1 on every row; 0 rows with A* ≥ T. Own screen (`official`, `extraction`, `resource`, `recharge`, `future`, `stage`, `categor`, `label`, `soe`, `draft`, `target`, `availability`): only the allowlisted priors and `state_categorical` match. 0 duplicate (state, T, poly_key) or (T, unit_key) in A/B. No non-empty unit_key in two states (the only "shared" key is the empty key of Tier C rows without an identity). GWL station dates are not in the tables, so their check relies on the build log (L2 V10c) |
| 14 | 2025 rows outside MP/OD/RJ are SEALED | **PASS** | scratch `d.py` | 5,826 SEALED (A 1,740, B 271, C 3,815); 0 non-MP/OD/RJ 2025 rows not SEALED; MP/OD/RJ = SEEN_ONCE (A 549, C 379). Kerala is SEALED (operator ruling still open) |
| 15 | Selection rule committed before tuning | **PASS** | `git log --format='%H %cI'`; `git reflog origin/main`; log mtimes | `91ccbd855600…` committed 15:26:37 IST, pushed 15:26:46; first CV output `TIER_A/baselines.json` 15:26:48. Rule file unchanged since (`git log --follow`: one commit) |
| 16 | No district in train and test of any fold | **PASS** | scratch `e.py`, from the saved OOF fold ids | Tier A 6,665 OOF rows, Tier B 559; all 6 candidates share the same fold ids; 0 shared districts in each of the 5 outer folds, both tiers. Only 2022–2024 rows in OOF |
| 17 | Development metrics recomputed from OOF | **PASS** | scratch `e.py` (sklearn, classes present in the truth) | Every candidate and baseline macro-F1 equals `allindia_l4_selection.json` (max diff 1.1e-16); every change PR-AUC equals the file. Tier A rf\|none 0.7128 ± 0.047, accuracy 0.872; persistence 0.6845, accuracy 0.853 |
| 18 | 2025 scored once; recompute vs four baselines | **PARTIAL** | marker + results file; scratch `e18.py` | One marker `logs/allindia_l4/test_started.json` (10:49:02 UTC) and one results file; `cmd_test` refuses if either exists. All four baselines recomputed from the tables (no model fitted, `test` not called) equal the file for SEALED A (1,694), seen-once A (546) and SEALED B (271). My own majority and persistence equal the project's on every row; SoE-trend = persistence on all 2,240 + 271 rows. **The selected rf\|none per-row 2025 predictions were never saved**, so its 0.630 cannot be recomputed (L4 verification T10). The 2025 test was **not blind** (L2 V11 / L4 T8) |
| 19 | Did the selected model beat persistence? | **Stated** | from items 17–18 | **Tier A:** in development yes, by +0.028 macro-F1 (0.713 vs 0.685), less than one fold SD (0.047), and the gain comes from 2022 rows that have no prior. On the 2025 SEALED test **no**: persistence wins by 0.168 macro-F1 (0.798 vs 0.630), 0.074 accuracy (0.919 vs 0.845) and Critical recall (0.590 vs 0.164). **Tier B:** no model was selected; every method ties persistence (0.899 dev, 1.000 on 2025 with 270 Safe + 1 Semi-Critical). **Tier C:** no model and no baseline was ever fitted or reported |
| 20 | M11 report exists, other session, no FAIL | **FAIL** | read `docs/milestone_reports/ALLINDIA_L4_VERIFICATION.md`, `ALLINDIA_L2_VERIFICATION.md` | The L4 report exists and states it is a separate session, but it is **uncommitted** (so authorship has no git record) and reports T8 "FAIL in blindness", verdict CONDITIONAL PASS. The L2 report's verdict is **FAIL** (V11), plus V12/V13. No verification report exists for L0, L1 or L3 |
| 21 | `predictions_2026.csv`, manifest, `release_status.md`; CSV hash = manifest | **FAIL** | `ls reports/prospective_2026` | Directory does not exist. `allindia_l5/prospective.py` (uncommitted, saved 17:17:49 IST) has the `predict` command that would write them |
| 22 | Freeze commit hash, time, only 3 files | **FAIL** | `git log` | No freeze commit exists |
| 23 | No later commit modified the predictions | **FAIL** | — | Nothing to follow: the file is not in Git |
| 24 | `release_status.md` records (a)–(d), PRID 2206073 and 2220203, NOT PROSPECTIVE rule | **FAIL** | — | File does not exist. `config/label_availability_approved.json` already cites PRID 2206073 (18 Dec 2025); PRID 2220203 appears nowhere I checked |
| 25 | Scoring script exists, refuses twice, not run | **PARTIAL** | read `allindia_l5/prospective.py` | `cmd_score` exists (line 378) and refuses if `score_2026.json` or `score_started.json` exists (line 382); no score file exists. But the script is uncommitted and has no frozen file to score |
| 26 | v3 package, hashes; v1/v2 unchanged; v2 SUPERSEDED | **FAIL** | `ls models/`; `git diff --stat HEAD -- models/`; grep cards | `models/model3_allindia_v3/` does not exist. v1 and v2 are unchanged against HEAD. v1 card has a SUPERSEDED banner; **v2 is not marked SUPERSEDED** in its card or metadata |
| 27 | Model card content | **FAIL** | — | No v3 model card |
| 28 | All test suites and `verify_m0` | **FAIL** | scratch `tests.sh` (each suite with its handoff's venv) | 19 suites run: 1,286 tests, 4 failures, 2 errors; `verify_m0` FAIL; 2 suites not discoverable. Table below |
| 29 | API: /health, 3 tiers, bad request, contract | **FAIL** | `uvicorn model3_classification.api.app:app --port 8765` (`.venv_ml`), curl | Server starts. `GET /health` → **503** `FileNotFoundError … models\model3_allindia_v3\metadata.json`. `POST /classify` for Bihar (A), Sikkim (B), Gujarat (C) → 503; bad JSON → 503, not 422. No response could be validated against `docs/contracts/aquaviz_model_response_v1.json` (the contract file exists; `jsonschema` and the Starlette test client are not installed) |
| 30 | Docker files; pins = metadata | **PARTIAL** | read files; `which docker` | `Dockerfile`, `.dockerignore`, `requirements-api.txt` exist (uncommitted). Pins (sklearn 1.10.0, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1, joblib 1.6.0, threadpoolctl 3.8.0, fastapi 0.165.0, uvicorn 0.55.0, Python 3.13) equal `.venv_ml`. They cannot be compared with the v3 `metadata.json`, which does not exist. The Dockerfile copies `models/model3_allindia_v3/`, so a build would fail now. Docker is not installed: not built |
| 31 | `aquaviz_units_v3.geojson` valid, < 25 MB, count = certified units | **FAIL** | `ls reports/` | File does not exist |
| 32 | Colab notebook and demo bundle are v3, no raw data, metrics = final report | **FAIL** | grep notebook; `unzip -l demo_bundle.zip` | Both are the 11 Dec v2 versions (`demo_bundle.zip` committed in `30ff016`; notebook has no ALL-INDIA/v3 text). The bundle holds no raw data (24 files: code, reports, `sample_rows.csv`) |
| 33 | Every slide number traces to a result file | **FAIL** | read `reports/sih_slide_numbers.md` | It is the 11 Dec Level 7E file. Every number is a v2/Level 7D figure with a source (`logs/level7d/…`, `reports/level4_test2025.json`, v2 metadata). **None of the ALL-INDIA results is on it.** Same for `reports/FINAL_MODEL_REPORT.md` (generated 2026-12-11T20:21) |
| 34 | MILESTONES.md and README.md describe the real state | **FAIL** | grep; mtimes | `MILESTONES.md` (last changed 11 Dec 20:36) has **no ALL-INDIA entry at all**; M9–M12 still describe the MP/OD/RJ pilot. `README.md` (uncommitted, changed 17:19:59 during this audit) describes v3 as "Active Default", with `units.csv`, a v3 model card and `reports/prospective_2026/`, none of which exists |
| 35 | Open items | listed | all handoffs and verification reports | see "Open items" below |

### Item 28 — tests

Run 17:24–17:42 IST; failing suites re-run 17:43–18:00 to get the names.

| Suite (venv) | Result |
|---|---|
| allindia_l2 (ml) | Ran 8, OK |
| allindia_l3 (ml) | Ran 6, OK |
| allindia_l4 (ml) | Ran 6, OK |
| allindia_l5 (ml) | Ran 17, OK, **skipped 13** (no v3 package, no frozen predictions) |
| model3_classification (ml) | Ran 65, OK (run against the uncommitted, in-progress `predict.py` / `app.py`) |
| level7d_model (ml) | Ran 12, OK |
| level7b_more_data (geo) | Ran 13, OK |
| level7c_features (geo) | Ran 19, OK |
| level2_rainfall | Ran 27, OK |
| level3_evapotranspiration | Ran 28, OK |
| level4_features | Ran 33, OK (skipped 22) |
| level4_geography | Ran 35, OK |
| level4_labels | Ran 63, OK |
| level8a_kerala_review | Ran 5, OK |
| level_nwdp_bulk | Ran 34, OK |
| offline_preparation | Ran 22, OK |
| **level1_groundwater** | Ran 590, **FAILED (failures=1, errors=2)**. Errors: `tearDownModule` of `test_q_m3_planning` and `test_y_transmission_boundary`, "real data/ tree modified during M3 tests: `audit/allindia_l5/features_log.txt`". That file was written by the concurrent Level 5 session, so this is a concurrency effect. Failure: `test_j_only_the_transport_module_imports_a_network_library`, which flags network imports inside `.venv_graphify/` |
| **offline_followup** | Ran 162, **FAILED (failures=1)**: `test_source_immutability`. `data/processed/geography/nationwide/label_geography_crosswalk.csv` is `65326e21…`, but the Step 2 v2 summary pins `f35323f2…`. The crosswalk was rebuilt in ALL-INDIA L0 (43,407 rows). The L2 manifest pins the current file, so this is a stale pin and not tampering. But no handoff reports that this test now fails |
| **tools** | Ran 141, **FAILED (failures=2, skipped=1)**: `test_no_collected_data_in_project`, `test_verify_m0_reports_pass` (both `.venv_graphify`) |
| gec_labels, level8b_tn_firkas | **Not run**: "Start directory is not importable" (no `tests/__init__.py`) |
| `tools\verify_m0.py` | **RESULT: FAIL**: 106 unexpected files under `.venv_graphify/` |

## Headline results per tier

Four-class rows only. Development = district-grouped 5-fold CV on 2022–2024, mean over folds (recomputed here).
2025 = the one-shot Level 4 test. **Not blind:** sealed class counts were published in Level 2. Change PR-AUC for
persistence and the SoE-trend rule is only the change rate, because they never predict a change.

| Tier | Split | Rows | Method | Accuracy | Macro-F1 | Change PR-AUC |
|---|---|---:|---|---:|---:|---:|
| A | Development | 6,665 | **rf\|none (selected)** | 0.872 | 0.713 ± 0.047 | 0.376 |
| A | Development | 6,665 | persistence | 0.853 | 0.685 | 0.071 |
| A | Development | 6,665 | SoE-trend rule | 0.853 | 0.685 | 0.071 |
| A | 2025 SEALED | 1,694 | rf\|none (reported only, not recomputable) | 0.845 | **0.630** | 0.173 |
| A | 2025 SEALED | 1,694 | **persistence** | **0.919** | **0.798** | 0.080 |
| A | 2025 SEALED | 1,694 | SoE-trend rule | 0.919 | 0.798 | 0.080 |
| A | 2025 seen once (MP/OD/RJ) | 546 | rf\|none (reported only) | 0.962 | 0.845 | 0.198 |
| A | 2025 seen once (MP/OD/RJ) | 546 | persistence = SoE-trend rule | 0.974 | 0.904 | 0.024 |
| B | Development | 559 | persistence (selected; all methods tie) = SoE-trend rule | 0.996 | 0.899 | n/a (0 changes) |
| B | 2025 SEALED | 271 | persistence = SoE-trend rule | 1.000 | 1.000 | n/a (0 changes) |
| C | Development | 12,741 | none reported. Audit-only persistence (Saline/missing prior → Safe; only 2,778 rows have a prior) | 0.743 | 0.371 | — |
| C | 2025 | 3,815 SEALED + 379 seen once | not scored; the sealed Tier C rows were not read by this audit | — | — | — |

**Freeze commit:** none. No prospective 2026 predictions have been frozen or committed.

## Fixes needed (most important first)

1. **Freeze the prospective 2026 predictions now, in a commit holding only the three files, and push it.** It is the
   only clean test left (the 2025 test is spent and was not blind). The freeze proves itself only by a commit
   timestamp before the 2026 assessment is published. The 2025 assessment came out on 18 Dec 2025 (PIB PRID 2206073),
   and today is 12 Dec 2026, so the 2026 release could be days away. Record (a)–(d), both 2025 release dates and the
   NOT PROSPECTIVE rule in `release_status.md`. If the 2026 labels appear before the freeze commit, the result must
   be labelled NOT PROSPECTIVE.
2. **Let the active Level 5 session finish, then audit again.** Do not take over its files (single-writer rule). It
   still has to build `models/model3_allindia_v3/` (models, `metadata.json`, `MODEL_CARD.md` with per-tier results vs
   persistence, "Tier B is persistence; no gridded model beat it", limits, not-official disclaimer), the GeoJSON, the
   v3 report, slide numbers, notebook and demo bundle, and its handoff `docs/handoffs/ALLINDIA_L5_*.md`.
3. **Get the API healthy on v3** and show 200 responses for one Tier A, B and C unit that validate against
   `docs/contracts/aquaviz_model_response_v1.json`, plus a 422 for a bad request. Today every call is 503, and a bad
   request also returns 503.
4. **Present persistence honestly.** On 2025 the selected Tier A model loses to persistence (0.630 vs 0.798
   macro-F1; Critical recall 0.164 vs 0.590). The SIH slides and model card must lead with that, as v2's did, and
   call the 2025 result "one-shot, not blind".
5. **Operator rulings, recorded in writing:** L2 V11 / L4 T8 (how the 2025 result is labelled), Kerala 2025 (SEALED
   or SEEN_ONCE), V12 (near-boundary 5 or 10 points), V13 (Saline as a prior level), the open L1 decisions (2017
   date, 2023 national release, Kerala/Sikkim 2023, Level 8A), and `.venv_graphify`.
6. **Off-disk backup:** run the ALLINDIA_L1 §2.1 robocopy to an external NTFS/exFAT drive and record the MATCH line.
   No copy of the ~53 GiB `data/raw` exists off this disk.
7. **Commit the two verification reports** (`ALLINDIA_L2_VERIFICATION.md`, `ALLINDIA_L4_VERIFICATION.md`). They are
   only in the working tree, so their authorship and timing have no git record.
8. **Clean the tree, then tag:** commit or gitignore `graphify-out/`; settle the `level8a_kerala_review/tests/__init__.py`
   change that no handoff claims; then create and push `v3.0` on the final commit.
9. **Mark v2 SUPERSEDED** in its card (and metadata, if the v1 precedent is followed) once v3 exists.
10. **Update `MILESTONES.md`** with ALL-INDIA L0–L5 entries and their real statuses (all REVIEW PENDING; L2
    verification FAIL). Make the README describe only files that exist.
11. **Tier C:** say plainly in the card and slides that no model or baseline was evaluated for Tier C. The API
    returns official history only.
12. **Save per-row predictions in every one-shot test** (L4 T10), with their SHA-256 in the results file. The 2026
    scorer should do this.
13. Fix `verify_m0`, `tools/tests` and the level1 network-import test (`.venv_graphify`) so the foundation check
    can pass. Re-pin or document the `offline_followup` crosswalk-immutability test after the L0 rebuild. Add
    `tests/__init__.py` to `gec_labels` and `level8b_tn_firkas` so their suites run. Then commission the missing
    independent verification reports for L0, L1 and L3.

## Open items from handoffs and verification reports

- **L0:** India-WRIS Option 1 / Option 2 gap queue deferred (15,672 windows); no GW in Sikkim/Lakshadweep; only
  telemetry GW in Manipur/Mizoram; no sub-district/firka polygons for 9 Tier C states; Ladakh blocks in
  GEOMETRY_REVIEW; pre-2023 SoE missing; `verify_m0` and `tools/tests` FAIL (`.venv_graphify`).
- **L1:** external robocopy not run; ADR-0020 approval only via the brief; 2017 date UNKNOWN; 2023 national release
  date not applied; Kerala/Sikkim 2023; Level 8A approve/reject; 7D guard now refuses reruns (intended).
- **L2:** V11 sealed summaries published (FAIL); V12 near-boundary 10 vs 5 points; V13 Saline prior level; V3 full
  rebuild never re-run independently; aquifer and MI Census columns empty; IMD missing for Karnataka taluks; NWDP
  manual semantics provisional; availability uses state-year dates only (no per-row posting check); Kerala 2025 ruling.
- **L3:** no verification report.
- **L4:** T8 2025 not blind; T10 per-row test predictions not saved; T9 macro-F1 convention (classes present in the
  truth) not stated beside Tier B; T13 leave-one-state-out not reported for the tuned model; hybrid "persistence +
  model when no prior" never tested.
- **L5:** every deliverable (items 21–33) missing or unfinished; no handoff.
- **Housekeeping:** pacer test flake (`test_rainfall_and_et_run_concurrently_and_share_the_pacer`); `graphify-out/`
  untracked; M9–M12 still list unmet prerequisites.

## Commands executed

```text
git fetch; git status --short; git log -1 --format='%H %cI' main / origin/main; git tag -l; git ls-remote origin 'refs/tags/*'
git reflog show --date=iso origin/main; git log --format='%h %cI' --follow -- reports/allindia_l4_selection_rule.md
git ls-files | grep ^data/; git diff --stat HEAD -- models/
.venv\Scripts\python.exe -B <scratch>\b6.py      -> 117 raw files with sha256, 10/10 re-hash MATCH
.venv\Scripts\python.exe -B <scratch>\b7.py      -> WRIS requests on 12 Dec: ET-remaining only, ended 06:23 IST
.venv_ml\Scripts\python.exe -B <scratch>\d.py    -> L2 hashes, counts, leakage, polygons, SEALED, availability
.venv_ml\Scripts\python.exe -B <scratch>\e.py    -> folds, district overlap, CV metrics from OOF
.venv_ml\Scripts\python.exe -B <scratch>\e18.py  -> 2025 baselines recomputed vs allindia_l4_test_results.json
.venv_ml\Scripts\python.exe -B -m uvicorn model3_classification.api.app:app --host 127.0.0.1 --port 8765; curl /health, /classify x4
bash <scratch>\tests.sh                          -> every test suite + tools\verify_m0.py
```
