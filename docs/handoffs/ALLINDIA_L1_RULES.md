# Handoff Report — ALL-INDIA Level 1: Secure, consolidate and set the rules

## 1. Summary
- **Milestone ID:** ALLINDIA_L1_RULES
- **Responsible session:** Claude Code implementation session
- **Role:** implementation
- **Date and time:** 2026-12-12, IST (+05:30)
- **Resulting status:** **REVIEW PENDING.** It waits on three things: the external copy (§2.1, run by the operator), the operator's approval of ADR-0020 (§5), and independent verification (§7).
- **Authorization:** operator approved Level 1 on 2026-12-12. Conditions: no new downloads, no training.
- **What happened:**
  - **Network:** the only network use was web searches and page reads for label-release evidence (§4). No data was downloaded.
  - **Models:** none trained. No feature table, dataset or package rebuilt.

## 2. Backup

### 2.1 `data\raw` to the external drive (operator runs this)
No external drive is attached now: only C:, D: and E: exist, all fixed disks, and earlier reports record them as one physical disk.

**Size today:** `data\raw` holds **418,769 files, 56,861,602,671 bytes (about 53 GiB)**. The target must be NTFS or exFAT, because FAT32 cannot hold files of 4 GB or more. Stop any collector first.

Replace `F:` with the external drive's letter:

```powershell
$ext = 'F:\AquaViz_backup'
New-Item -ItemType Directory -Force $ext, 'E:\classification\logs\allindia_l1' | Out-Null
robocopy 'E:\classification\data\raw' "$ext\classification_data_raw" /E /COPY:DAT /DCOPY:DAT /XJ /R:2 /W:5 /MT:8 /NP /NFL /NDL /LOG:E:\classification\logs\allindia_l1\robocopy_raw.log /TEE
"raw exit code: $LASTEXITCODE  (0-7 = success, 8+ = failures, see the log)"
robocopy 'E:\classification\data_backup\20261212T121824+0530' "$ext\checkpoints_20261212T121824+0530" /E /COPY:DAT /DCOPY:DAT /R:2 /W:5 /NP /LOG:E:\classification\logs\allindia_l1\robocopy_checkpoints.log /TEE
"checkpoint exit code: $LASTEXITCODE"
```

- `/E` copies every subfolder. Do **not** add `/MIR`, `/PURGE`, `/MOV` or `/MOVE`: nothing is ever deleted on either side.
- Re-running a command resumes and copies only missing or changed files.

**Check** (count and bytes must both match; then re-validate the checkpoint copy from its manifest):

```powershell
$ext = 'F:\AquaViz_backup'
foreach ($pair in @(@('E:\classification\data\raw', "$ext\classification_data_raw"),
                    @('E:\classification\data_backup\20261212T121824+0530', "$ext\checkpoints_20261212T121824+0530"))) {
  $a = Get-ChildItem -LiteralPath $pair[0] -Recurse -File -Force | Measure-Object Length -Sum
  $b = Get-ChildItem -LiteralPath $pair[1] -Recurse -File -Force | Measure-Object Length -Sum
  "{0}`n  source {1:N0} files {2:N0} bytes`n  copy   {3:N0} files {4:N0} bytes`n  {5}" -f $pair[0], $a.Count, $a.Sum, $b.Count, $b.Sum, $(if ($a.Count -eq $b.Count -and $a.Sum -eq $b.Sum) {'MATCH'} else {'MISMATCH'})
}
E:\classification\.venv\Scripts\python.exe -B E:\classification\tools\level1_backup_checkpoints.py --verify "$ext\checkpoints_20261212T121824+0530"
```

**Result:** **NOT YET RUN.** MATCH/MISMATCH will be reported after the operator runs the copy and pastes the output.

### 2.2 SQLite checkpoints: online backup with `VACUUM INTO` (done)
- **Tool:** the existing `tools/level1_backup_checkpoints.py`, with a new `--method vacuum` option. The default stays the online-backup API.
- **Source safety:**
  - Each source is opened `mode=ro` with `NO_CKPT_ON_CLOSE`, so the WAL is never checkpointed or deleted.
  - The main file and the `-wal` are SHA-256 hashed before and after. Any change aborts the run.
  - `VACUUM INTO` cannot run inside a transaction, so the row counts and the copy are two separate reads. The unchanged-hash check proves nothing was written between them.
- **Run:** `.venv\Scripts\python.exe -B tools\level1_backup_checkpoints.py --method vacuum`, exit 0.
- **Output:** `data_backup\20261212T121824+0530\` (git-ignored). It holds 15 databases plus `backup_manifest.json` and `.csv`.
- **Result:** all integrity_check = ok, all row counts match, all sources unchanged. `rainfall.sqlite-wal` is still 4,140,632 bytes.

| Database | Tables | Rows | | Database | Tables | Rows |
|---|---:|---:|---|---|---:|---:|
| evapotranspiration | 9 | 11,110 | | groundwater_revisit_R02 | 10 | 7,029 |
| evapotranspiration_remaining | 9 | 33,938 | | labels_nationwide | 5 | 56,840 |
| geographic_references | 2 | 872 | | labels_nationwide_lgd | 2 | 62 |
| geographic_references_nationwide | 2 | 2,018 | | level8b_tn_firkas | 2 | 134 |
| groundwater | 10 | 330,422 | | nwdp_bulk | 6 | 2,618 |
| groundwater_labels | 4 | 12,642 | | nwdp_processing | 6 | 867 |
| groundwater_m2_sample | 10 | 248 | | rainfall (main + WAL) | 8 | 350,117 |
| groundwater_revisit_R01 | 10 | 13 | | | | |

`data/interim/gw_speed/snapshot/groundwater.sqlite` is a snapshot copy, not a checkpoint, so it was not included.

## 3. Old-plan loose ends

| Item | Result |
|---|---|
| **Level 7B commit** | **Already done** by the ALLINDIA Level 0 session in `def1a9a`, which is on `origin/main`. It contains `level7b_more_data/` (code + tests), `config/level7b_imd_collection_plan.json` and `docs/handoffs/LEVEL7B_MORE_DATA.md`, so no reconstruction was needed. IMD manifests are under git-ignored `data/` (not committed, as for every level). `level7c_features/build_v2.py` now imports on a clean clone. |
| **ADR-0019 note** | Appended "Note — 2026-12-12": IMD gridded rainfall is an environmental observation judged by **observation date ≤ C(T)**, not publication date. D3 still governs static and demand-proxy covariates. No table was rebuilt: the Level 7C dictionary still marks the IMD columns `FEATURE_PENDING_AVAILABILITY`. |
| **TwoStageClassifier fix** | `level7d_model/model_v2.py`: with no prior in the fit rows, `stage1_ = None`; `predict` and `predict_proba` return stage 2 alone and `p_change` returns NaN. Regression test `test_no_prior_in_fit_rows_uses_stage2_alone`. **Consequence:** the code hash pinned by `reports/level7_selection_rule.md` no longer matches, so the 7D guard now **refuses** `cv`/`select`/`backtest`. This is intended: the Level 7D results stay as recorded, and any rerun is post hoc and needs a new rule. The v2 package (`models/model3_h12_v2/`) is unaffected: its stage 1 was fitted, all 65 Model 3 tests pass and the golden requests reproduce. Its metadata `code_sha256` now records the pre-fix code. |
| **Kerala (Level 8A)** | **Operator decision needed: approve or reject.** See §6. |

## 4. Label availability, every state, 2017–2025

- **Tool:** `tools/allindia_l1_label_availability.py` (offline, read-only).
- **Outputs:**
  - audit: `data/audit/allindia_l1/label_availability_allindia.csv`;
  - config: the new `allindia` block in `config/label_availability_approved.json`.
- The existing `assessment_years` entries are unchanged.

**Rule (fail-closed):**
- **2017, 2020, 2022:** the operator-approved national date for every state.
- **2018, 2019, 2021:** no national assessment.
- **2023–2025:** the earliest verified catalogue posting of **one** document that lists **every** unit name of that state's national block-wise table; otherwise the national block-wise posting. A partial state report never sets the date.
- **Cross-check:** the rule reproduces the approved Step 2 v2 dates for MP, OD and RJ (2023: 2024-02-20; 2024: 2025-01-10; 2025: 2026-01-02).

| Year | Result (36 states/UTs each) |
|---|---|
| 2017 | **UNKNOWN for all 36** |
| 2018, 2019, 2021 | NO_NATIONAL_ASSESSMENT |
| 2020 | 2022-01-31 (approved, Economic Survey 2021-22) |
| 2022 | 2022-11-09 (approved, PIB 1874808) |
| 2023 | 2024-02-20 for Lakshadweep, MP, Odisha, Rajasthan and Sikkim (complete state report); 2025-01-10 (CGWB-BLOCK-2023) for the other 31 |
| 2024 | 2025-01-10 for all 36 (CGWB-BLOCK-2024) |
| 2025 | 2026-01-02 for all 36 (CGWB-BLOCK-2025) |

**Evidence gathered.** pib.gov.in refused every automated read (HTTP 403), so PIB dates are known only from search-result text.

| Year | Release evidence | Read? |
|---|---|---|
| 2017 | Rajya Sabha USQ 3251, 22 Jul 2019 (Karnataka taluk counts per the 2017 assessment; copy on an MP's website) | no (403) |
| 2017 | Lok Sabha USQ 3840, 18 Mar 2021, and PIB PRID 1705797, 18 Mar 2021 (6,881 units, 1,186 Over-exploited) | no (403) |
| 2023 | PIB PRID 1981600, "Posted On: 01 DEC 2023", Minister releases the 2023 report; CGWB catalogue posting of PNM1141 (National Compilation 2023) on 01 Dec 2023 | posting verified in inventory; PIB not read |
| 2024 | Akashvani newsonair.gov.in, 1 Jan 2025: "Union Jal Shakti Minister C R Patil yesterday released the Dynamic Ground Water Resource Assessment Report for the year 2024"; CGWB-NAT-2024 posted 30 Dec 2024 | **read** |
| 2025 | PIB PRID 2206073, 18 Dec 2025, "Findings of Dynamic Groundwater Resources Assessment"; CGWB-NAT-2025 posted 07 Nov 2025 | posting verified; PIB not read |

### UNKNOWNs and decisions for the operator
1. **2017, all 36 states: UNKNOWN.**
   - **Candidates:** 2019-07-22 (RS USQ 3251) and 2021-03-18 (LS USQ 3840 / PIB 1705797).
   - **Both are ≤ C(2022) = 2021-03-31.** If you accept either, 2017 priors become usable for every target year 2022–2025. In particular, 2022 rows get a prior for the first time.
   - Neither page could be read by this session. A manual read of either page by you would settle it.
2. **2023 national release (2023-12-01) versus document postings.**
   - The 2022 precedent used the national report's release date for every unit's label. Applying the same precedent to 2023 gives 2023-12-01 for all 36 states.
   - That is ≤ C(2025). It would give 2023 priors to T = 2025 rows in 31 more states.
   - The national report itself prints no unit-level table. **Proposed, not applied.**
   - The same choice for 2024 (2024-12-31) and 2025 (2025-12-18) changes nothing for T ≤ 2027.
3. **Kerala 2023.** Level 8A matched PNM1288 (posted 2024-02-20) 152/152 to CGWB-BLOCK-2023. One national unit name, `BALLUSSERY`, has no exact normalized match in PNM1288 (152 names each, so PNM1288 spells it differently). The strict name rule here therefore does not accept it, and Kerala keeps 2025-01-10. Under 2024-02-20, Kerala 2023 priors would reach T = 2025.
4. **Sikkim 2023.** The complete state report PNM1277 lists 34 units against 6 in the national table, so the unit systems differ. The date is set, but which unit system the target uses must follow ADR-0020 §1 (official unit per year).

**Not yet read by any builder.** `level7c_features/build_v2.py` and the Level 7A tools read only `assessment_years`. Wiring `allindia` in is part of the next build, after ADR-0020. The config's SHA-256 has changed, so the Level 7C manifest records an earlier hash.

## 5. ADR-0020 (PROPOSED)
`docs/decisions/ADR-0020-all-india-contract.md` covers:
- target, cutoff;
- allowed inputs, including the three numeric `prior_*` SoE inputs;
- forbidden inputs;
- tiers A/B/C, never pooled;
- evaluation and metrics.

**Its §8 lists four points to settle before approval.** The main one: **Kerala 2025 was already scored once** (Level 7D Kerala supplement, 87 rows). Under the drafted rule it would count as sealed.

## 6. Kerala (Level 8A): approve or reject?
- **What 8A found:** 0 true label conflicts, 0 duplicates or renames, and 0 urban assessment units. 104 of 152 blocks (416 rows) match exactly one 2017 polygon each; 48 blocks are excluded with reasons.
- **What has not happened:** no independent verification of 8A yet.
- **Approve:** Kerala rows join the main H12 rows (`MAIN_WITH_KERALA`).
- **Reject:** Kerala stays separate.
- **Recommendation:** approve only after the 8A verification session (§7) passes.

## 7. Verification sessions still needed (ADR-0013, each a fresh Claude Code session)

| # | Work | Handoff | Verification report |
|---|---|---|---|
| 1 | Level 6 Colab demo | `LEVEL6_COLAB_DEMO.md` | none |
| 2 | Level 7A cleanup and rules | `LEVEL7A_CLEANUP_AND_RULES.md` | none |
| 3 | Level 7B more data (IMD 2018–25, Kerala) | `LEVEL7B_MORE_DATA.md` | none |
| 4 | Level 7C features v2 | `LEVEL7C_FEATURES_V2.md` | none |
| 5 | Level 7D models v2 | `LEVEL7D_MODEL_V2.md` | none |
| 6 | Level 7E package v2 | `LEVEL7E_PACKAGE_V2.md` | none |
| 7 | Level 8A Kerala review | `LEVEL8A_KERALA_REVIEW.md` | none |
| 8 | Nationwide labels pipeline (level4_labels/nationwide) | memory + README | none |
| 9 | Nationwide geography mapping (level4_geography/nationwide, incl. the L0 crosswalk rebuild) | `ALLINDIA_L0_DATA.md` | none |
| 10 | ALLINDIA Level 0 data | `ALLINDIA_L0_STOP1.md`, `ALLINDIA_L0_DATA.md` | none |
| 11 | This level (ALLINDIA L1) | this file | none |

## 8. Files

| Path | Change |
|---|---|
| `level7d_model/model_v2.py` | TwoStageClassifier: stage 2 alone when no fit row has a prior |
| `level7d_model/tests/test_model_v2.py` | + regression test |
| `tools/level1_backup_checkpoints.py` | + `--method vacuum` (`VACUUM INTO`) |
| `offline_followup/tests/test_level1_regressions.py` | backup test runs both methods |
| `tools/allindia_l1_label_availability.py`, `tools/tests/test_allindia_l1_label_availability.py` | new: all-India availability rule + test |
| `config/label_availability_approved.json` | + `allindia` block (existing keys unchanged) |
| `docs/decisions/ADR-0019-prior-category-and-v2-features.md` | + dated IMD observation-date note |
| `docs/decisions/ADR-0020-all-india-contract.md` | new, PROPOSED |
| `README.md` | the TwoStage defect line now says fixed, results not rerun |
| `docs/handoffs/ALLINDIA_L1_RULES.md` | this report |

- **Not committed:**
  - `graphify-out/` (local code graph);
  - `level8a_kerala_review/tests/__init__.py`, a one-blank-line local change not made by this session.
- **New dependencies:** none in the project environments. `.venv_graphify/` is a separate tool venv; see §9.

## 9. Tests (actual results, 2026-12-12)

| Check | Command | Result |
|---|---|---|
| Level 7D | `.venv_ml\Scripts\python.exe -m unittest discover -s level7d_model/tests -t .` | **PASS** 12/12 |
| Model 3 (incl. v2 package golden requests) | `.venv_ml ... -s model3_classification/tests` | **PASS** 65/65 |
| Backup tool, both methods | `.venv ... offline_followup.tests.test_level1_regressions.BackupToolTests` | **PASS** |
| Availability rule | `.venv ... tools.tests.test_allindia_l1_label_availability` | **PASS** 2/2 |
| offline_followup suite | `.venv -B -m unittest discover -s offline_followup/tests -t .` | **FAIL** 1/162: `test_source_immutability`. `label_geography_crosswalk.csv` was rebuilt by ALLINDIA L0 and no longer matches the Step 2 v2 pin. Pre-existing from L0, not from this level. |
| Foundation | `.venv\Scripts\python.exe tools\verify_m0.py` | **FAIL** 18/19: 106 files under `.venv_graphify/` |
| tools/tests | `.venv -m unittest discover -s tools/tests -t .` | **FAIL** 2/141 (1 skipped): `test_no_collected_data_in_project` and `test_verify_m0_reports_pass`, both from `.venv_graphify/` |

**About `.venv_graphify/`:** this session created it earlier on 2026-12-12 for a local code graph, and it is not git-ignored. The fix is the operator's choice: delete it, or add it to `.gitignore` and verify_m0's `SKIP_DIRS` as was done for `.venv_ml`. Either way verify_m0 passes again.

## 10. Next steps
1. **Operator:** run §2.1 and paste the output. I report MATCH/MISMATCH.
2. **Operator:** decide §4 items 1–4, Kerala (§6) and `.venv_graphify` (§9), then approve or amend ADR-0020.
3. **Verification sessions:** the §7 list.
4. **Not started, and not authorized:** wiring the `allindia` block and ADR-0020 into the builders.
