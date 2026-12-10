# Step 4 — Operator decision register (H12 dataset construction)

- **Release:** `step4_h12_20261210`
- **Date:** 2026-12-10 IST
- **Status:** **PENDING OPERATOR DECISIONS. Nothing in this register is approved.**
- **Machine-readable record:** `config/step4_h12_operator_decisions.json`.
  - Every decision there is `PENDING`.
  - The feature build (`python -B -m offline_followup.step4_h12_dataset build`) reads that file. It refuses unless every decision marked *mandatory for build* is `APPROVED`, with the option the code implements, `approved_by`, and an ISO-8601 `approved_on`.
  - Only the operator edits that file.
- **Relation to earlier registers:**
  - It carries forward V3-D1…D8 from `AQUAVIZ_STEP3_V3_DECISION_REGISTER.md` (unchanged; kept as written).
  - It adds the Step 4 decisions S4-D1…D4.

## How to read the impact column
Impacts come from the **dry run** in `data/audit/step4_h12_20261210/`:
- The dry run applies the *recommended* options to the verified inputs and counts BLOCK-year candidates. It builds no feature values.
- "Joint" means label + geography + GWL + rainfall eligible.
- Under the recommended options the primary GWL+RF design yields **233 joint BLOCK-years**: 2022: 35, 2023: 46, 2024: 100, 2025: 52.
- These come from 2,183 label- and geography-eligible rows.

## Decision matrix

| ID | Decision | Recommended option (code value) | Step 4 impact (dry run) | Mandatory for build |
|---|---|---|---|---|
| **V3-D1** | Negative GGZ sign policy | Treat GGZ < 0 as depth below ground, labelled `SIGN_CONVENTION_EMPIRICAL`. Use only stations classed `ALL_EXPECTED` or `MIXED_GE90` (`GGZ_NEGATIVE_AS_DEPTH_SIGN_CLASS_RESTRICTED`). | The sign restriction removes 2 GWL-eligible block-years (MP 2025, OD 2025). Rejecting GGZ removes all telemetric GWL: joint falls **233 → 143** (manual-only). | **Yes** |
| **V3-D2** | 93 Odisha reversed-sign stations | Keep them excluded from primary (`EXCLUDE_FROM_PRIMARY`). | None for primary. Odisha joint rows are rainfall-limited, not GWL-limited. | No (default = exclude) |
| **V3-D3** | Pre-monsoon definition | April–May T-2 and October–December T-2, pre before post. June T-2 is a flag only. March T-1 is a recession reading only (`PRE_APR_MAY_T2_POST_OCT_DEC_T2_PRE_BEFORE_POST`). | Built into every GWL count. The four-reading seasonal gate is the largest GWL abstention reason (e.g. MP 2022: 237 of 248 blocks). | **Yes** |
| **V3-D4** | Four-reading primary vs two-reading Manual variant | Keep ≥ 4 primary. Report ≥ 2 same-cycle Manual separately (`GE4_PRIMARY_PLUS_SEPARATE_GE2_MANUAL_VARIANT`). | Variant joint: **367** vs 233. RJ 2022: 79 vs 21; RJ 2023: 78 vs 36. Critical 23 vs 12; Over-Exploited 228 vs 126. | No (default = ≥ 4 only) |
| **V3-D5** | Rainfall completeness | ≥ 90% Tier A primary (provisional); 80% and 95% as sensitivity; never zero-fill (`TIER_A_GE90_PRIMARY_80_95_SENSITIVITY_NEVER_ZERO_FILL`). | Joint at 80 / 90 / 95%: **246 / 233 / 213**. | **Yes** |
| **V3-D6** | Rainfall aggregation tiers | Tier A primary; Tier B sensitivity only (`TIER_A_PRIMARY_TIER_B_SENSITIVITY_ONLY`). | Tier A+B at 90% would give 264 joint, adding 24 in 2025 (OD 2025: 0 → 5). Tier B stays out of primary. | **Yes** |
| **V3-D7** | Run 477 / export pin | Pin `reconciled_five_state_v1_20261209_v1`. Never resume run 477 during Step 4. | None. The pin is hash-checked: 21 pilot partitions against the export manifest. | **Yes** |
| **V3-D8** | Git snapshot and external backup | Local snapshot branch (code, config, docs). External backup with the SQLite online-backup API or `VACUUM INTO`, validated with row counts and `integrity_check`. Never copy the main file without its WAL. | No data change. Protects the 6,842 WAL-only Kerala records and all code. | No, but **strongly recommended before the build** |
| **S4-D1** | Apply evidence-supported coordinate corrections | **Do not apply; keep quarantined** (`DO_NOT_APPLY_KEEP_QUARANTINED`). Optionally approve HIGH-confidence corrections later as a separately reported sensitivity. | Proposed only: 6 rainfall cross-state relocations (all HIGH), 1 GWL relocation (MEDIUM), 15 GWL lat/lon swaps (10 HIGH, 5 MEDIUM). Applying them would add 1–4 qualifying rainfall stations per MP/RJ year and 0 in Odisha. | No (default = not applied) |
| **S4-D2** | Station-to-BLOCK matching | Strict point-in-polygon in the 2017 BLOCK layer (`STRICT_POINT_IN_2017_BLOCK_POLYGON`). No buffers, nearest-station or district averages. | All 21,738 located GWL and 823 located rainfall stations fall in exactly one block. 14 GWL and 4 rainfall stations lie 0–2 km outside their state polygon and match no block. | **Yes** |
| **S4-D3** | BLOCK aggregation and features (dictionary v1) | Separate Manual and Telemetric feature groups. Station medians are aggregated by the median across stations. Rainfall uses rates over accepted days. Missing stays missing (`PER_MODE_STATION_MEDIAN_FEATURES_V1`). | Defines the 16 feature columns in `h12_feature_dictionary.csv`. Values are computed only after approval. | **Yes** |
| **S4-D4** | Separate GWL-only sensitivity dataset | Authorize as a **separately reported** sensitivity (`AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY`). Never pool it with the primary GWL+RF dataset. | GWL-eligible BLOCK-years: **1,165** (2022: 146, 2023: 180, 2024: 477, 2025: 362). Odisha gains most (2025: 169 vs 0 joint). | No (default = not authorized) |

## Conservative restricted research design (recommended)
1. **Primary model:** GWL + Manual Tier A rainfall, ≥ 90% completeness, the ≥ 4 same-cycle GWL gate, sign-restricted GGZ/HGZ, strict polygon matching, and no corrected coordinates.
2. **Reported separately, never pooled:**
   - the ≥ 2 Manual variant (V3-D4);
   - 80% and 95% rainfall thresholds;
   - Tier A+B;
   - the GWL-only dataset (S4-D4, if authorized).
3. **Retrospective research only.**
   - The environmental data were collected in December 2026. No claim is made that these forecasts could have been made operationally in earlier years.
4. **Training stays blocked** until the Step 4 class-support and abstention report has been independently verified and explicitly accepted. Class support is very thin (see `AQUAVIZ_STEP4_H12_FEASIBILITY_AND_CLASS_SUPPORT.md`).

## Already fixed by evidence (no operator choice)
- MS4 and MSL are excluded from every feature. `check_feature_codes()` is enforced, and the predictor-name guard refuses `ms4`/`msl`.
- All 627 `CONFLICT_FLAGGED` rows are excluded for every date.
- Stations at (0,0), with lat = lon, or out of range are never matched. Neither are swapped, out-of-state or evidence-conflicting stations.
- The API query state is never used as location evidence. India-WRIS echoes the queried state and district, and matched several stations through tehsil-name homonyms.
- Manual and Telemetric are kept separate. ET and NWDP are not used.
