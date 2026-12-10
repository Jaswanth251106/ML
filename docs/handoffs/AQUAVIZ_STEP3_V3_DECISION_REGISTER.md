# Step 3 v3 — Operator decision register (environmental inputs for the H12 pilot)

- **Release:** `step3_v3_corrections_20261210`
- **Date:** 2026-12-10 IST
- **Status:** **PENDING OPERATOR DECISIONS.**
  - Nothing below is approved by this register.
  - It supersedes the S3-D1…D8 recommendations of `AQUAVIZ_STEP3_DECISION_REGISTER.md` where they conflict. That file is kept unchanged.

## Contents
- [Decision matrix](#decision-matrix)
- [Already decided by evidence (no operator choice offered)](#already-decided-by-evidence-no-operator-choice-offered)

## Decision matrix

| ID | Decision | Evidence | Recommended option | Impact on usable data | Operator approval mandatory? |
|---|---|---|---|---|---|
| **V3-D1** | **Negative GGZ sign policy** | No official field definition: the source calls GGZ only "GPRS-Water Level", m. Seasonal physical test (verification §E.1): \|pre\| > \|post\| in 75.9% of 10,384 all-negative GGZ station-years, against 80.6% for positive HGZ depth. | Treat GGZ < 0 as depth below ground, labelled `SIGN_CONVENTION_EMPIRICAL`. Restrict to stations classed `ALL_EXPECTED` or `MIXED_GE90` (column `sign_class_restricted_primary`). | Restriction costs few stations. 2025: RJ telemetric 171 → 170, MP telemetric 980 → 975, OD telemetric 598 → 586. | **Yes** |
| **V3-D2** | **93 Odisha reversed-sign stations** (Odisha GW, telemetric GGZ, all readings positive, 226,511 readings) | Their seasonal behaviour matches depth (76.6% of 124 station-years). Non-Odisha all-positive series do not (38.2%). | Keep them excluded from the primary series (default). Optionally approve a separately reported sign-flipped sensitivity variant for these 93 only. | Primary unchanged. The variant would add Odisha telemetric stations to sensitivity runs only. | **Yes** (for any flip) |
| **V3-D3** | **Pre-monsoon definition** | The v2 month-only "March–May" admitted March T-1 readings taken *after* the post-monsoon round. | **April–May of year T-2**, with a reading in October–December T-2 and pre before post. June T-2 is a sensitivity flag only. March T-1 is recorded as a late-window recession reading, never as a pre-monsoon value. | 2025 telemetric, v2 → v3: RJ 434 → 171, MP 1,194 → 980, OD 682 → 598. MP 2023 telemetric: 296 → 50. Manual counts are almost unchanged. | **Yes** |
| **V3-D4** | **Four-reading primary vs two-reading sensitivity** | All RJ two-reading stations are genuine same-cycle Apr–May + Oct–Dec pairs (v3 recomputation). | Keep ≥ 4 as primary. Approve ≥ 2 same-cycle (Manual only) as a separately reported variant, limited to pre, post and fluctuation features. | RJ manual 2025: 389 primary vs 5,263 experimental. RJ 2022: 20 vs 5,040. RJ 2023: 53 vs 4,898. | **Yes** (for the variant) |
| **V3-D5** | **Rainfall completeness threshold** | v3 tier A counts are lower than v2 because ambiguous and sub-daily days are no longer counted (table below). | ≥ 90% primary (still provisional), ≥ 80% and ≥ 95% as sensitivity. Never zero-fill. | 2025 tier A at 90%: MP 49, OD **1**, RJ 231. With tier B: MP 94, OD 10, RJ 239. | **Yes** |
| **V3-D6** | **Source-specific daily rainfall aggregation** | See the regime breakdown below. | Approve tier A (single daily report, or an identical 08:00/08:30 pair collapsed) as primary daily totals. Decide separately whether tier B, the sum of exactly eight CWC 3-hour intervals, may be used. Recommendation: sensitivity only, until a CWC document confirms the interval semantics. | Tier B decides most of MP and OD 2025 coverage (above). | **Yes** |
| **V3-D7** | **Groundwater run 477** | `RUNNING`, `ended_utc` NULL, no owning process (lock PID 16052 is dead). 556 RETRY_PENDING windows. 7 recovered RJ windows are not in the pinned export. | Option C: abandon now, rebuild the export offline later. Never resume during Step 4. Step 4 pins `reconciled_five_state_v1_20261209_v1`. | None for Step 4 if pinned. | **Yes** |
| **V3-D8** | **External backup and Git snapshot** | No commits exist. C:, D: and E: are one physical disk. The checkpoint state includes `rainfall.sqlite-wal`, which holds 6,842 committed Kerala records not in the main file. | (a) Authorize a local Git snapshot of code, config and docs on a new branch (about 6 MB, no data). (b) Supply an external device; back up checkpoints with the SQLite online-backup API (or `VACUUM INTO`), never by copying the main file alone; validate the copy's row counts and `PRAGMA integrity_check`. | No data change. It protects against loss. | **Yes** (both) |

### V3-D5 / V3-D6 detail
2025 counts are stations meeting the threshold. "v2" counted any day with a reading.

| State | v2 at 90% | v3 tier A at 80 / 90 / 95% | v3 tier A+B at 80 / 90 / 95% |
|---|---:|---|---|
| Madhya Pradesh | 102 | 51 / 49 / 49 | 99 / 94 / 75 |
| Odisha | 13 | 1 / 1 / 1 | 12 / 10 / 5 |
| Rajasthan | 273 | 259 / 231 / 159 | 269 / 239 / 161 |

Rainfall regimes behind V3-D6:
- **State SW agencies:** single morning reports. Accepted as tier A, PROVISIONAL 24-hour totals.
- **RJ SW 08:00 + 08:30 pairs:** collapsed when identical. **4,264 conflicting pairs are excluded.**
- **CWC:**
  - 08:30-only days are tier A.
  - Complete 3-hourly days (48,056) are tier B.
  - Partial 3-hourly days (9,465), hourly days (2,830), and other sub-daily combinations (5,424) are excluded.

## Already decided by evidence (no operator choice offered)
- **MS4 is excluded from all features.** It is derived from GGZ: 390 of 394 stations are confirmed, covering 1,176,585 of 1,176,624 rows and all 372,576 values above 500 m.
- **MSL stays restricted** pending a datum review.
- **ET stays disabled.**
- **NWDP is not merged.**
- **Manual and Telemetric remain separate.**
- **The 627 RJ conflict rows stay excluded.**
