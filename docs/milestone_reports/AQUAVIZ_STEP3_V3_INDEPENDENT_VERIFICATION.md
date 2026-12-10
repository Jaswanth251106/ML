# Independent Verification Report — Step 3 v3 (final scientific corrections H1, H2, H3, H5)

## 1. Summary
- **Milestone ID:** Step 3 corrective release `step3_v3_corrections_20261210` (ADR-0017 H12 pilot).
- **Responsible session:** separate, fresh Claude Code verification session (ADR-0013). It did not write the v2 verification and did not implement v3.
- **Role:** verification.
  - Read-only on all code, data, checkpoints, tests, approval records and governance files.
  - The only repository file written is this report.
  - Checkpoints were read only through scratch copies, and the copies were deleted afterwards.
- **Date and time:** 2026-12-10, about 15:50–17:15 IST (UTC+05:30).
- **Resulting status:** Step 3 v3 stays **REVIEW PENDING** until the operator authorizes it. Step 4 is **not** started. No model was trained.

### Verdicts

| Item | Verdict |
|---|---|
| **A. Step 3 v3** | **CONDITIONAL PASS** |
| Implementation correctness (H1, H2, H3) | **PASS.** Every published count was reproduced exactly by independent code, with 0 row-level mismatches. |
| H5 test correction | **PASS with a test-isolation weakness** (§B.4) |
| Scientific validity | Conditional. The GGZ sign, Tier A 24-hour semantics, Tier B interval semantics and the IST time base are empirical and undocumented (§D). |
| New defects found by this verification | **F1** rainfall stations are attributed to states by the query, not by location. **F2** the 627 RJ conflicts are still in the partitions as flagged rows. **F3** groundwater coordinate defects. **F4** H5 test isolation. **F5** a mixed-unit count. **F6** the MS4 guard is not wired into any consumer. None changes a v3 number for 2022–2025 except F1, which changes **Odisha 2025 from 1 station to 0**. |
| **G. Step 4 readiness** | **CONDITIONALLY READY** |

---

## A. Step 3 v3 verdict — CONDITIONAL PASS

The v3 code does what the handoff says, and every count reproduces. The three v2 defects are corrected:
- MS4 is accepted as a measurement → now excluded.
- Month-only "March–May" gate → now year-aware.
- 08:30-only daily total → now regime-aware.

The pass is conditional for two reasons:
1. The scientific basis of the retained inputs is still partly empirical. These are operator decisions V3-D1, D3, D5 and D6.
2. This verification found issues that **Step 4 must handle**. Each is described in §B–§E: F1 (location-based station assignment), F2 (`quality_flags` filter), F3 (coordinate QA) and F6 (calling the feature guard).

None requires a v3 rebuild.

---

## B. Verified implementation corrections

### B.1 H1 — MS4 exclusion: verified
- **Method.** An independent stream over all **28,207,703** GWL rows in 1,188 s. It joins MS4 and GGZ at identical (state, agency, mode, station, timestamp) and does not import the v3 module.
- **Agreement with the v3 manifest.** 394 stations; 1,176,624 MS4 rows; **372,576** rows above 500 m. Per-station rows, pairs and counts above 500 m all match `derived_ms4_exclusion_manifest.csv` (0 differences).

| Verdict | Stations | MS4 rows | MS4 rows above 500 m |
|---|---:|---:|---:|
| Constant C = MS4 + GGZ (std ≤ 0.01 m) | **390** | **1,176,585** | **372,576 (all)** |
| Too few pairs (fewer than 10) | 3 | 12 | 0 |
| Not constant | 1 | 27 | 0 |

- **How constant is "constant".** Among the 390 stations the largest standard deviation is **4.0 × 10⁻⁵ m**, so C is constant to rounding.
- **The 4 remaining stations (39 rows):**
  - **Kerala CGWBNG0267** (5 pairs): C = 2.3 at every pair, std 0.
  - **Kerala CGWBNG0268** (2 pairs): C = 1.8, std 0.
  - **MP CGWB1MPJAB109** (5 pairs): C = 414.0, std 0.
    - These three are exactly constant too. They fail only the 10-pair minimum.
  - **Odisha CGWB1ODKRD047** (27 pairs): C ranges 43.48–45.46 m (std 0.47 m).
    - This is nearly constant, consistent with a derived series whose reference changes slightly, but not proven.
  - All 39 rows are excluded anyway, because MS4 is excluded as a code.
- **Restriction.**
  - Primary allowlist = {GGZ, HGZ}. MS4 = `DERIVED_FROM_GGZ_RESTRICTED`; MSL = `DATUM_UNVERIFIED_RESTRICTED`.
  - MSL: 9,055 of 9,080 finite values are negative despite the "AMSL" label.
  - The station-window eligibility file contains only `GGZ`, `HGZ` and `GGZ+HGZ` series (57,264 / 7,673 / 1,294 windows). No MS4 or MSL value enters it.
- **Double counting.**
  - `check_feature_codes()` refuses MS4, MSL, unknown codes, and GGZ + MS4 together.
  - **F6:** nothing outside v3 and its tests calls the guard yet. The legacy `config/m8_feature_config.json` registry differs from the v3 contract: it marks Manual `*` as UNKNOWN and has no HGZ rule. Step 4 must use the v3 contract and call the guard. Until then, "double counting is impossible" holds only for v3's own outputs.
- **Raw values preserved.** All 35 reconciled partitions re-hash equal to both the Dec 9 export manifest and v3's recorded input hashes (35/35). v3 writes no GWL values, only eligibility flags.
- **Limit of the evidence.** An exact algebraic identity shows MS4 carries no information beyond GGZ. It does **not** establish the physical datum of either series. The MS4 label "AMSL4" remains unexplained.

### B.2 H2 — Year-aware seasonal gate: verified
- **Windows.** The windows and intervals in `h12_season_intervals.csv` are exactly as specified. The 2025 window is 2023-04-01..2024-03-31 (366 days, including 2024-02-29), with April–May 2023 as pre-monsoon, October–December 2023 as post-monsoon, June 2023 as a flag, and March 2024 recorded only as a recession reading. Tests cover each boundary: 2023-03-31 and 2024-04-01 are both outside.
- **Gate re-implementation.** I re-implemented the gate with date comparisons, not v3's day bitmasks. All **66,231** station-window rows match v3 on **all 14 compared fields**:

  ```text
  n_readings, has_pre_AM, has_post_OND, has_june_T2, has_march_T1, pre_before_post,
  primary_eligible_ge4_same_cycle, sensitivity_june_pre_ge4, experimental_manual_ge2_same_cycle,
  v2_month_only_MAM_ge4, v2_month_only_AMJ_ge4, station_sign_class,
  sign_class_restricted_primary, datatype_codes
  ```

  Zero mismatches. This covers every station that passed v2 only through March T-1.
- **Before → after.** Reproduced from the row file and equal to `gwl_h12_seasonal_eligibility_v3.csv`. The v2 month-only column reproduces v2's published numbers.

  | Series | v2 → v3 |
  |---|---|
  | **RJ 2025 telemetric** | **434 → 171** |
  | MP 2025 telemetric | 1,194 → 980 |
  | MP 2023 telemetric | 296 → 50 |
  | OD 2023 telemetric | 332 → 203 |

- **Separate columns.**
  - The four-reading primary, two-reading Manual experiment (RJ 5,040 / 4,898 / 5,401 / 5,263) and June sensitivity are separate columns.
  - The experimental column is `None` for Telemetric and never alters the primary flag.
  - **No count inflation:** 0 primary-eligible windows have fewer than 4 distinct days. This includes the 1,294 mixed GGZ + HGZ windows.
- **Cutoff.** Readings are counted only when their date lies within [1 April T-2, 31 March T-1]. No reading after 31 March T-1 is counted. The cutoff day is included at any hour.
- **Pre before post.** The check is structurally true, because April–May T-2 always precedes October–December T-2. It is asserted, not data-dependent.
- **Correct versus approved.** The temporal logic is correct. Whether April–May is *the* pre-monsoon definition is still an operator decision (V3-D3). The code labels it "RECOMMENDED CANDIDATE".

### B.3 H3 — Daily rainfall aggregation: verified
- **Method.** An independent classifier works on minute offsets inside each (D-1 08:30, D 08:30] rain-day. It reads the hash-verified v2 MPS export (21/21 partitions and the quarantine match the v2 manifest).
- **Result.** Compared with v3's 21 daily partitions plus the exclusion manifest: **1,121,941 station-days, 0 mismatches.** Decision, daily value, reading count and the full `raw_file#page_row` list all agree. There are no duplicate station rain-days, and no Telemetric row is in a daily partition.

**Reconciliation, with each unit kept separate:**

| Unit | Count |
|---|---:|
| Raw MPS observation rows (pilot states, including identical copies and quarantined rows) | 2,707,360 |
| Identical copies collapsed in v2 (all Telemetric) | 117 |
| Quarantined conflict rows (4 groups, all **Telemetric** NCA; outside Manual scope) | 8 |
| Unique accepted timestamps in v2: Manual / Telemetric | **1,623,057** / 1,084,178 |
| Manual readings in Tier A / Tier B / excluded station-days | 1,108,055 / 384,448 / 130,554 (sum **1,623,057**) |
| **Station-days:** Tier A / Tier B / excluded | **1,048,104 / 48,056 / 25,781** (sum 1,121,941) |
| Tier A verified-zero station-days | 903,681 |

**Exclusions by reason (station-days), all reproduced:**

| Reason | Station-days |
|---|---:|
| Conflicting dual report | **4,307** |
| Incomplete 3-hourly | 9,465 |
| Other sub-daily combination | 5,424 |
| Hourly regime | 2,830 |
| Adjacent to a sub-daily day | 2,261 |
| Non-standard single time | 882 |
| 3-hourly plus an extra report | 612 |

- **4,307 versus 4,264.** The handoff's 4,307 and the register's 4,264 are both correct for different scopes. 4,307 = RJ SW stations filed under Rajasthan 4,264 + RJ SW stations filed under MP 12 + CWC 31.

**Tier A checks:**
- **Single morning reports.** 08:00 or 08:30, with nothing else in the rain-day.
- **Identical 08:00 + 08:30 pairs** are collapsed, never summed: 58,589 RJ SW and 1,362 others.
- **Station identity** is (state, agency, station).
- **Missing days** are absent rows, never zero. `missing_days_no_reading` is reported per station-window.
- **Raw spot check.** 5 RJ SW conflicting pairs (seed 20261210) were checked against `data/raw/rainfall/collection/<raw_file>` row `page_row`. Station, agency, MPS, mm and time all match, and the values genuinely differ: 32 vs 6, 11 vs 1, 6 vs 0, 4 vs 0, 5 vs 4. Exclusion without choosing a value is correct.

**Tier B checks:**
- **Structure.**
  - All 48,056 days have exactly the eight slots 11:30, 14:30, 17:30, 20:30, 23:30 (D-1) and 02:30, 05:30, 08:30 (D).
  - These tile (D-1 08:30, D 08:30] in non-overlapping 3-hour steps. No slot belongs to two rain-days, because the day assignment is unique.
  - All are CWC: MP 32,382; OD 8,460; RJ 7,214. All are in mm.
  - Five raw pages match exactly, for example CW1WEI000061 2024-08-15: 0, 0, 0, 12.6, 16.8, 0, 0, 0 → 29.4.
- **Interval, not cumulative.** On 15,808 wet Tier B days:
  - only 17% are non-decreasing;
  - 79% contain a drop larger than 1 mm;
  - the 08:30 value equals the sum of the other seven on only 138 days (0.9%).
- `primary_eligible = False` on all 48,056 days.

**Boundary checks:**
- No accepted rain-day in any window contains a reading after 08:30 on 31 March T-1.
- No accepted first-day-of-window rain-day contains a reading from before the window.

**F5 (documentation).** `manifest.json` and `rain_v3_summary.json` place `EXCLUDED_TELEMETRIC_ROWS: 1,084,178` (rows) inside `decisions_station_days` (station-days). The handoff table labels it correctly as rows. Consumers must not add it to station-day totals.

### B.4 H5 — Stale approval test: corrected, with a weakness
- **Approval assertion.** `test_recorded_live_approval_is_preserved` asserts `approved: true`, `approved_on 2026-12-04T05:38:42+00:00` and a non-empty `approved_by`.
  - This matches `config/rainfall_four_state_queue.json`, which was last modified 2026-12-06 15:57 and not touched by v3.
  - The approval record was not altered.
- **F4 (test isolation).** `test_cli_refuses_without_approval_and_sends_nothing` passes `--queue <sandbox>` but **not `--config`**.
  - The CLI therefore resolves the real `config/rainfall.json`, which points at the **real** `data/checkpoints/rainfall.sqlite` and `logs/rainfall_collection`.
  - Today the approval guard returns before any of these is touched. If the guard ever regressed, `cmd_run` would take the real lock, write a real log file, and call `Checkpoint.start_run()` on the live checkpoint before the patched transport fails. The size/mtime assertion would detect this only after the write.
  - Exit code 2 is shared by `NOT_APPROVED` and `CONFIG ERROR`, and the test does not assert the `REFUSED` message.
  - **Fix (implementation session):** pass a sandbox `--config` whose `checkpoint_path` and `log_dir` lie in the sandbox, and assert the refusal text.

---

## C. Verified counts and integrity

| Check | Result |
|---|---|
| `offline_followup` tests | **103 OK** |
| `level2_rainfall` tests | **25 OK** |
| `level3_evapotranspiration` tests | **28 OK** |
| `test_step3_v3_corrections` + `test_rainfall_collector` | OK |
| `tools/verify_m0.py` | `RESULT: FAIL`. The **only** failing check is the historical M0 "no collected data, checkpoints or model artifacts", which is expected since collection began. This is not a functional regression. |
| Writes by the tests | None observed. The CLI test wrote only to its temp sandbox. |
| Reconciled GWL partitions vs Dec 9 manifest | 35/35 SHA-256; 28,207,703 rows |
| v3 GWL manifest: inputs / output | 35/35 / `gwl_station_window_eligibility_v3.csv.gz` `18666561…2007` match (66,231 rows) |
| v2 MPS export → v3 inputs | 21/21 partitions plus quarantine match the v2 manifest. v3 `input_sha256` 23/23 match. |
| v3 rainfall outputs | 21/21 partitions match `manifest.json`. Files on disk equal manifest entries. No `.part` or `__building__` leftovers. |
| Quarantine preserved | `mps_conflict_quarantine_v2_preserved.csv.gz` is byte-identical to the v2 file |
| Rainfall export v2 (35 files) | 35/35 SHA-256 match |
| Step 2 v2 | 5/5 outputs and 7/7 inputs match `step2_v2_summary.json`. 2,183 `training_eligibility = YES`, all `BLOCK`, `LGD_BLOCK`, `polygon_vintage = 2017`. |
| `rainfall.sqlite` / `-wal` | `fb1a41c8…4740` (136,527,872 B, 09:14:33) / `959b59d4…6613` (4,140,632 B, 09:15:24): **equal to the v3 §7 baseline** |
| Scratch copy of db + WAL | `integrity_check` ok; journal `wal`; COMPLETE records **57,565,887**; windows COMPLETE 74,153, SPLIT 72,705, REVIEW_REQUIRED 55, CONFIRMED_EMPTY 807 |
| `groundwater.sqlite` | `c78020b2…9b2e` (09:52:20), no WAL. Scratch copy `quick_check` ok. |
| Run 477 | Unchanged: RUNNING, `ended_utc` NULL; IN_PROGRESS 1, RETRY_PENDING 556, REVIEW_REQUIRED 4, VERIFIED_COMPLETE 24,311. Lock PID 16052; no collector process is running (only `headroom` MCP helpers). |
| v1/v2 Step 3 audit and processed folders, `config/` | No file modified after 14:00. The newest v2 export file is 14:26, before the v3 run (15:00–15:31). |
| Collectors | No collector source modified on 2026-12-10. The newest are `m3_*` (Dec 9). `rainfall_coverage.py` (13:20) is from the v2 era, not a collector entry point. |
| `rainfall.sqlite-shm` | 13:46:09 (benign wal-index update from v2 `mode=ro` reads). Not changed by v3. |

The WAL was never deleted, moved or checkpointed. The scratch copies were taken with no writer active and removed afterwards.

---

## D. Scientific restrictions: verified semantics versus empirical assumptions

| Item | Verified from source or data | Empirical or undocumented assumption |
|---|---|---|
| GGZ / HGZ | Unit m. Descriptions "GPRS-Water Level" and "MANUAL-Water Level". | **Sign and datum.** Negative GGZ = depth below ground is consistent with seasonality (75.9% of station-years, against 80.6% for HGZ, from the v2 verification), but undocumented. |
| MS4 | MS4 + GGZ is exactly constant at 390 stations | Physical meaning of "AMSL4" and of C |
| MSL | 99.7% negative despite "AMSL" | Datum unknown, so excluded |
| Odisha 93 reversed stations | All positive; 226,511 readings; Odisha GW Telemetric | Depth-like seasonality (76.6% of 124 station-years) does not justify flipping without a source definition |
| Rainfall MPS | Every sampled raw record: unit mm, "MANUAL-Rainfall - SRG (Standard Rain Gauge)" | **Accumulation period is not stated** |
| Time base | No offset in `dataTime`. CWC slots 02:30 … 23:30 equal the WMO synoptic hours 21, 00, … 18 UTC in IST. | IST is strongly supported for rainfall but undocumented. For GWL it is unknown (it matters only on the cutoff day). |
| Tier A (24 h ending about 08:30) | Single morning reports. For CWC, wet 08:30-only days have a median 0.88× the Tier B daily sums at the same station and month (IQR 0.62–1.23; 391 station-months). A 3-hour interval would give far less. | 24-hour semantics are **PROVISIONAL**. RJ SW 08:00 reports are labelled with the 08:30-ending day (a 30-minute convention shift). |
| Tier B (sum of 8 × 3 h) | Interval structure (§B.3) | **EMPIRICAL.** No CWC document confirms it. |
| RJ SW dual reports | Raw pages confirm genuinely different values | Cause unknown, so excluded |
| Seasonal definition | Year-aware and correct | April–May T-2 as pre-monsoon is a **recommended candidate** (V3-D3) |
| 90% completeness | Reproduced at 80/90/95% | **Provisional** (V3-D5) |

### New restrictions found by this verification
- **F1: rainfall stations are attributed by query state, not location.**
  - India-WRIS returned 9 Manual stations whose coordinates lie outside the state they are filed under:
    - 2 MP SW stations filed under Odisha: `026MP31Rjngr` at 24.89 N, 79.93 E and `110MP41Krnja` at 22.46 N, 80.52 E. Both are in MP.
    - 4 RJ SW stations filed under MP. Three are clearly in Rajasthan; RJBLR0675 is at 25.46 N, 75.28 E (Bhilwara).
    - 4 Maharashtra SW stations at 19.7–20.4 N.
  - **Odisha's single 2025 Tier A ≥ 90% station is `026MP31Rjngr`, which is in MP. Odisha 2025 in-state Tier A coverage is therefore 0.**
  - MP's 49 includes 2–3 Rajasthan-sited stations.
  - Step 4 must assign rainfall stations to units **by coordinates**, never by partition state.
- **F2: the 627 RJ conflicts are in the partitions.**
  - Each quarantined key also has a partition row carrying the alternative value, with `quality_flags = CONFLICT_FLAGGED` and `reconciliation_status = MAIN_VERIFIED`. These 627 rows are the only flagged rows in the MP, OD and RJ partitions.
  - v3 does not read `quality_flags`. Its contract statement that the conflicts "stay outside the partitions" is inaccurate.
  - **No effect on 2022–2025:** all 627 are dated 2025-12-31..2026-03-31, after the last H12 window.
  - Step 4 must exclude `quality_flags = CONFLICT_FLAGGED` explicitly, so that the exclusion survives any future target year.
- **F3: groundwater coordinate defects.**
  - 292 pilot-state GWL stations are at (0, 0). Most are Rajasthan GW: 728 Manual and 279 Telemetric windows, including **636 RJ two-reading windows**.
  - 11 Odisha GW stations have latitude and longitude swapped.
  - 5 stations lie in other states.
  - 1 station has latitude = longitude.
  - 16 primary-eligible windows are affected.
  - These stations cannot be spatially joined. Step 4 must abstain on them and must not silently swap or impute coordinates.
- **Mixed series.** 1,294 station-windows combine GGZ and HGZ under one station key. This causes no count inflation, but Step 4 should keep the datatype on each reading.

---

## E. State-wise and year-wise environmental readiness (station counts, not BLOCK eligibility)

| State | T | GWL primary ≥ 4, sign-restricted: Manual / Telemetric | RJ ≥ 2 Manual variant | Rainfall Tier A ≥ 90%: **located in state** (reported) | Tier A+B ≥ 90% located | Eligible label rows (Step 2 v2) |
|---|---|---|---:|---|---:|---:|
| MP | 2022 | 19 / 0 | — | 141 (144) | 141 | 248 |
| MP | 2023 | 2 / 50 | — | 128 (131) | 129 | 248 |
| MP | 2024 | 935 / 311 | — | 56 (59) | 68 | 249 |
| MP | 2025 | 0 / 975 | — | 47 (49) | 92 | 249 |
| OD | 2022 | 264 / 190 | — | 35 (37) | 35 | 209 |
| OD | 2023 | 296 / 203 | — | 15 (16) | 15 | 209 |
| OD | 2024 | 878 / 403 | — | 16 (17) | 16 | 209 |
| OD | 2025 | 333 / 586 | — | **0 (1)** | 9 | 209 |
| RJ | 2022 | 20 / 36 | 5,040 | 327 | 327 | 89 |
| RJ | 2023 | 53 / 101 | 4,898 | 331 | 331 | 87 |
| RJ | 2024 | 437 / 100 | 5,401 | 327 | 327 | 89 |
| RJ | 2025 | 389 / 170 | 5,263 | 231 | 239 | 88 |

"Located" means inside the filing state's bounding box; it is an upper bound. One RJ station inside the MP/RJ box overlap may still be counted for MP.

**Interpretation.** These are station counts. BLOCK coverage is **UNKNOWN** until Step 4 joins located stations to the 2017 BLOCK polygons.
- **Rajasthan.**
  - Rainfall is dense in every year.
  - Primary GWL is thin for 2022–2023: 20 and 53 Manual stations. The approved ≥ 2 variant would change this by two orders of magnitude.
  - About 636 RJ ≥ 2 windows have (0, 0) coordinates.
- **Madhya Pradesh.** No year has both inputs dense: GWL is sparse for 2022–2023 and rainfall is sparse for 2024–2025, with about 47–56 stations for about 249 blocks.
- **Odisha.**
  - GWL is good.
  - Rainfall is sparse for 2023–2024 (15–16 stations for 209 blocks) and **absent for 2025** under the primary Tier A rule. Only 9 Tier B CWC stations exist then, and Tier B is not primary.
  - The Odisha labels contain 0 Critical and 0 Over-Exploited rows (v2 verification).

### Feasibility of the primary GWL+RF model
The 90% Tier A rule yields usable rainfall for Rajasthan (all years) and MP 2022–2023 only. Under the primary model most Odisha blocks, and MP blocks for 2024–2025, are likely to **abstain** for rainfall reasons. The threshold must not be relaxed to fix this. 80% versus 90% changes little anyway: located 2025 counts at 80% are MP 49, OD 0, RJ 259.

**Recommendation.** A **separately approved GWL-only sensitivity** variant would be scientifically useful:
- GWL coverage is far denser than rainfall exactly where rainfall fails (OD, MP 2024–2025).
- It would show how much abstention comes from the rainfall gate.
- Its outputs must be reported separately from the primary GWL+RF model.

It was **not started**.

---

## F. Operator decision register: recommendations (not approvals)

| ID | Recommendation | Consequence | Needed before Step 4 dataset construction? |
|---|---|---|---|
| **V3-D1** GGZ sign | Approve GGZ < 0 as depth, labelled `SIGN_CONVENTION_EMPIRICAL`, only for `ALL_EXPECTED` or `MIXED_GE90` stations (`sign_class_restricted_primary`). Seek a CGWB or India-WRIS field definition. | Small loss (2025 RJ telemetric 171 → 170, MP 980 → 975, OD 598 → 586). Without it, there is no telemetric GWL at all. | **Yes** |
| **V3-D2** Odisha 93 reversed | Keep them excluded from primary. Defer any sign-flipped variant until documented. | None for primary | No (can be deferred) |
| **V3-D3** Pre-monsoon | Approve April–May T-2 plus October–December T-2, pre before post; June T-2 as a flag only; March T-1 as a recession reading only. | Verified counts in §B.2 | **Yes** |
| **V3-D4** ≥ 4 vs ≥ 2 | Keep ≥ 4 as primary. Approve the ≥ 2 same-cycle Manual variant as separately reported, limited to pre, post and fluctuation features. | Main lever for RJ 2022–2023 | No for starting. Strongly recommended for a useful RJ result. |
| **V3-D5** Rainfall completeness | Approve ≥ 90% as primary (provisional), with 80% and 95% as sensitivity. Never zero-fill. | OD 2025 has no primary rainfall; MP 2024–2025 sparse | **Yes** |
| **V3-D6** Aggregation | Approve Tier A as primary daily totals, labelled PROVISIONAL. Keep Tier B as sensitivity only until a CWC document confirms the interval semantics. | Tier B would add MP 2025 (+45 located) and OD 2025 (+9), not in primary | **Yes** (the Tier A part) |
| **V3-D7** Run 477 | Pin `reconciled_five_state_v1_20261209_v1` and never resume during Step 4 (mandatory). Abandoning versus later offline re-export (Option C) can be decided later. | None if pinned | Pin: **yes**. Abandon: no. |
| **V3-D8** Git snapshot and backup | (a) Local snapshot branch of code, config and docs; (b) an external backup using the SQLite online-backup API or `VACUUM INTO`, validated with row counts and `integrity_check`. Never copy the main file without its WAL. | Protects 6,842 WAL-only Kerala records and all code. C: has 1.9 GB free and all drives are one disk. | Not scientifically blocking. **Strongly recommended before Step 4.** |

---

## G. Step 4 readiness — **CONDITIONALLY READY**

| # | Question | Answer |
|---|---|---|
| 1 | Is the Step 3 v3 code correct? | Yes for H1, H2 and H3: all outputs were reproduced exactly. H5 is correct but leaves an isolation weakness (F4). |
| 2 | Are the feature definitions justified? | Sufficiently for a pilot, **only** with the labels EMPIRICAL (GGZ sign, Tier B) and PROVISIONAL (Tier A, 90%) carried into Step 4 outputs |
| 3 | Operational or retrospective claims? | **Retrospective research only.** Environmental data were collected in December 2026, not as available at each cutoff C(T). There are no as-of snapshots, so source revisions and late arrivals are unknown. Label posting dates are upper bounds. No operational-forecast claim is supported. |
| 4 | Adequate coverage | See §E. RJ is best, MP is split by input, OD is weakest (no 2025 primary rainfall). |
| 5 | Restricted inputs | MS4, MSL, ET, NWDP, Tier B (primary), Telemetric MPS, the Odisha 93, mixed-unstable stations, the 627 `CONFLICT_FLAGGED` rows, coordinate-defective stations (F3) and out-of-state rainfall stations (F1) |
| 6 | Mandatory operator decisions | V3-D1, V3-D3, V3-D5, V3-D6 (Tier A), and the V3-D7 pin |
| 7 | Step 2 publication evidence ready? | Yes. Hashes are verified and the 2,183 eligible rows are BLOCK, LGD and vintage 2017. The CONDITIONAL PASS conditions of the v2 verification still apply. |
| 8 | 2017 polygon restriction preserved? | Yes, on every eligible row. It must be carried on every Step 4 row. |
| 9 | Can a versioned, abstention-aware Step 4 dataset be authorized? | **Yes, conditionally:** after the decisions in row 6, and with conditions C1–C7 (§H) built into Step 4 and checked by a fresh verifier. **Training remains blocked** until the Step 4 class-support and abstention report is reviewed. |

No BLOCK-level H12 examples exist, and no accuracy or training-readiness claim is made.

---

## H. Required next actions

### Implementation fixes (small; no v3 data rebuild needed)
1. **F4:** give `test_cli_refuses_without_approval_and_sends_nothing` a sandbox `--config` (sandbox `checkpoint_path` and `log_dir`) and assert the `REFUSED` message.
2. **F5:** relabel `EXCLUDED_TELEMETRIC_ROWS` outside `decisions_station_days`, in a new version or an addendum. Do not edit the published files.
3. **Documentation addendum** (new file; do not edit published reports):
   - Odisha 2025 Tier A ≥ 90% = **0** in-state (F1).
   - The 627 conflicts are present as `CONFLICT_FLAGGED` partition rows (F2).

### Step 4 build conditions
- **C1** Assign GWL and rainfall stations to BLOCKs by validated coordinates. Abstain on (0, 0), swapped, out-of-state and lat = lon stations. Never use the partition state for this.
- **C2** Exclude `quality_flags = CONFLICT_FLAGGED`.
- **C3** Enforce the v3 contract through `check_feature_codes()`, not the legacy M8 registry.
- **C4** Rainfall: Manual Tier A only, `primary_eligible = True`, never zero-filled.
- **C5** Pin the inputs:
  - `reconciled_five_state_v1_20261209_v1`
  - `step3_gwl_eligibility_v3_20261210`
  - `step3_mps_daily_v3_20261210`
  - `step2_v2_20261210`
- **C6** Carry EMPIRICAL and PROVISIONAL status labels and `polygon_vintage = 2017` on every row.
- **C7** Report BLOCK-level abstention by state, year, mode and class before any training.

### Scientific approvals (operator)
- V3-D1, D3, D5, D6 (Tier A) and the D7 pin are mandatory.
- D4, the ≥ 2 variant, is recommended.
- D8, backup, is recommended before Step 4.
- A GWL-only sensitivity, if wanted, must be approved separately.

### Independent verification
A fresh session must verify the Step 4 dataset build, including C1–C7, before training is considered.

---

## 2. Files created
| Path | Purpose |
|---|---|
| `docs/milestone_reports/AQUAVIZ_STEP3_V3_INDEPENDENT_VERIFICATION.md` | This report (the only repository write) |

Working scripts and results stayed outside the repository, in the session scratchpad `C:\Users\Jaswanth\AppData\Local\Temp\claude\s\702345031228\scratchpad\`: `vgwl.py`, `vrain.py`, `vsrc.py`, `ckq.py`, `vgwl_summary.json`, `vrain_summary.json`.

## 3. Files modified
None.

## 4. Files removed
None in the repository. The scratch checkpoint copies in the scratchpad were deleted.

## 5. Commands executed (key)
```text
vgwl.py (independent stream, 28,207,703 rows)           -> exit 0; MS4 394/390/3/1; 66,231 windows, 0 mismatches
vrain.py (independent classifier)                        -> exit 0; 1,121,941 station-days, 0 mismatches; coverage 72/72 cells match
vsrc.py + sha256sum                                      -> all manifests match (§C)
sqlite3 on scratch copies of rainfall db+wal, groundwater -> integrity ok; COMPLETE 57,565,887; run 477 unchanged
python -B -m unittest discover -s offline_followup/tests -t .            -> 103 OK
python -B -m unittest discover -s level2_rainfall/tests -t .             -> 25 OK
python -B -m unittest discover -s level3_evapotranspiration/tests -t .   -> 28 OK
python -B tools/verify_m0.py                                             -> RESULT: FAIL (only: historical "no collected data")
```
Not done: no collector or API call, no checkpoint write, no commit, no package installation, no Step 4, no training.

## 6. Tests performed and actual results
See §C. All functional suites pass. The M0 failure is the expected historical check.

## 7. Blockers
- The operator decisions V3-D1, D3, D5 and D6, and the D7 pin, block the Step 4 build.
- Class support and abstention block training.

## 8. Pending tasks
- Implementation session: F4, F5 and the addendum.
- Operator: the decisions in §F.

## 9. Next recommended action
- The operator decides V3-D1, D3, D5, D6 and D7 (pin), and preferably D4 and D8.
- The operator then authorizes a Step 4 implementation session under C1–C7.

## 10. Changes requiring independent review
- The F4 and F5 fixes, once made.
- The Step 4 dataset build.
