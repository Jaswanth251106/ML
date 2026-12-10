# AquaViz Groundwater Offline Recovery Audit

**Date:** 2026-12-09 (IST)  
**Inventory:** [groundwater_unresolved_inventory_v2.csv](file:///e:/classification/data/audit/m3/recovery/groundwater_unresolved_inventory_v2.csv)

## 1. Category-Wise Breakdown (All 570 Unresolved Windows)

| Category | Count | Recoverability | Scope Breakdown |
|---|---:|---|---|
| **A. Downloaded but not reconciled to main** | **345** | `FULLY_RECOVERABLE_OFFLINE` | 340 five-state R02 `with_readings` (`481,241` obs) + 1 Kerala R01 (`1,210` obs) + 4 Gujarat R02 `with_readings` (`5,454` obs) |
| **B. Incomplete pagination (overlapping pages)** | **65** | `NEEDS_INDEPENDENT_REVIEW` | 51 Odisha (`Odisha GW`) + 14 Gujarat (`Gujarat SW GW`) 1-day windows |
| **C. API errors (source server bug)** | **72** | `REQUIRES_PROVIDER_CLARIFICATION` | 72 Odisha (`agency='Odisha'`) returning `statusCode=500: For input string: "GGZ"` |
| **D. Contradictory empty responses** | **87** | `NEEDS_INDEPENDENT_REVIEW` (85) / `PARTIALLY_RECOVERABLE_OFFLINE` (2) | 85 `returned_empty` after MAIN positive + Churu (RJ) + Ramanathapuram (TN) |
| **E. Partial-window completion** | **1** | `REQUIRES_AUTHORIZED_API` | 1 out-of-scope Gujarat `PARTIAL` (`a5eb661c185c5287cc288a8e`, run 13) |
| **Total** | **570** | | **551 five-state + 19 Gujarat** |

## 2. Offline Recovery Eligibility
- **345 windows** (`487,905` verified readings across R01 + R02, of which `482,451` are in the 5 target states) already have `VERIFIED_COMPLETE` records in `groundwater_revisit_R01.sqlite` and `groundwater_revisit_R02.sqlite`.
- **No live checkpoint mutation was performed.** Reconciling these 345 windows into `groundwater.sqlite` is purely offline and requires explicit operator approval of a controlled reconciliation step.
- **2 windows** (`CHURU` 2026-03 and `Ramanathapuram` 2024-02) are `PARTIALLY_RECOVERABLE_OFFLINE` pending verification of sibling `Churu` (`ab4dac08e920a0652ee670a6`, `1,116` readings in R02) and SHA-256 parity of Ramanathapuram's 4 archived `581`-row responses.
