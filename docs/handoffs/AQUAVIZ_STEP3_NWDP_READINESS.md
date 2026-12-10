# Step 3 Report G — NWDP & Local Manual Cross-Source Readiness

**Date:** 2026-12-10 (IST) | **Sources:** `data/audit/nwdp/coverage_summary.json`, `data/processed/manual/summary.json`, `docs/handoffs/M8_ENVIRONMENTAL_DATA_QUALITY.md`

## 1. Holdings Summary & Overlap Classification
| Source | Path | Raw / Normalized Rows | Classification | Reason |
|---|---|---|---|---|
| **NWDP Groundwater (Manual, unit `m`)** | `data/processed/nwdp/groundwater/` | `94,057,464` total NWDP GWL (`123,306` M8-accepted quarterly manual rows) | **CONDITIONALLY USABLE (Incremental)** | Stated `m` depth, physically corroborated sign; `10,583` station-days overlap India-WRIS Manual (`574` differ -> quarantine conflicts); **cannot merge blindly** |
| **NWDP Groundwater (Manual no-unit / Telemetry)** | `data/processed/nwdp/groundwater/` | Subset of `94,057,464` | **EXCLUDED** | Missing units, mixed sign conventions (`-5.8e12`, `±999`), cross-resource duplicates (`182,537`) |
| **NWDP Rainfall** | `data/processed/nwdp/rainfall/` | `11,369,098` (`928` partitions; `9,998` cross-resource dups) | **EXCLUDED** | **Zero (`0 mm`) dry-day values are absent** in station series (cannot distinguish dry days from missing days); `511.5` counter ceilings |
| **`data/processed/manual/` (GWL & RF)** | `data/processed/manual/` | GWL `4,996,219` (`1,265,919` stn-days); RF `712,703` (`126,781` stn-days) | **EXCLUDED (Duplicate of NWDP Telemetry)** | Despite folder name `manual`, files are **telemetric** (`gwl_tel_6_hourly_*`, `rainfall_tel_hr_*`) and duplicate NWDP telemetry resources |

## 2. Step 4 Policy
- **Never sum** NWDP, `manual/`, and India-WRIS row counts.
- **NWDP Manual GWL (`m`)** may be used **only** as a separate, deduplicated manual-well supplement after station-coordinate + timestamp deduplication against India-WRIS Manual (`quarantining` the `574` differing station-days).
- **NWDP Rainfall** and **`data/processed/manual/`** remain **excluded** from the `GWL + RF` H12 pilot.
