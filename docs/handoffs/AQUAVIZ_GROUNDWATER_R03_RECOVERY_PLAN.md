# AquaViz Groundwater Proposed R03 Recovery Plan

**Date:** 2026-12-09 (IST)  
**Machine-Readable Plan:** [groundwater_r03_recovery_plan_v2.json](file:///e:/classification/data/audit/m3/recovery/groundwater_r03_recovery_plan_v2.json)

## 1. Current Authorization Status
- **R02 (`M3-D-R02-REVIEW`):** `1,500 / 1,500` requests used (`0` remaining). Exhausted; must not be reused.
- **R03:** Not registered or authorized.

## 2. Minimum Additional API Requests Required
After offline audit of all `551` five-state unresolved windows:
- `341` (`340` R02 + `1` R01): **0 requests** (already `VERIFIED_COMPLETE` in R01/R02).
- `85` contradictory empty: **0 requests** (discrepancy review).
- `72` Odisha `"GGZ"` API errors: **0 requests** (server bug; provider clarification needed).
- `51` Odisha overlapping 1-day pages: **0 standard retry requests** (non-deterministic server `ORDER BY`).
- `2` (`CHURU` `07c55a461fb1a3526af1a508` + `Ramanathapuram` `f5b3571cc7a4cdd500fafc5e`):
  - **0 requests** if resolved offline via sibling `Churu` (`ab4dac08e920a0652ee670a6`, `1,116` readings in R02) and archived `581`-row SHA-256 parity check.
  - **4 requests** minimum (`8` cap with retries) if operator prefers live re-probe (`CHURU` + `Ramanathapuram`).

## 3. Proposed R03 Scope (Only If Live Probe Is Desired)
- **Target states:** Rajasthan (`CHURU`), Tamil Nadu (`Ramanathapuram`).
- **Budget:** `8` requests max (`0.5 req/s` groundwater ceiling; `>= 1,024 MiB` free RAM; `>= 5 GiB` free disk).
- **Rainfall protection:** Rainfall (`0.5 req/s` shared pacer) remains uninterrupted under the `1.0 req/s` combined ceiling.
- **Stop conditions:** Immediate stop on `CIRCUIT_OPEN`, `API_ERROR`, `EMPTY_INCONSISTENT`, or `RAM < 1024 MiB`.
