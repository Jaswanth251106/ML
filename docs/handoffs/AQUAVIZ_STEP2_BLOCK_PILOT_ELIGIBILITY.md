# Step 2 Report 5 — Reassessed `BLOCK` Pilot Eligibility (`2,614` -> `2,183`)

**Date:** 2026-12-10 (IST) | **Source:** [step2_block_pilot_reassessment.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/step2_block_pilot_reassessment.csv)

## 1. Reconciliation of `2,614` Step 1 Candidates to `2,183` Step 2 Certified Candidates
| State | Target Year | Step 1 Candidates | Verified 4-Class | Verified Unit ID | `VINTAGE_VERIFIED` Polygons | Conflicts/Blocked | Excluded from Step 1 | **Step 2 Eligible Candidates** |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **Madhya Pradesh** | 2022 | 252 | 317 | 252 | 248 | 4 | 4 | **248** |
| **Madhya Pradesh** | 2023 | 252 | 317 | 252 | 248 | 4 | 4 | **248** |
| **Madhya Pradesh** | 2024 | 253 | 317 | 253 | 249 | 4 | 4 | **249** |
| **Madhya Pradesh** | 2025 | 276 | 315 | 276 | 264 | 8 | 27 | **249** |
| **Odisha** | 2022 | 209 | 308 | 211 | 211 | 0 | 0 | **209** |
| **Odisha** | 2023 | 209 | 308 | 211 | 211 | 0 | 0 | **209** |
| **Odisha** | 2024 | 209 | 308 | 211 | 211 | 0 | 0 | **209** |
| **Odisha** | 2025 | 209 | 308 | 211 | 211 | 0 | 0 | **209** |
| **Rajasthan** | 2022 | 187 | 299 | 190 | 90 | 7 | 98 | **89** |
| **Rajasthan** | 2023 | 185 | 294 | 187 | 88 | 7 | 98 | **87** |
| **Rajasthan** | 2024 | 187 | 299 | 190 | 90 | 7 | 98 | **89** |
| **Rajasthan** | 2025 | 187 | 296 | 193 | 91 | 10 | 99 | **88** |
| **Total** | **2022–2025** | **2,614** | **3,706** | **2,637** | **2,207** | **51** | **431** | **2,183** |

- **Why `2,614` -> `2,183` (`-431`):** `414` `GEOMETRY_REVIEW` (`24` MP + `390` RJ) deferred for historical polygon-boundary uncertainty + `17` MP-2025/RJ conflicts & duplicates (`14` MP-2025 spelling-variant duplicates + `1` MP-2025 Shahgarh + `2` RJ).
- **Important:** `2,183` are label/geography-eligible candidates only—**not** final H12 training rows (which depend on Step 3/Step 4 environmental matching). Tier B (`DISTRICT_ONLY`) remains strictly separate.
