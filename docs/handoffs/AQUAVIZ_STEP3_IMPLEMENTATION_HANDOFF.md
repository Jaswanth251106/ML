# Step 3 Report J — Implementation Handoff to Step 4 (M8 H12 Feature Engineering)

- **Roadmap Step:** Step 3 of 5 (`ADR-0017` pilot; separate from original M0–M12 in `MILESTONES.md`).
- **Date (local, with UTC offset):** 2026-12-10T11:58:00+05:30
- **Resulting Status:** **IMPLEMENTATION COMPLETE — READY FOR INDEPENDENT VERIFICATION (`ADR-0013`)**

## 1. Approved Environmental Inputs & Restrictions for Step 4
1. **Labels & Geography (Step 2):** Use `data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv` & `step2_crosswalk_candidates.csv` (`2,183` conditionally verified `BLOCK` candidates in MP, OD, RJ; **preserve `geometry_source_vintage = 2017` caveat**; keep Tier A and Tier B strictly separate).
2. **Groundwater (`reconciled_five_state_v1_20261209_v1`):**
   - Use **`GGZ` + `HGZ` (`DEPTH`)** only for depth features; normalize sign (`abs(depth)` after verifying agency sign); filter `abs > 500` and `±999` sentinels; exclude `627` `CONFLICT_FLAGGED` Rajasthan rows.
   - Keep **`Manual` and `Telemetric`** separate (`0` overlapping stations); keep `MS4 + MSL` separate.
   - Enforce `obs_time <= C(T)` (`31 March T-1`) for `1 April T-2 .. 31 March T-1`.
3. **Rainfall (`rainfall.sqlite` `COMPLETE` windows / `data/raw/rainfall/collection/`):**
   - Use **`MPS` (`MANUAL-Rainfall - SRG`)** as primary daily rainfall (`0.0 mm` = observed dry day; missing != `0`); deduplicate `(stationCode, date)` across district-alias overlaps; apply provisional `>=90%` observed-days gate (plus `80%` sensitivity).
   - Note: `partitions.__building__` was truncated during run 24's export; Step 4 should read MP/OD/RJ `COMPLETE` windows via `rainfall.sqlite` (`mode=ro`) + raw archives or a freshly completed offline export.
4. **Evapotranspiration:** Disabled (`SCIENTIFIC_DEFINITION_UNVERIFIED`) in mandatory `GWL + RF` pilot.

## 2. Files Created in Step 3
- `offline_followup/step3_inspect.py`, `offline_followup/step3_env_qa.py`, `offline_followup/tests/test_step3_env_qa.py`
- `data/audit/step3_env_readiness_20261210/step3_gwl_qa_summary.json`, `step3_gwl_h12_coverage.csv`, `step3_rainfall_qa_summary.json`, `step3_rainfall_sensitivity_80_90_95.csv`, `step3_rainfall_55_review_windows.csv`
- `docs/handoffs/AQUAVIZ_STEP3_*.md` (10 reports)
