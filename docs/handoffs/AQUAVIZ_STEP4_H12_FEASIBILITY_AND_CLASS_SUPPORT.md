# Step 4 — H12 BLOCK-level attrition, class support and training/test feasibility

- **Release:** `step4_h12_20261210` (`data/audit/step4_h12_20261210/`)
- **Date:** 2026-12-10 IST
- **Status:** **DRY RUN under the RECOMMENDED, NOT APPROVED, policy.**
  - These are BLOCK-year eligibility counts. No feature value was computed and no training dataset exists.
  - The counts become the primary design only if the operator approves V3-D1, D3, D5, D6, D7 and S4-D2, D3 exactly as recommended.
  - See `AQUAVIZ_STEP4_OPERATOR_DECISION_REGISTER.md`.
- **Unit counted:** one candidate = one (verified LGD BLOCK, target year T) label row of Step 2 v2.
  - Stations are never counted as BLOCKs.
  - A BLOCK is GWL- or rainfall-eligible only through stations whose validated coordinates lie inside its 2017 polygon.
- **All results are retrospective.** The environmental data were collected in December 2026 and assembled for past cutoffs. They do not show that these forecasts could have been made operationally in those years.

## Contents
- [1. Policy applied in the dry run](#1-policy-applied-in-the-dry-run)
- [2. Attrition by state and target year](#2-attrition-by-state-and-target-year)
- [3. Exact abstention reasons](#3-exact-abstention-reasons)
- [4. Four-class distribution after eligibility](#4-four-class-distribution-after-eligibility)
- [5. Chronological H12 populations](#5-chronological-h12-populations)
- [6. Sensitivity variants (separate; never pooled)](#6-sensitivity-variants-separate-never-pooled)
- [7. Feasibility conclusion](#7-feasibility-conclusion)

## 1. Policy applied in the dry run
| Input | Rule |
|---|---|
| Label | Step 2 v2 verified four-class label: no label-conflict, urban or not-verified reason |
| Geography | LGD_BLOCK identity with a 2017 Bharat Maps polygon and no `BOUNDARY_NOT_VINTAGE_VERIFIED`. Reproduces Step 2 `training_eligibility` exactly (asserted per row). |
| GWL | GGZ/HGZ strict depth only. `CONFLICT_FLAGGED` rows excluded. Sign-restricted stations (`ALL_EXPECTED` or `MIXED_GE90`). ≥ 4 readings in 1 Apr T-2..31 Mar T-1 with an Apr–May T-2 reading before an Oct–Dec T-2 reading. Manual and Telemetric counted separately; a BLOCK is GWL-eligible if ≥ 1 station in either mode passes. |
| Rainfall | Manual Tier A only, ≥ 90% accepted days (329 of 365, or 330 of 366). Missing days never zero. Tier B is reported separately. |
| Location | Validated coordinates inside exactly one 2017 BLOCK polygon of the located state. Never the API query state. |

## 2. Attrition by state and target year
| State | T | Original | Valid label | Valid geography | GWL (Manual / Telemetric) | Rainfall | **Joint** | Joint blocks / districts | Abstentions after geography |
|---|---|---:|---:|---:|---|---:|---:|---|---:|
| MP | 2022 | 317 | 313 | 248 | 10 (10 / 0) | 96 | **7** | 7 / 1 | 241 |
| MP | 2023 | 317 | 313 | 248 | 17 (1 / 16) | 90 | **8** | 8 / 7 | 240 |
| MP | 2024 | 318 | 313 | 249 | 222 (213 / 117) | 38 | **33** | 33 / 27 | 216 |
| MP | 2025 | 340 | 311 | 249 | 131 (0 / 131) | 33 | **15** | 15 / 10 | 234 |
| OD | 2022 | 314 | 308 | 209 | 112 (90 / 77) | 20 | **7** | 7 / 7 | 202 |
| OD | 2023 | 314 | 308 | 209 | 125 (102 / 80) | 8 | **2** | 2 / 2 | 207 |
| OD | 2024 | 314 | 308 | 209 | 193 (144 / 142) | 9 | **9** | 9 / 9 | 200 |
| OD | 2025 | 314 | 308 | 209 | 169 (54 / 163) | 0 | **0** | 0 / 0 | 209 |
| RJ | 2022 | 302 | 292 | 89 | 24 (8 / 16) | 79 | **21** | 21 / 10 | 68 |
| RJ | 2023 | 298 | 288 | 87 | 38 (16 / 24) | 78 | **36** | 36 / 16 | 51 |
| RJ | 2024 | 302 | 292 | 89 | 62 (50 / 26) | 79 | **58** | 58 / 17 | 31 |
| RJ | 2025 | 307 | 289 | 88 | 62 (45 / 30) | 49 | **37** | 37 / 13 | 51 |
| **All** | | 3,757 | 3,643 | 2,183 | 1,165 | 579 | **233** | 130 blocks / 62 districts | 1,950 |

**Notes on the counts:**
- The GWL and Rainfall columns are counted independently; Joint needs both.
- Manual and Telemetric overlap where a block has both.
- Geography-valid rows cover 547 distinct BLOCKs in 98 districts. The joint rows cover **130 distinct BLOCKs in 62 districts**.

## 3. Exact abstention reasons
Per-row reasons are in `h12_candidate_abstention_manifest_DRY_RUN.csv`, in two columns:
- `scenario_all_abstention_reasons`: every reason that applies;
- `scenario_primary_abstention_reason`: the first in the order GWL, then rainfall.

The counts below cover every reason among geography-valid rows that abstain. A block can carry one GWL and one rainfall reason.

| State | T | GWL: no valid station | GWL: fails ≥ 4 / seasonal gate | GWL: fails sign rule | RF: no valid Manual station | RF: Tier B days only | RF: Tier A < 90% |
|---|---|---:|---:|---:|---:|---:|---:|
| MP | 2022 | 1 | 237 | 0 | 97 | 0 | 55 |
| MP | 2023 | 7 | 224 | 0 | 110 | 0 | 48 |
| MP | 2024 | 8 | 19 | 0 | 165 | 0 | 46 |
| MP | 2025 | 17 | 100 | 1 | 173 | 1 | 42 |
| OD | 2022 | 11 | 86 | 0 | 175 | 0 | 14 |
| OD | 2023 | 2 | 82 | 0 | 181 | 0 | 20 |
| OD | 2024 | 1 | 15 | 0 | 199 | 0 | 1 |
| OD | 2025 | 1 | 38 | 1 | 199 | 0 | 10 |
| RJ | 2022 | 0 | 65 | 0 | 10 | 0 | 0 |
| RJ | 2023 | 0 | 49 | 0 | 9 | 0 | 0 |
| RJ | 2024 | 0 | 27 | 0 | 10 | 0 | 0 |
| RJ | 2025 | 0 | 26 | 0 | 10 | 0 | 29 |

**Label and geography attrition before environmental matching (label/geography tokens):**
- **Rajasthan:** `BOUNDARY_NOT_VINTAGE_VERIFIED` removes 201–203 rows per year. This is the dominant Rajasthan loss.
- **Madhya Pradesh:** the same reason removes 62–65 rows per year.
- **Odisha:** it removes 99 rows per year.
- **Label reasons** (`CONFLICT_OR_BLOCKED`, `URBAN_UNIT_EXCLUDED_FROM_BLOCK_PILOT`, `LABEL_NOT_VERIFIED_FOUR_CLASS` including Saline) remove 4–29 rows per state-year (MP 4–29, OD 6, RJ 10–18).

**Focus points:**
- **Odisha rainfall scarcity.**
  - Rainfall, not groundwater, limits Odisha. 112–193 blocks per year are GWL-eligible, but only 0–20 are rainfall-eligible.
  - **Odisha 2025 has 0 qualifying Tier A stations after geographic QA.** The single station v3 reported (`026MP31Rjngr`) is in Madhya Pradesh. It is quarantined from Odisha and not relocated (S4-D1). Odisha 2025 therefore has **0 joint candidates**.
- **Rajasthan early-year groundwater scarcity.**
  - GWL-eligible blocks: 24 (2022) and 38 (2023), of 89 and 87.
  - The four-reading seasonal gate causes the loss.
  - 292 GWL stations with H12 windows are at (0,0): 291 Rajasthan GW and 1 MP. Their 1,008 windows, including 636 Rajasthan two-reading Manual windows, cannot be placed in any BLOCK.
- **Madhya Pradesh groundwater/rainfall overlap.** No year has both inputs dense:
  - GWL is dense in 2024–2025 (222 and 131 blocks) but rainfall is not (38 and 33).
  - Rainfall is dense in 2022–2023 (96 and 90) but GWL is not (10 and 17).
  - All 7 MP 2022 joint blocks lie in **one district**.

## 4. Four-class distribution after eligibility
S = Safe, SC = Semi-Critical, C = Critical, OE = Over-Exploited.

| State | T | Geography-valid S / SC / C / OE | GWL-eligible S / SC / C / OE | **Joint S / SC / C / OE** |
|---|---|---|---|---|
| MP | 2022 | 179 / 43 / 4 / 22 | 8 / 0 / 0 / 2 | **7 / 0 / 0 / 0** |
| MP | 2023 | 179 / 43 / 4 / 22 | 16 / 0 / 0 / 1 | **8 / 0 / 0 / 0** |
| MP | 2024 | 180 / 43 / 4 / 22 | 157 / 40 / 4 / 21 | **29 / 4 / 0 / 0** |
| MP | 2025 | 177 / 45 / 5 / 22 | 87 / 26 / 3 / 15 | **14 / 1 / 0 / 0** |
| OD | 2022 | 205 / 4 / 0 / 0 | 110 / 2 / 0 / 0 | **7 / 0 / 0 / 0** |
| OD | 2023 | 204 / 5 / 0 / 0 | 121 / 4 / 0 / 0 | **2 / 0 / 0 / 0** |
| OD | 2024 | 204 / 5 / 0 / 0 | 188 / 5 / 0 / 0 | **9 / 0 / 0 / 0** |
| OD | 2025 | 203 / 6 / 0 / 0 | 163 / 6 / 0 / 0 | **0 / 0 / 0 / 0** |
| RJ | 2022 | 5 / 4 / 6 / 74 | 0 / 0 / 2 / 22 | **0 / 0 / 2 / 19** |
| RJ | 2023 | 4 / 6 / 8 / 69 | 0 / 2 / 2 / 34 | **0 / 2 / 2 / 32** |
| RJ | 2024 | 4 / 6 / 8 / 71 | 2 / 6 / 6 / 48 | **2 / 6 / 6 / 44** |
| RJ | 2025 | 3 / 10 / 7 / 68 | 2 / 9 / 5 / 46 | **0 / 4 / 2 / 31** |
| **All** | | 1,547 / 220 / 46 / 370 | | **78 / 17 / 12 / 126** |

**Class and state are almost perfectly confounded in the joint set:**
- **Every Critical (12) and every Over-Exploited (126) joint row is in Rajasthan.**
- Madhya Pradesh joint rows are Safe 58 and Semi-Critical 5.
- Odisha joint rows are 18 Safe.

A classifier trained on this set could separate classes by learning Rajasthan versus the other states. A state-majority baseline is therefore mandatory, and no Critical or Over-Exploited recall can be generalized beyond Rajasthan.

**Mode composition shifts by year** (joint rows):
- MP 2022 is Manual-only (7).
- MP 2023 and MP 2025 are Telemetric-only (8 and 15).
- Chronological comparisons across those years also compare acquisition modes.

## 5. Chronological H12 populations
Rule: a fitting row (u, T_train) for held-out year T\* needs T_train < T\* and `earliest_verified_availability` ≤ C(T\*) = 31 March T\*-1.

| Held-out T\* | C(T\*) | Test rows (joint) | Test S / SC / C / OE | Test blocks / districts | Fit rows (joint) | Fit S / SC / C / OE | Fit blocks / districts | Fit rows before environmental matching |
|---|---|---:|---|---|---:|---|---|---:|
| 2023 | 2022-03-31 | 46 | 10 / 2 / 2 / 32 | 46 / 25 | **0** | — | — | 0 |
| 2024 | 2023-03-31 | 100 | 40 / 10 / 6 / 44 | 100 / 53 | **0** | — | — | 0 |
| 2025 | 2024-03-31 | 52 (MP 15, RJ 37) | 14 / 5 / 2 / 31 | 52 / 23 | **81** | 24 / 2 / 4 / 51 | 61 / 32 | 1,090 |

The 2025 fitting rows by source:

| Source | Fit rows |
|---|---:|
| MP 2022 | 7 |
| MP 2023 | 8 |
| OD 2022 | 7 |
| OD 2023 | 2 |
| RJ 2022 | 21 |
| RJ 2023 (all by the accepted RJ-2023 earlier witnesses) | 36 |

- **Held-out 2023 and 2024 have no fitting rows**, because no label was posted by their cutoffs (as Step 2 v2 found). Only target year 2025 supports a chronological H12 test.
- **For 2025:**
  - fitting has 4 Critical and 2 Semi-Critical rows;
  - testing has 2 Critical and 5 Semi-Critical rows;
  - Odisha has 0 test rows.
  - Per-class recall for Critical and Semi-Critical in a 2025 chronological test would rest on 2–5 examples. **It cannot be reported as reliable.**
- **Spatial evaluation (district-grouped):** the joint set spans 62 districts. The 12 Critical rows come from **5 Rajasthan districts** (Tonk, Sirohi, Jalor, Rajsamand, Jhalawar; LGD-coded). A district-held-out fold will usually contain no Critical row.

## 6. Sensitivity variants (separate; never pooled)
| Variant | Joint BLOCK-years 2022 / 2023 / 2024 / 2025 (total) | Classes S / SC / C / OE |
|---|---|---|
| **Primary (recommended)** | 35 / 46 / 100 / 52 (**233**) | 78 / 17 / 12 / 126 |
| Rainfall ≥ 80% | 37 / 48 / 102 / 59 (246) | — |
| Rainfall ≥ 95% | 32 / 45 / 97 / 39 (213) | — |
| Tier A+B ≥ 90% (V3-D6 sensitivity) | 35 / 46 / 107 / 76 (264) | — |
| GWL ≥ 2 Manual variant (V3-D4) | 93 / 88 / 122 / 64 (367) | 90 / 26 / 23 / 228 |
| GWL-only, not GWL+RF (S4-D4; **not authorized, not built**) | 146 / 180 / 477 / 362 (1,165) | 854 / 100 / 22 / 189 |

- The rainfall threshold changes little (213–246).
- The largest lever for Rajasthan early years is V3-D4.
- The largest lever for Odisha and MP 2024–2025 is a GWL-only design.
- None of these may be pooled with the primary design or used to relax its rules.

## 7. Feasibility conclusion
1. **Training stays blocked.**
   - Under the recommended policy, the primary GWL+RF design yields 233 BLOCK-years (130 BLOCKs, 62 districts).
   - Class support is thin: Critical 12, Semi-Critical 17.
   - Class is confounded with state. Odisha 2025 is empty.
2. **No reliable four-class evaluation is possible** with the primary design alone:
   - Critical has 12 rows in total, all in Rajasthan.
   - The only chronological test year (2025) has 2 Critical test rows and 4 Critical fitting rows.
3. Any later training proposal must report state-majority and publication-gated persistence baselines and per-state results. It must state that Critical and Over-Exploited evidence comes from Rajasthan only.
4. These numbers depend on decisions still pending. They must be recomputed by the approved `build` once the operator decides, and then independently verified.
