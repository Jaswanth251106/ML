# Handoff Report — Level 7A: housekeeping, label-availability review, ADR-0019 draft

- **Session:** Claude Code implementation session (operator-approved Level 7A, 2026-12-11). No India-WRIS or other network requests; no data deleted; no date changed.
- **Status:** steps 1–4 done; **stopped for operator approval of ADR-0019 and of the availability dates** (step 5).
- **Independent verification:** not yet done (ADR-0013). Nothing here is marked COMPLETED.

## 1. Summary

1. **Housekeeping (pushed to origin/main):**
   - Committed the ADR-0018 remediation, with its missing handoff `docs/handoffs/LEVEL1_REMEDIATION.md`.
   - Committed the independent Level 1–5 verification reports.
   - Fixed the milestone record together with `tools/verify_m0.py`.
   - Made `tools/verify_m1.py` fail gracefully when the vanished Recycle Bin copy is missing.
   - Retired `model3_classification/experiments/train_baseline.py`.
   - Ran every test suite.
2. **Raw-data copy:** instructions in §4 (robocopy plus a count and bytes check). Nothing was run and nothing was deleted.
3. **Label availability:** `data/audit/level7/label_availability_review.csv` (30 rows = 6 years × 5 states). It flags **10 UNKNOWN** cells (2017 and 2020, all states) and proposes dates with document and page. No date was changed.
4. **ADR-0019 drafted** (PROPOSED): `docs/decisions/ADR-0019-prior-category-and-v2-features.md`.

## 2. Commits

| Commit | Content | Pushed |
|---|---|---|
| `a965181` | ADR-0018 Level 1 remediation (the other session's work, committed unchanged) + new `docs/handoffs/LEVEL1_REMEDIATION.md` | yes |
| `582d955` | Independent verification reports, Levels 1–5, and the Level 1–5 summary | yes |
| `964ec7b` | Milestone record + verify_m0/verify_m1 fixes, train_baseline retired, F3-2/H-3 fixes, ADR-0018 amendment | yes |
| (next local commit) | Level 7A steps 3–5: review builder, ADR-0019 draft, this handoff | **no** (local only; awaiting operator) |

Push: `30ff016..964ec7b main -> main`. Origin already had the Level 6 commit `30ff016`.

`MILESTONES.md` (pushed) refers to this handoff, which reaches origin only when the operator authorizes the next push.

## 3. Step 1 — housekeeping details

### Milestone record (`config/project.json`, `MILESTONES.md`, `README.md`)

- `current_milestone` M8 → **M12**.
- `training_status` NOT STARTED → **IN PROGRESS**.
- M9–M12 NOT STARTED → **REVIEW PENDING**. Prerequisites M3–M8 are not COMPLETED; the operator authorized the work out of order. M11's independence criterion is not met.
- Nothing else in `project.json` changed. Before editing I checked that groundwater collection was **not active**; the M3 gate does not read these fields.

### `tools/verify_m0.py`

- `.venv_ml` is exempt from the workspace scan.
- `training_status` must equal what M9–M12 imply: NOT STARTED, IN PROGRESS or COMPLETED.
- Once training has started, the only model files allowed are `models/model3_h12_v1/{model.joblib, metadata.json, MODEL_CARD.md}`. The `model.joblib` SHA-256 must equal `metadata.json` `model_sha256`.
- Outside the data areas, the scan allows the git-ignored `demo_bundle/` (its `model.joblib` must be byte-identical to the package) and small `reports/*.csv` files.
- New tests in `tools/tests/test_m0_foundation.py`.

### `tools/verify_m1.py`

- New check "every legacy root still exists". It now reports the missing Recycle Bin copy (`$RKM3CNG`, 5 manifest assets) as **one clean FAIL** instead of crashing with FileNotFoundError.
- Assets under the missing root are skipped in the path, checksum, tree and sample checks. Paths are compared after `normcase`/`normpath`, so the manifest's forward slashes match.
- `training_status` is now derived from M9–M12.
- `tools/tests/test_m1_audit.py` skips the one test that needs a file under the missing root.

### Open-item fixes

- **F3-2:** `level1_groundwater/tests/test_s_m3_safeguards.py` now asserts `real["active"] == 0`; the old block expected 36 and was dead.
- **Group Y static boundary test:** `.venv_ml` added to `SKIP_DIRS` (see §7).
- **H-3:** `tools/level1_close_m3_authorizations.py` now gives the correct ADR-0018 filename.
- **ADR-0018:** appended "Amendment — training phase (Level 7A)". Its status stays PROPOSED.

### Retired

`model3_classification/experiments/train_baseline.py` now refuses to run: `main()` prints RETIRED and exits 2, because it does not apply `label_posted <= C(T*)`. The helper functions stay, because `level4_features/tests/test_real_features.py` imports them. New test: `model3_classification/tests/test_retired.py`.

### Not committed

`AquaViz_Classification_Model_Teammate_Handoff.docx` (tracked since the initial commit) was deleted from the working tree outside this session. I neither staged the deletion nor restored the file. **Operator decision:** restore with `git restore AquaViz_Classification_Model_Teammate_Handoff.docx`, or commit the deletion.

## 4. Step 2 — copying `data\raw` (about 41 GB, about 387,000 files) to an external drive

Run in PowerShell. Replace `F:` with the external drive's letter. Use an **NTFS or exFAT** drive: FAT32 cannot store files of 4 GB or more. Before starting, make sure no collector is writing into `data\raw`.

```powershell
$src = 'E:\classification\data\raw'
$dst = 'F:\AquaViz_backup\classification_data_raw'
New-Item -ItemType Directory -Force $dst | Out-Null
robocopy $src $dst /E /COPY:DAT /DCOPY:DAT /XJ /R:2 /W:5 /MT:8 /NP /NFL /NDL /LOG:E:\classification\logs\level7a\robocopy_raw.log /TEE
"robocopy exit code: $LASTEXITCODE  (0-7 = success, 8 or more = some files failed; see the log)"
```

- `/E` copies every subfolder. Nothing is ever deleted: do **not** add `/MIR`, `/PURGE`, `/MOV` or `/MOVE`.
- Re-running the same command resumes and copies only missing or changed files.

Verify afterwards (file count and total bytes must both match):

```powershell
$src = 'E:\classification\data\raw'
$dst = 'F:\AquaViz_backup\classification_data_raw'
$a = Get-ChildItem -LiteralPath $src -Recurse -File -Force | Measure-Object -Property Length -Sum
$b = Get-ChildItem -LiteralPath $dst -Recurse -File -Force | Measure-Object -Property Length -Sum
"source: {0:N0} files, {1:N0} bytes" -f $a.Count, $a.Sum
"copy:   {0:N0} files, {1:N0} bytes" -f $b.Count, $b.Sum
if ($a.Count -eq $b.Count -and $a.Sum -eq $b.Sum) { 'MATCH' } else { 'MISMATCH - re-run robocopy and check the log' }
```

Optional spot check of content: compare the SHA-256 of a few files, for example with `Get-FileHash -Algorithm SHA256` on the same relative path on both sides. The local copy stays in place. Whether to remove anything is a separate operator decision, and no delete command is given here.

## 5. Step 3 — label-availability review

- **Builder:** `tools/level7a_label_availability_review.py`. It is read-only and offline.
  - It re-checks every cited cover imprint with `pdftotext` on the cited PDF page and stops if any is missing.
  - Inputs: Step 2 v2 candidates, nationwide primary and historical labels, and the official document inventory.
- **Output:** `data/audit/level7/label_availability_review.csv`, plus `.json` with input and output SHA-256 and `dates_changed: 0`. Both are under the git-ignored `data/`.

| Year | States | Step 2 v2 date (earliest_verified_availability) | Source | Flag |
|---|---|---|---|---|
| 2017 | all 5 | none: 2017 labels are not in Step 2 v2 (nationwide `PNM299`, 2,228 rows in the 5 states) | — | **UNKNOWN** |
| 2020 | all 5 | none: 2020 labels are not in Step 2 v2 (nationwide `CGWB-BLOCK-2020`) | — | **UNKNOWN** |
| 2022 | all 5 | 2023-06-07 | CGWB catalogue posting of CGWB-BLOCK-2022 | VERIFIED (review note) |
| 2023 | MP, OD | 2024-02-20 | state reports MP-2023 / OD-2023 | VERIFIED |
| 2023 | RJ | 2024-02-20 (298; 297 via witness RJ-2023) | CGWB-BLOCK-2023 + RJ-2023 | VERIFIED |
| 2023 | KL, TN | 2025-01-10 | CGWB-BLOCK-2023 | VERIFIED |
| 2024 | KL, RJ | 2025-01-10 | CGWB-BLOCK-2024 | VERIFIED |
| 2024 | MP, OD | 2025-01-10 (most) / 2025-04-02 | MP-2024 / OD-2024, witness CGWB-BLOCK-2024 | VERIFIED |
| 2024 | TN | 2025-01-10 (313) / 2025-05-26 (1,200) | CGWB-BLOCK-2024 / TN-2024 | VERIFIED |
| 2025 | all 5 | 2026-01-02 (most) / 2026-05-07 | CGWB-BLOCK-2025 / state reports | VERIFIED |

All VERIFIED dates come from `data/audit/labels_nationwide/official_document_inventory.csv` (status `VERIFIED_DOCUMENT_POSTING`).

**Proposed dates for the UNKNOWN cells.** Nothing has been applied; the operator chooses:

| Label year | Proposal A: CGWB catalogue posting (same rule as Step 2 v2) | Proposal B: cover imprint of the same-year national report (earlier, not a posting) |
|---|---|---|
| 2017 | **2023-06-06**: PNM299 "Block wise GWRA Table 2017", `https://cgwb.gov.in/cgwbpnm/public/publication-detail/299`; labels on PDF pp. 41–89 | **2019-07-31**: PNM549 National Compilation 2017, PDF p. 1 "July 2019" |
| 2020 | **2023-06-07**: CGWB-BLOCK-2020, `…/publication-detail/306`; labels on PDF pp. 62–134 | **2021-06-30**: CGWB-NAT-2020 Dynamic GW Resources of India 2020, PDF p. 2 "June, 2021" |

**Review note for 2022.** Every 2009–2022 document in the inventory has a catalogue date between 06 and 20 June 2023, which suggests a bulk re-posting rather than first publication. This is my inference; no local document states it. The 2022 national report's cover reads "October, 2022" (CGWB-NAT-2022, PDF p. 3).

For all later years, the covers (December 2023 to January 2026) are 1–8 months earlier than the posting dates. The CSV lists every one. The posting rule is conservative and fails closed, so I recommend Proposal A unless the operator accepts imprint dates as evidence of public availability.

**Why the choice matters (ADR-0019 D1).** With Proposal A, a prior category is available only for target years ≥ 2025, so it is MISSING for every 2022–2024 training row. With Proposal B (and the 2022 imprint), priors exist for 2023 (from 2020) and 2024 (from 2022).

## 6. Step 4 — ADR-0019 (PROPOSED)

`docs/decisions/ADR-0019-prior-category-and-v2-features.md`:

- **D1:** exactly one label-derived input, `prior_published_category`: the latest official category of the same certified unit with availability ≤ C(T), otherwise MISSING. UNKNOWN dates give MISSING.
- **D2:** explicit state.
- **D3:** environmental and demand-proxy covariates, only when the vintage used was published ≤ C(T). Each needs a feature registry entry and its own collection authorization.
- **D4:** every other forbidden pattern stays forbidden, including prior age, second prior, neighbour or aggregate categories, and anything from a GEC report.
- The ADR explains why D1 is not leakage: the value is public at C(T); it comes from an earlier assessment, not the target's inputs; no class-defining numbers are used; the date gate fails closed.
- It also records that the 2025 test is spent, so any v2 claim needs a new holdout.

## 7. Tests performed and actual results

All runs were offline: a network guard (`sitecustomize.py`) was on `PYTHONPATH`. The runner is `logs/level7a/run_tests.sh` and the log is `logs/level7a/tests.log` (both git-ignored).

| Suite | Interpreter | Result |
|---|---|---|
| model3_classification/tests | .venv | 53 OK (34 skipped: they need `.venv_ml`) |
| model3_classification/tests | .venv_ml | 53 OK |
| offline_followup/tests | .venv / .venv_ml | 162 OK / 162 OK |
| offline_preparation | .venv | 22 OK |
| level1_groundwater/tests | .venv | 590 run, **3 errors**, then fixed (see below); module rerun 21/21 OK |
| level_nwdp_bulk/tests | .venv | 34 OK |
| level2_rainfall/tests | .venv | 27 OK |
| level3_evapotranspiration/tests | .venv | 28 OK |
| level4_features/tests | .venv | 33 OK (22 skipped) |
| level4_geography/tests | .venv | 35 OK |
| level4_labels/tests | .venv | 63 OK |
| gec_labels/tests | — | no tests (placeholder `.gitkeep` only) |
| tools/tests | .venv | 132 OK (1 skipped: the C03 file under the missing Recycle Bin root) |

**The 3 errors:** all in `test_y_transmission_boundary.StaticBoundaryTests`.
- **Cause:** the static scan of project `.py` files did not exempt `.venv_ml`, the ML environment created in Level 3. It therefore parsed third-party site-packages, and one of them is not UTF-8. This was pre-existing since Level 3.
- **Fix:** added `.venv_ml` to that test's `SKIP_DIRS`, the same exemption as in `verify_m0`. The module now passes 21/21.

**A guard notice, not a data change:** my first rerun of that module overlapped the full run's `level4_labels` suite. The module's data guard then saw `data/checkpoints/groundwater_labels.sqlite-shm` get a new timestamp at 15:58:21. That file is SQLite's shared-memory index. `groundwater_labels.sqlite` (2026-12-04) and its empty `-wal` were unchanged. The rerun after the full run finished was clean.

**Verifiers:**
- `tools/verify_m0.py`: **PASS** (log `logs/level7a/verify_m0_final.log`).
- `tools/verify_m1.py`: exactly **one FAIL**, "every legacy root still exists" (the Recycle Bin copy `$RKM3CNG` is gone; 5 assets). Every other check passes, and the script exits 1 cleanly.
- `train_baseline.py --plan`: exits 2 with RETIRED.

## 8. Blockers and open items

- **Operator approvals pending:** ADR-0019 (D1–D3), the 2017 and 2020 availability dates, and whether the 2022 date stays.
- **verify_m1:** one FAIL remains by design: the Recycle Bin copy `$RKM3CNG` no longer exists (5 assets). How M1 should treat it is the operator's decision: accept it as gone, or re-baseline the M1 manifest.
- **Deleted `.docx`:** see §3.
- **Still open from the Level 1–5 summary:**
  - F3-1 (Level 1);
  - the Level 4 E14/G16 report fixes;
  - the model card's post-hoc selection note;
  - Level 6 demo independent verification.
- **H-5 backup:** the raw-data copy (§4) has not been made yet.

## 9. Next recommended action

1. Operator: decide on the §5 dates and the ADR-0019 checklist.
2. A separate verification session reviews Level 7A (commits C and D, the review CSV, ADR-0019).
3. Only after approval: a Level 7B implementation (gate allowlist, prior feature, state feature) under a new authorization.

## 10. Changes requiring independent review

- The `tools/verify_m0.py` training-phase rules and the model-package hash check.
- The `tools/verify_m1.py` missing-root handling.
- The milestone status changes (M9–M12 REVIEW PENDING; `current_milestone` M12).
- The label-availability review builder and its imprint evidence.
- The ADR-0019 reasoning, especially D1 and the date dependency.
