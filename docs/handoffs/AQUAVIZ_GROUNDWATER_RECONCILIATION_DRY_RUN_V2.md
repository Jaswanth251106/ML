# C. Groundwater Reconciliation Dry-Run (v2)

**Date:** 2026-12-09 (IST)  
**Manifests:** [groundwater_551_vs_125_reconciliation_v2.json](file:///e:/classification/data/audit/m3/recovery/groundwater_551_vs_125_reconciliation_v2.json), [groundwater_dedup_dry_run_v2.json](file:///e:/classification/data/audit/m3/recovery/groundwater_dedup_dry_run_v2.json)

## 1. Safety Pre-Checks
- Active collector processes: `0` (`Win32_Process` empty; Rainfall `STOPPED_SOURCE_SAFETY` untouched).
- Free disk: `59.24 GiB`; Free RAM: `758.3 MiB` (dry-run streamed only the `359` R01/R02 `VERIFIED_COMPLETE` windows and `102` matching `MAIN` windows, avoiding full 29M-row RAM loads).
- Checkpoints (`groundwater.sqlite`, `R01`, `R02`): opened `?mode=ro`, unmodified.

## 2. Proposed Reconciliation Plan (Not Executed)
- **Eligible for import/reconciliation (`257` new verified windows):** `1` Kerala R01 (`1,210` obs) + `256` non-overlapping R02 five-state windows (`391,946` obs total after deduplication).
- **Already represented in `MAIN` (`102` R02 windows):** `89,295` exact duplicates excluded; `0` conflicts; `0` ambiguous.
- **Excluded / Unresolved:** `85` `CONTRADICTORY_EMPTY_AFTER_POSITIVE`, `72` Odisha `"GGZ"` API errors, `51` Odisha overlapping 1-day pages, `2` (`CHURU` + `Ramanathapuram`), and `19` out-of-scope Gujarat windows.
- **Rollback consideration:** Merging should be performed into a dedicated downstream export or a snapshot-backed transaction only after independent verification and operator approval.
