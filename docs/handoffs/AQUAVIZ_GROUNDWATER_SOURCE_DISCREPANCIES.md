# AquaViz Groundwater Source Discrepancies Analysis

**Date:** 2026-12-09 (IST)  
**85-Window Audit:** [groundwater_85_contradictory_empty_audit_v2.csv](file:///e:/classification/data/audit/m3/recovery/groundwater_85_contradictory_empty_audit_v2.csv)

## 1. Odisha API Errors (`72` windows)
- **Agency:** `Odisha` (`CUTTACK` 26, `Baleshwar` 20, `MAYURBHANJ` 26 = `72`).
- **Error:** `API statusCode=500: An error occurred: For input string: "GGZ"` (reproducible across `278` error rows in `groundwater_revisit_R02.sqlite`).
- **Conclusion:** Server-side `NumberFormatException` in India-WRIS for `agency='Odisha'`. Retrying via R03 will fail identically; requires provider clarification. `CGWB` and `Odisha GW` remain functional for these districts.

## 2. Odisha Overlapping Pages (`51` windows; plus `14` Gujarat)
- **Districts (`Odisha GW`):** `GANJAM` (26), `BALANGIR` (13), `CUTTACK` (10), `KHORDHA` (2).
- **Behavior:** All `51` Odisha (and `14` Gujarat) windows are **1-day** spans (`min_window_days = 1`) exceeding `page_size = 1000` where page 1/2 repeats `4–85` keys from earlier pages (`204` error rows in R02). `42/51` Odisha windows have a short final OK attempt (`< 1000`), `9` do not.
- **Conclusion:** Without `totalElements` metadata and deterministic server `ORDER BY`, repeated keys mean other rows may be skipped. Cannot be marked `VERIFIED_COMPLETE` offline.

## 3. Churu, Rajasthan (`07c55a461fb1a3526af1a508`, `CHURU / CGWB / 2026-03`)
- Returned `EMPTY` on first hit of page 0, then `OK` (`1,000` rows) on confirmation — repeated 4 times (MAIN + 3 R02 runs), blocking pagination to page 1.
- **Key finding:** Sibling window `ab4dac08e920a0652ee670a6` (`Churu / CGWB / 2026-03`) in R02 **succeeded cleanly** with **2 pages (`1,000 + 116 = 1,116` readings)** (`VERIFIED_COMPLETE`). Thus `CHURU` `1,000`-row page 0 is genuinely incomplete (missing 116 rows), and `Churu` (`ab4dac08e920a0652ee670a6`) already holds the complete series.

## 4. Ramanathapuram, Tamil Nadu (`f5b3571cc7a4cdd500fafc5e`, `CGWB / 2024-02`)
- Returned `EMPTY` on first hit of page 0, then `OK` (`581` rows, `< 1000` short page) on confirmation — repeated 4 times (`68220/68221` in MAIN; `1129/1130`, `1336/1337`, `1437/1438` in R02), with `0` pages saved to `pages`.
- Requires SHA-256 / payload parity verification across the 4 archived `581`-row responses before any offline promotion.

## 5. The `85` Contradictory Empty Windows
- **Breakdown:** `Rajasthan` (`63`), `Madhya Pradesh` (`18`), `Tamil Nadu` (`4`).
- In MAIN, all 85 had `1 OK` + `1 EMPTY` attempt (`0` pages saved). In R02, all 85 returned `VERIFIED_EMPTY`.
- Retained as a separate discrepancy group (`CONTRADICTORY_EMPTY_AFTER_POSITIVE`); never silently classified as genuinely empty.

## 6. Complementary NWDP Coverage (No Substitution)
From [four_state_groundwater_comparison.csv](file:///e:/classification/data/audit/nwdp/four_state_groundwater_comparison.csv), NWDP holds both `MANUAL` and `TELEMETRIC` series (`2020–2026`) for `Balangir`, `Baleshwar`, `Ganjam`, `Khordha`, `Mayurbhanj`, `Churu`, and `Ramanathapuram`. These are reported separately and not substituted into India-WRIS checkpoints.
