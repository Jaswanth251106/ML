# Handoff Report — Step 3 v2: environmental data corrections

## 1. Summary
- **Milestone ID:** Step 3 corrective release `step3_v2_corrections_20261210`
- **Responsible session:** Claude Code implementation session (2026-12-10)
- **Role:** implementation
- **Date and time:** 2026-12-10 IST (UTC+05:30)
- **Resulting status:** REVIEW PENDING. Independent verification and operator acceptance are required.
- **Scope of this session:**
  - Only offline work, with every source opened read-only.
  - No API request, no collector run, no checkpoint write, no commit.
  - `MILESTONES.md` and ADR-0017 are unchanged.

## 2. Defect fixes and results

### 2.1 Groundwater depth vs elevation (defect 1)
- **Old rule:** v1 applied `abs(value) > 500` to every datatype.
- **New rule for depth (GGZ, HGZ, metres below ground):** it keeps the 500 m limit and the sentinel checks (±999, ±999.999, ±9999).
- **New rule for elevation (MS4, MSL, metres above mean sea level):** valid range [-10, 6000] m. Below -10 is flagged for review, and above 6000 or a sentinel is invalid. The depth limit is never applied.
- **Results** (28,207,703 reconciled rows, streamed):
  - MS4 telemetric values above 500 m that v1 excluded: **369,069 now valid**, 3,507 flagged (below -10 m).
  - MSL values above 500 m: 201 (133 manual, 68 telemetric). All are flagged `ELEVATION_NEGATIVE_REVIEW`, because they are large negatives such as -600. **None are accepted automatically.**
  - Elevation rows below -10 m, kept for review: MS4 12,901 and MSL 9,044. Only 36 MSL rows fall in the valid range at all. MSL is unusable without a datum review.
- **Elevation stays a separate datum.** It is not in the mandatory pilot features.

### 2.2 Groundwater sign (defect 2)
- **No `abs()`.** GGZ below zero and HGZ above zero are normalised to positive depth below ground, with status `SIGN_CONVENTION_EMPIRICAL`. The project has **no official India-WRIS field definition** confirming this convention, so it is recorded as the dominant observed convention, not a verified one.
- **Opposite-sign values** get `SIGN_AMBIGUOUS`. Zero depth gets `ZERO_DEPTH_REVIEW`. Both are kept out of the strict primary series, and their raw values are untouched.
- **Exclusions across the five states:**

  | Datatype | Reason | Rows |
  |---|---|---:|
  | GGZ | positive value (opposite sign) | 774,821 |
  | GGZ | zero | 145,349 |
  | GGZ | above 500 m | 118,071 |
  | GGZ | sentinel or non-finite | 34,211 |
  | HGZ | negative value (opposite sign) | 284 |
  | HGZ | zero | 7,820 |

- **Family evidence** is in `gwl_sign_family_evidence.csv`, per state, agency, datatype and mode:

  | Family verdict | Families |
  |---|---:|
  | Consistent (≥ 99% expected sign) | 16 |
  | Mostly consistent (90–99%), needs review | 11 |
  | Inconsistent | 3 |

  The three inconsistent families:

  | Family | Rows | Expected sign | Note |
  |---|---:|---:|---|
  | Odisha GW, GGZ, telemetric | 5,016,407 | 89.0% | |
  | Kerala GW, GGZ, telemetric | 999,883 | 85.0% | |
  | Rajasthan GW, HGZ, manual | 53,543 | 88.2% | low share comes from 6,327 zeros, not opposite signs |

- **Station evidence** is in `gwl_station_sign_classes.csv`, for GGZ and HGZ readings that are non-zero and not a sentinel:

  | Station class | Stations |
  |---|---:|
  | All readings with the expected sign | 26,583 |
  | Mixed, at least 90% expected sign | 2,179 |
  | Mixed, unstable | 371 |
  | **Every reading reversed** | **144** |

  - **Odisha GW telemetric GGZ:** 93 stations have every reading reversed (226,511 readings). This looks like a station-level reversed convention, not noise. They stay excluded. Flipping them is an operator decision and needs evidence.
  - **Other pilot stations with every reading reversed:** Rajasthan GW manual GGZ 4 stations (1,158 readings) and MP CGWB manual HGZ 2 stations.
- **Mode and conflicts:** manual and telemetric readings stay separate. Agency-qualified station codes never overlap between modes. The 627 Rajasthan `CONFLICT_FLAGGED` rows are outside the partitions (`quarantined_conflicts.csv.gz`) and stay excluded.

### 2.3 Groundwater seasonal availability (approved gate kept: at least 4 readings plus a pre- and post-monsoon reading)
- **The conflict:**
  - `offline_followup/feature_eligibility.py`, `step3_env_qa.py` and the forecasting spec define pre-monsoon as March–May.
  - The H0 M8 code (`level4_features/real/build_real_features.py`), `M8_REAL_FEATURE_READINESS.md` and `AQUAVIZ_FEATURE_SPECIFICATION.md` use April–June.
  - Post-monsoon is October–December in all of them.
- **This release computes both** (`gwl_h12_station_coverage_by_season_definition.csv`) and picks neither.
- **Recommendation: March–May, for operator approval.** Under H12 the pre-monsoon reading must fall before the 31 March cutoff of year T-1. With the window 1 April T-2 to 31 March T-1, April–June and March–May of T-2 both lie inside the window, so either is admissible. March–May matches the existing Step 3 gate and the verifier's recommendation. It also captures the CGWB pre-monsoon round, which in many states is measured in late March or April. April–June also includes June, which overlaps monsoon onset. The definitions differ most for telemetric stations: MP 2025 has 1,194 stations under March–May and 980 under April–June, and RJ 2025 has 434 and 184.
- **2025 stations passing the gate (at least 4 readings plus pre- and post-monsoon; March–May / April–June):**

  | State | Manual | Telemetric |
  |---|---|---|
  | Madhya Pradesh | 0 / 0 | 1,194 / 980 |
  | Odisha | 334 / 334 | 682 / 612 |
  | Rajasthan | 389 / 389 | 434 / 184 |

- **Two-reading manual sensitivity:** a separate experimental column, not a change to the gate. Rajasthan manual wells are mostly read twice a year, so 2025 has 389 stations under the primary gate and 5,263 under the two-reading sensitivity. That is a large but **experimental** gain. It needs operator approval and must be reported separately.

### 2.4 Rainfall MPS duplicates (defect 3)
- **Method:** an on-disk SQLite work file, deleted after the run, under bounded RAM. The source checkpoint was opened read-only. All 54,753 COMPLETE pages of MP, OD and RJ were scanned.
- **Identity investigation** (MP 2022, the verifier's sample; `mps_identity_investigation.csv`):

  | Identity used | Groups | Exact-duplicate extra rows | Groups with differing values |
  |---|---:|---:|---:|
  | station + date | 59,180 | 23,128 | 1,432 (12,484 rows) |
  | station + full `dataTime` | 93,360 | 0 | 0 |
  | state + agency + mode + station + `dataTime` | 93,360 | 0 | 0 |

- **Root cause:** the verifier's duplicates are an artefact of keying on the date. Many MPS stations report several readings a day, at 3-hourly times such as 02:30, 05:30 and 11:30. The adopted identity is `(state, agencyName, dataAcquisitionMode, stationCode, dataTime)`. No other field (product, namespace, revision) was needed to separate rows.
- **Results:**

  | State | Raw MPS rows | Accepted | Exact copies collapsed | Conflict groups (rows) quarantined | Manual / Telemetric rows |
  |---|---:|---:|---:|---:|---|
  | Madhya Pradesh | 956,796 | 956,671 | 117 | 4 (8) | 605,419 / 351,377 |
  | Odisha | 511,019 | 511,019 | 0 | 0 | 135,227 / 375,792 |
  | Rajasthan | 1,239,545 | 1,239,545 | 0 | 0 | 882,411 / 357,134 |
  | **Total** | 2,707,354 | **2,707,235** | 117 | 4 (8) | |

  - Every row is in mm. There are no null values.
  - The 4 conflict groups are all MP `NCA` telemetric stations in Aug–Sep 2021, for example NCA0005 2021-08-31 with 44.6 and 21.4 mm. Each group is quarantined with every value and its `raw_file` and `page_row`, in `mps_conflict_quarantine.csv.gz` (8 rows, SHA-256 `9f6419bd…`). Nothing was averaged or chosen.
  - Accepted rows carry `identical_copies` and the first source location.
- **Sub-daily readings:** manual MPS station-dates with more than one reading number MP 39,058, OD 12,191 and RJ 79,122. Their most common times are 08:00 (870,242) and 08:30 (316,802), then 3-hourly times at about 50,000 each.
  - **A daily total cannot be built by summing these until the interval semantics are confirmed.** A reading could be the 24-hour total or a sub-daily increment.
  - The coverage table counts days with at least one reading. Step 4 must decide the daily-total rule, for example using only the 08:00 or 08:30 reading as the daily total, and that needs operator approval.
- **H12 coverage sensitivity** (manual MPS, accepted non-null values; `mps_h12_coverage_sensitivity_80_90_95.csv`). Real inclusive windows are used: 2025 has 366 days, so the thresholds are 293, 330 and 348 days.

  | State | Target year | Stations with any day | ≥ 80% | ≥ 90% | ≥ 95% |
  |---|---|---:|---:|---:|---:|
  | MP | 2022 / 2023 / 2024 / 2025 | 260 / 261 / 162 / 129 | 171 / 146 / 76 / 106 | 144 / 132 / 71 / 102 | 140 / 128 / 54 / 95 |
  | OD | 2022 / 2023 / 2024 / 2025 | 64 / 57 / 20 / 20 | 51 / 17 / 19 / 14 | 38 / 16 / 19 / 13 | 12 / 16 / 19 / 12 |
  | RJ | 2022 / 2023 / 2024 / 2025 | 339 / 340 / 343 / 344 | 331 / 331 / 341 / 273 | 327 / 331 / 330 / 273 | 327 / 331 / 330 / 269 |

  - Going from 90% to 80% adds few stations: in 2025, MP +4, OD +1 and RJ 0.
  - **Odisha manual MPS is thin:** 13 stations pass 90% in 2025. Odisha's rainfall coverage per block is the main weakness. Whether telemetric MPS (375,792 rows in Odisha) may count needs its own semantics review, and it is not enabled.
  - No threshold has been adopted.
- **Accepted export:** `data/processed/rainfall/step3_mps_v2_20261210/`, with partitions by state and year, `export_manifest.json` (per-file rows, bytes, SHA-256, gzip check), 2,707,235 rows. The row count was checked before publishing.

### 2.5 Rainfall export integrity (defect 4)
- **File:** `level2_rainfall/src/rainfall_coverage.py`.
- **Partition files:** each is written to `.part`, closed, read to the end of the gzip stream, then renamed atomically. That part was already in the as-found code.
- **Added in this session:**
  - A per-file manifest with rows, bytes, SHA-256 and a fresh gzip check.
  - **Row accounting.** The rows written must equal the sum of `pages.records` for COMPLETE windows, or the export raises an error and is **not published**. The building folder is kept for inspection.
  - `export_manifest.json` in the published folder.
  - The previously published `partitions` folder is renamed `partitions.__previous_<UTC>__` and **not deleted**.
- **Checkpoint total:** `pages.records` for COMPLETE windows sums to 57,565,887, which equals the collected total.
- **The truncated Rajasthan files** in `data/processed/rainfall/collection/partitions.__building__` were left untouched as evidence.
- **Versioned full export, run offline (2026-12-10, 13:46–14:26 IST):**
  - Command: `collect_rainfall.py --export` with `data/interim/step3_v2_corrections_20261210/rainfall_export_v2_config.json` and `rainfall_export_v2_queue.json`.
  - The checkpoint was opened read-only. The stale `logs/rainfall_collection/collector.lock` belonged to PID 19116, which was confirmed dead, and the export took it over.
  - **Published:** `data/processed/rainfall/export_v2_20261210/partitions/`, 35 files, **57,565,887 rows, equal to the checkpoint**.
  - **Independent recheck:** every file was rehashed and recounted against `export_manifest.json` with 0 mismatches and no `.part` files left.
  - **Coverage files:** `data/audit/rainfall_export_v2_20261210/`.
  - **Unresolved:** 55 REVIEW_REQUIRED windows, 50 in Tamil Nadu and 5 in Kerala. None are in the pilot states.
  - **Untouched:** `config/rainfall.json`, the live queue, `data/audit/m4` and the old canonical summary.
  - The old truncated `data/processed/rainfall/collection/partitions.__building__` is kept as evidence. It can be removed only on your instruction.

### 2.6 MPS product semantics (checked on raw pages)
- **Product:** `datatypeCode` MPS, description "MANUAL-Rainfall - SRG(Standard Rain Gauge)", `unit` "mm" (every MPS row checked; see per-state units in the manifest).
- **Interval:** not stated by the source.
  - The standard SRG practice is a 24-hour total read at 08:30 IST, which fits the most common times of 08:00 and 08:30.
  - Some readings are at other times (02:30, 05:30, 23:30), and some station-days have more than one reading (count in the manifest).
  - Status: **PROVISIONAL daily total**. Coverage counts distinct calendar dates. Sub-daily station-days need review before any daily sum.
- **MPS with telemetric mode** also exists. It is kept as a separate identity because mode is part of the key, and it is excluded from the manual coverage table.
- **Zero:** 0.0 is kept as an observed dry day. **Missing:** a day with no row is missing and is never zero-filled. A null `dataValue` is kept as null and is not counted as an observed day.
- **Other rainfall types:** GPC, GPR, MPM, IPC and MPA stay excluded from daily sums. Their accumulation and reset behaviour is unverified.

### 2.7 ET and NWDP
- **ET** stays `SCIENTIFIC_DEFINITION_UNVERIFIED` and is not enabled.
- **NWDP** source identity and overlap restrictions are unchanged, and nothing from NWDP was merged.

## 3. Files
### Created
| Path | Purpose |
|---|---|
| `offline_followup/step3_v2_station_sign.py` | per-station sign evidence |
| `level2_rainfall/tests/test_rainfall_export_integrity.py` | exporter manifest, refusal and keeps-previous tests |
| `data/audit/step3_v2_corrections_20261210/gwl_qa_summary.json` | groundwater QA v2 counts |
| `data/audit/step3_v2_corrections_20261210/gwl_sign_family_evidence.csv` | sign share per family |
| `data/audit/step3_v2_corrections_20261210/gwl_station_sign_classes.csv`, `gwl_station_sign_summary.json` | station sign classes |
| `data/audit/step3_v2_corrections_20261210/gwl_h12_station_coverage_by_season_definition.csv` | H12 coverage under March–May and April–June, plus the two-reading experiment |
| `data/audit/step3_v2_corrections_20261210/mps_summary.json`, `mps_identity_investigation.csv`, `mps_h12_coverage_sensitivity_80_90_95.csv` | MPS results |
| `data/processed/rainfall/step3_mps_v2_20261210/` | accepted MPS partitions, `export_manifest.json`, `mps_conflict_quarantine.csv.gz` |
| `data/interim/step3_v2_corrections_20261210/rainfall_export_v2_config.json`, `rainfall_export_v2_queue.json` | versioned export config; the queue copy has approval false |
| `data/processed/rainfall/export_v2_20261210/partitions/` + `data/audit/rainfall_export_v2_20261210/` | versioned full rainfall export (57,565,887 rows) and coverage |
| `data/interim/step3_v2_corrections_20261210/code_before/` | as-found copies of the two modified source files |

### Modified
| Path | Change |
|---|---|
| `offline_followup/step3_env_qa_v2.py` | rewritten: sign status renamed EMPIRICAL; zero depth gives no value; season definitions side by side; family evidence; bounded-memory MPS on disk; versioned outputs |
| `offline_followup/tests/test_step3_v2_corrections.py` | EMPIRICAL status; tests for coverage thresholds, both season definitions, identity classes and an MPS fixture pipeline (zero kept, exact duplicate collapsed, conflict quarantined with both values, modes kept separate, source unchanged) |
| `level2_rainfall/src/rainfall_coverage.py` | manifest, row accounting, refuse to publish, keep previous export |

## 4. Tests (actual results)
| Command | Result |
|---|---|
| `.venv\Scripts\python.exe -B -m unittest offline_followup.tests.test_step3_v2_corrections -v` | 8 tests, OK |
| `.venv\Scripts\python.exe -B -m unittest level2_rainfall.tests.test_rainfall_export_integrity -v` | 3 tests, OK |
| Step 2 + Step 3 + rainfall focused set (6 modules) | 56 tests, 55 pass, **1 FAIL**: `test_cli_refuses_without_approval_and_sends_nothing` asserts the live queue is unapproved, but live collection was approved on 2026-12-04. The test is stale; I didn't change it or the config. |
| `unittest discover -s offline_followup/tests` | 82 tests, OK |
| `tools\verify_m0.py` | every check passes except "no collected data, checkpoints or model artifacts". That M0-era check now fails by design, because collection has happened. |

## 5. Source preservation
- The checkpoints' size and modification time before the runs are in `logs/step3_v2/checkpoints_before.txt`. Every read used SQLite `mode=ro`.
- Raw archives were only read.
- The reconciled groundwater export, the step2_v1 release and the old rainfall building folder are unchanged.

## 6. Exact verification commands
```text
.venv\Scripts\python.exe -B -m unittest offline_followup.tests.test_step3_v2_corrections level2_rainfall.tests.test_rainfall_export_integrity -v
.venv\Scripts\python.exe -B -m offline_followup.step3_env_qa_v2 gwl        (about 2 min; compare gwl_qa_summary.json)
.venv\Scripts\python.exe -B -m offline_followup.step3_v2_station_sign
.venv\Scripts\python.exe -B -m offline_followup.step3_env_qa_v2 mps        (long; needs about 5 GB free on E:)
```
Then compare the partition SHA-256 values with `data/processed/rainfall/step3_mps_v2_20261210/export_manifest.json`, and spot-check five quarantine groups against their `raw_file` and `page_row`.

## 7. Open items for the operator
1. **GGZ sign convention:** accept it as empirical, or find an official definition. Decide whether to flip the 93 reversed Odisha GW stations (default: excluded).
2. **Pre-monsoon definition:** March–May (recommended) or April–June.
3. **Two-reading manual experimental variant:** yes or no. It matters a lot for Rajasthan.
4. **Rainfall coverage threshold:** 80, 90 or 95%. See the sensitivity table. 90% is still provisional.
5. **MSL elevation:** needs a datum review before any use.
6. **Backup, run 477 and the stale test:** see `AQUAVIZ_PHASE0_SAFETY_AND_BACKUP_20261210.md`.
