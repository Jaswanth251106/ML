# Step 3 Report I — Decision Register (Operator Approvals Required)

**Date:** 2026-12-10 (IST) | **Status:** **PENDING OPERATOR APPROVAL**

| ID | Decision Item | Step 3 Evidence & Recommendation |
|---|---|---|
| **S3-D1** | **Approved Rainfall Products** | Approve **`MPS` (`MANUAL-Rainfall - SRG`)** as primary daily rainfall (`0.0 mm` dry days explicit); exclude `GPC`/`IPC`/`GPR`/`MPM` until reset/interval rules are validated. |
| **S3-D2** | **`>=90%` Observed-Days Gate** | Keep **`>=90%`** provisional for `MPS` (never zero-fill missing days); approve testing `80%` sensitivity for Odisha `2022` (`38` vs `105` stations). |
| **S3-D3** | **Preferred GWL Datum** | Approve **`DEPTH` (`GGZ + HGZ`, `27,021,999` rows)** with sign normalization and `abs > 500` / `±999` outlier filtering; keep **`ELEVATION` (`MS4 + MSL`, `1,185,704` rows)** separate. |
| **S3-D4** | **GWL `Manual` vs `Telemetric`** | Keep **`Manual` and `Telemetric` in separate model/feature variants** (`0` station overlap), and approve testing `>=2` (pre+post monsoon) alongside `>=4` for `Manual` wells. |
| **S3-D5** | **NWDP Manual GWL Supplement** | Keep NWDP Manual (`123,306` M8 rows) optional/separate unless coordinate+timestamp dedup (`574` conflicts quarantined) is approved for Step 4. |
| **S3-D6** | **ET Scientific Definition** | Retain **`SCIENTIFIC_DEFINITION_UNVERIFIED`** (disabled in mandatory `GWL + RF` pilot). |
| **S3-D7** | **Rainfall Export Finalization** | Authorize running offline `collect_rainfall.py --export` (on read-only snapshot) to finalize TN & KL partitions without API requests. |
| **S3-D8** | **55 `REVIEW_REQUIRED` Rainfall Windows** | Keep `50` TN + `5` KL unstable-pagination windows excluded (no API retries; outside 3-state pilot). |
