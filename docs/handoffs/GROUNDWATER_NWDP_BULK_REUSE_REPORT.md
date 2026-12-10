# Groundwater NWDP Bulk Reuse Report

Date: 2026-12-05. Implementation session, **REVIEW PENDING**. No download, no API request, no checkpoint change.

## Decision
**NWDP rows do not satisfy any India-WRIS window yet.** Equivalence is not proven, all 24,558 pending windows still need
their India-WRIS request, and no status was changed. NWDP does hold usable alternative data for many of them.

These are two different quantities:
- **Remaining India-WRIS work:** 24,558 pending windows (checkpoint snapshot of 2026-12-05, about 11:30 IST).
- **Remaining real data gaps:** not established. The classes below show where NWDP has rows, not where it is complete.

## Resources held (four states)
45 groundwater files, all downloaded with a publisher MD5 match (recorded at download; not re-hashed today).
Nationwide: 307 of 308 groundwater files complete, 1 failed.

| State | Manual | Telemetry | Mode not stated | Publishers |
|---|---:|---:|---:|---|
| Madhya Pradesh | 7 | 1 (522 bytes) | 1 | CGWB, MP GW, MP GW SF |
| Odisha | 8 | 5 | 0 | CGWB, Odisha GW, Odisha SW |
| Rajasthan | 8 | 3 | 1 | CGWB, Rajasthan GW, Rajasthan GW SF |
| Tamil Nadu | 8 | 1 | 2 | CGWB, TN SW GW, TN GW SF |

The mode column is the catalogue's per-file label; rows inside a file carry their own `mode`. Per-resource identity,
years, units and frequency: `data/audit/nwdp/dataset_inventory.csv` and `groundwater_coverage_by_state_year.csv`.
Per-district station counts and date ranges: `four_state_groundwater_comparison.csv`. Years in file titles are not
coverage evidence.

## Pending windows by NWDP evidence
Manifest: `data/audit/nwdp/gw_window_coverage_manifest.csv` (one row per window), summary
`gw_window_coverage_summary.json`. Match: same state, district (LGD code, else normalized name), agency name and days
inside the window.

| State | Same agency, unit m | Same agency, unit unknown | Other agency only | No NWDP rows | Pending |
|---|---:|---:|---:|---:|---:|
| Madhya Pradesh | 3,110 | 0 | 2,221 | 682 | 6,013 |
| Odisha | 3,114 | 0 | 1,055 | 995 | 5,164 |
| Rajasthan | 5,182 | 0 | 1,753 | 1,045 | 7,980 |
| Tamil Nadu | 3,437 | 459 | 890 | 615 | 5,401 |
| **Total** | **14,843** | **459** | **5,919** | **3,337** | **24,558** |

Of the 14,843 "same agency, unit m" windows, 10,756 have rows on at least 90% of their days. That is a count of days
with any row, not of station completeness.

Limits:
- 1,494 pending windows are in 11 district names with no LGD match (for example Thiruchirapalli, Sonapur, Debagarh).
  They were matched by name only, so "no rows" may be overstated for them.
- Agency names are matched literally. Variants such as `GWD-Rajasthan` or `SGWO-Madhya Pradesh` count as other agencies.
- 2020 is weakest: 1,471 of its 3,540 pending windows have no NWDP rows.

## Why equivalence is not proven
From the existing station-day comparison (`level_nwdp_bulk/reconcile.py`; stations paired by coordinates, or by name in
the same district, which is flagged uncertain). It used the India-WRIS data held on 2026-12-04.

| State, mode | India-WRIS station-days also in NWDP | Same-timestamp values identical | Opposite sign |
|---|---:|---:|---:|
| MP manual | 68.1% | 99.0% | 0 |
| MP telemetry | 90.3% | 96.0% | 1,675 |
| Odisha manual | 99.2% | 100% | 0 |
| Odisha telemetry | 31.3% | 95.8% | 0 |
| Rajasthan manual | 34.0% | 82.5% | 0 |
| Rajasthan telemetry | 59.3% | 98.2% | 12 |
| Tamil Nadu manual | 99.8% | 100% | 0 |
| Tamil Nadu telemetry | 35.8% | 89.0% | 384 |

- **Exact duplicates:** same-timestamp identical values on paired stations (identity still rests on the pairing rule).
- **Source conflicts:** same-timestamp different values; a subset differ only in sign.
- **Unique to each source:** `nwdp_only_station_days` and `wris_only_station_days` per district in the comparison CSV.
  NWDP is far larger (for example Odisha manual: 369,882 NWDP-only station-days against 6 India-WRIS-only).
- **Incompatibilities:** some NWDP files state no unit; telemetry and manual sign conventions differ.
- **Cross-resource repeats inside NWDP:** `groundwater_cross_resource_duplicates.csv` lists some in Rajasthan.

## Possible equivalence rule (for a decision, not applied)
Candidates for a separate "alternative source available" flag are Odisha manual and Tamil Nadu manual (99% or more of
India-WRIS station-days present, all compared values identical). Before approval it would need: the India-WRIS sample
size reviewed (only 749 and 551 station-days), station completeness per window, and the mode split, because an
India-WRIS window returns all modes together. Even then the India-WRIS ledger stays unchanged.

## Using the data now
NWDP is available to downstream work as a separate source with its own provenance. Do not append it to India-WRIS
counts without station-level deduplication. For feature building, prefer: verified India-WRIS, then validated NWDP,
then provenance-checked legacy files, then new requests.

## Reproduce
```powershell
# take a snapshot copy of data\checkpoints\groundwater.sqlite first (SQLite backup API)
.\.venv\Scripts\python.exe -B -m level_nwdp_bulk.gw_window_coverage --checkpoint data\interim\gw_speed\snapshot\groundwater.sqlite
.\.venv\Scripts\python.exe -B -m unittest level_nwdp_bulk.tests.test_gw_window_coverage
```
