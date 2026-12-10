# Step 2 Report 3 — Urban-Unit Decision Register

**Date:** 2026-12-10 (IST) | **Source:** `data/audit/offline_followup/urban_unit_correction_overlay.csv` (`PROPOSED_NOT_APPLIED`)

## 1. Inventory & Evidence Breakdown (`80` Rows, `11` Distinct City Urban Units)
- **Madhya Pradesh (`4` cities, `31` rows):** Bhopal Urban, Gwalior Urban, Indore Urban, Jabalpur Urban (`24` `SUPPORTED_UNIT_LEVEL_SAME_YEAR` / `CONFIRMED_UNIT_LEVEL_SAME_DOCUMENT` -> `URBAN_AREA`; `7` `REVIEW_REQUIRED` -> `UNRESOLVED_REVIEW`).
- **Rajasthan (`7` cities, `49` rows):** Ajmer Urban, Bikaner Urban, Jaipur Urban, Jaisalmer Urban, Jodhpur Urban, Kota Urban, Udaipur Urban (`21` `SUPPORTED`/`CONFIRMED` -> `URBAN_AREA`; `14` `REVIEW_REQUIRED`; `14` `QUARANTINED_CONFLICTING_EVIDENCE`).

## 2. Impact on `BLOCK`-Only Pilot (`ADR-0017`)
- **Zero** `URBAN_AREA` rows are permitted in `BLOCK` Tier A training or joined to `BLOCK` polygons.
- Authoritative M7 mapping was **not** modified; all `80` rows remain excluded from the `BLOCK` pilot (`URBAN_UNIT_EXCLUDED_FROM_BLOCK_PILOT`) in [step2_exclusion_manifest.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/step2_exclusion_manifest.csv) and [step2_decision_register.csv](file:///e:/classification/data/audit/step2_m6_m7_20261210/step2_decision_register.csv).
