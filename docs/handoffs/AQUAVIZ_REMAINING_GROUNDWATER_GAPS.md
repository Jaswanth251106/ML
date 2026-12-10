# Report C — Remaining Groundwater Gaps

**Date:** 2026-12-09 (IST)  
**Reference:** [groundwater_unresolved_inventory_v2.csv](file:///e:/classification/data/audit/m3/recovery/groundwater_unresolved_inventory_v2.csv)

## 1. Excluded Unresolved Cases
- **85 Contradictory Empty Windows:** `63` Rajasthan, `18` MP, `4` TN (`CONTRADICTORY_EMPTY_AFTER_POSITIVE`). Preserved as unresolved; not exported or marked empty.
- **72 Odisha `GGZ` Server Failures:** `agency='Odisha'` (`CUTTACK` 26, `Baleshwar` 20, `MAYURBHANJ` 26) returning `statusCode=500: For input string: "GGZ"`. Requires India-WRIS provider escalation.
- **51 Odisha Overlapping-Page Windows:** `Odisha GW` 1-day spans (`>1000` rows/day) with non-deterministic server pagination.
- **Churu (`07c55a461fb1a3526af1a508`) & Ramanathapuram (`f5b3571cc7a4cdd500fafc5e`):** Original windows remain `REVIEW_REQUIRED` in `MAIN`; sibling `Churu` (`ab4dac08e920a0652ee670a6`, `1,116` readings in R02) IS included in the export.
- **Out-of-scope Gujarat (`19` unresolved + `4` R02 `with_readings`):** Excluded from the five-state export; separate recovery audit preserved.
- **627 Rajasthan Conflicting Observations:** Quarantined in `quarantined_conflicts.csv.gz` for review.
