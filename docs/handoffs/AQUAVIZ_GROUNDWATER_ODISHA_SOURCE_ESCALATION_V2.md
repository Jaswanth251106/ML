# D. Groundwater Odisha Source Escalation (v2)

**Date:** 2026-12-09 (IST)  
**Inventory Reference:** [groundwater_unresolved_inventory_v2.csv](file:///e:/classification/data/audit/m3/recovery/groundwater_unresolved_inventory_v2.csv)

## 1. 72 Server-Side API-Error Windows (`agency='Odisha'`)
- **Affected districts:** `CUTTACK` (`26`), `Baleshwar` (`20`), `MAYURBHANJ` (`26`).
- **Minimal reproducible request (no credentials):**
  `POST https://indiawris.gov.in/Dataset/Ground%20Water%20Level?stateName=Odisha&districtName=MAYURBHANJ&agencyName=Odisha&startdate=2024-04-01&enddate=2024-04-30&download=false&page=0&size=1000`
- **Response:** HTTP `200`, `{"statusCode": 500, "message": "An error occurred: For input string: \"GGZ\"", "data": []}` (`278` error rows in R02).
- **Action:** Do not retry via R03; escalate to India-WRIS / NWIC or rely on `CGWB` / `Odisha GW` + NWDP bulk inventory.

## 2. 51 Overlapping-Page 1-Day Windows (`agency='Odisha GW'`)
- **Affected districts:** `GANJAM` (`26`), `BALANGIR` (`13`), `CUTTACK` (`10`), `KHORDHA` (`2`).
- **Behavior:** 1-day spans (`min_window_days = 1`) exceeding `1,000` rows repeat `4–85` observation keys on page 1/2 (`204` error rows in R02) due to non-deterministic server `ORDER BY` and missing `totalElements`.
- **Action:** Do not claim completeness from overlapping pages; evaluate `download=true` or NWDP bulk files (`four_state_groundwater_comparison.csv`) separately.
