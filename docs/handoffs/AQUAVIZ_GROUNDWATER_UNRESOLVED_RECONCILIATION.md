# AquaViz Groundwater Unresolved Reconciliation (551 vs 125)

**Date:** 2026-12-09 (IST)  
**Authoritative Manifests:** [groundwater_551_vs_125_reconciliation_v2.json](file:///e:/classification/data/audit/m3/recovery/groundwater_551_vs_125_reconciliation_v2.json), [groundwater_unresolved_inventory_v2.csv](file:///e:/classification/data/audit/m3/recovery/groundwater_unresolved_inventory_v2.csv)

## 1. Why the Controller Reports 551 While R02 Reported 125
- `groundwater.sqlite` holds **570** unresolved leaf windows total (`550 REVIEW_REQUIRED`, `1 Kerala FAILED`, `1 Gujarat PARTIAL`, `18 Gujarat REVIEW_REQUIRED`).
- `groundwater_four_state_progress.json` counts the **551** unresolved windows in the 5 selected states (`Madhya Pradesh`, `Odisha`, `Rajasthan`, `Tamil Nadu`, `Kerala`), excluding Gujarat's `19` (`18 REVIEW_REQUIRED + 1 PARTIAL`).
- Revisit rounds **R01** (`groundwater_revisit_R01.sqlite`) and **R02** (`groundwater_revisit_R02.sqlite`) executed in **separate revisit checkpoints** and did **not** write their verified outcomes back into `groundwater.sqlite`.
- Of the `551` five-state unresolved windows in `groundwater.sqlite`:
  - `1` (Kerala `4f8c70e33d808ec96ebf9545`, `FAILED`) was recovered and `VERIFIED_COMPLETE` in **R01** (`1,210` readings).
  - `550` (`REVIEW_REQUIRED`) were re-collected in **R02**: `340` yielded verified readings (`with_readings`), `85` returned empty (`returned_empty`), and **`125`** remained `unresolved` in R02 (`123 Odisha + 1 Rajasthan + 1 Tamil Nadu`).

## 2. Reconciliation Table

| Scope | Original unresolved windows | Unresolved leaf windows | Included in current 551 | Included in R02 125 |
|---|---:|---:|---:|---:|
| Madhya Pradesh | 63 | 63 | 63 | 0 |
| Odisha | 202 | 202 | 202 | 123 |
| Rajasthan | 233 | 233 | 233 | 1 |
| Tamil Nadu | 52 | 52 | 52 | 1 |
| Kerala | 1 | 1 | 1 | 0 |
| Other states (Gujarat) | 19 | 19 | 0 | 0 (14 in R02 all-state 139) |
| **Total** | **570** | **570** | **551** | **125** |

## 3. Observation Count Reconciliation (29,688,554 vs 29,206,103)
- `groundwater.sqlite` (`VERIFIED_COMPLETE` in 5 states): **29,206,103**
- `groundwater_revisit_R01.sqlite` (`VERIFIED_COMPLETE`, Kerala Palakkad): **1,210**
- `groundwater_revisit_R02.sqlite` (`VERIFIED_COMPLETE` in 5 states: `56,801 MP + 169,422 OD + 174,725 RJ + 80,293 TN`): **481,241**
- **Combined 5-state verified total:** `29,206,103 + 1,210 + 481,241` = **29,688,554** (exact match; zero records lost).
