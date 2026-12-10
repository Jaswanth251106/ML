# M8 environmental data quality (read-only audit)

Date: 2026-12-04/05 IST. Scope: Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu. No collector, checkpoint or source file
was written. Collector checkpoints were not opened; India-WRIS figures come from the progress files and may be stale,
because groundwater and rainfall runners had restarted by the end of this session.

## 1. Verdict by source
| Source | Use in M8 baseline | Reason |
|---|---|---|
| NWDP groundwater, manual, unit `m` | **Yes (provisional)** | Stated unit; sign physically corroborated; 30 files |
| NWDP groundwater, manual, unit not stated | No | MP state monthly, RJ GWD monthly, TN monthly ("Water Level", no unit) |
| NWDP groundwater, telemetry | No | Mixed sign conventions, extreme outliers, uneven start dates |
| India-WRIS groundwater | No (not yet) | No processed export; collection incomplete |
| NWDP rainfall | No | Station series do not record dry days for the label windows |
| India-WRIS rainfall | No (not yet) | No export; partial; mixed accumulation types |
| India-WRIS ET | No | No unit, quantity undefined, ends 2025-06-30 |
| `data/processed/manual/` | No, and never alongside NWDP | Same files as NWDP telemetry resources (row counts identical) |

## 2. Groundwater
### 2.1 India-WRIS (M3)
Progress file, 2026-12-04 17:58 UTC: 2,962,441 verified observations, 3,747 windows complete, 1,491 verified empty,
9,595 pending, 100 need review, runner `STOPPED_BLOCKER` at that moment. Only raw responses exist.

### 2.2 NWDP manual (used)
- Providers: CGWB (quarterly, all four states), Odisha GW and Rajasthan GW (quarterly).
- 125,680 rows read; 123,306 accepted; 117,323 station-days; 13,985 coordinate stations.
- Excluded: 2,174 unparseable or without coordinates; 200 negative; none above 200 m.
- 1,999 station-days with differing values dropped. Identical repeats collapsed.
- Station identity: coordinates rounded to 4 decimals, so the same well from two resources counts once.
- 14,046 coordinate keys fall inside exactly one polygon, 13 outside all, for both block and district layers.

### 2.3 Sign convention and unit
Positive values are treated as depth below ground. Evidence: in every state and agency the median is largest in May
and smallest in August–November (for example MP 8.25 m May, 2.82 m August; Rajasthan GW 15.1 m May, 9.6 m November),
as depth behaves and elevation would not. No official field definition was seen, so the status stays **PROVISIONAL**.
`well_depth` is empty in these files, so no depth-versus-well-depth check was possible.

### 2.4 Coverage gaps (confirmed in the files)
| State | Gap in the used series |
|---|---|
| Madhya Pradesh | CGWB: 1 reading in May 2020, 2 in May 2021; series ends August 2023 |
| Tamil Nadu | No May 2020 or May 2021 round; ends January 2025 |
| Rajasthan | Ends August 2024 |
| Odisha | Thinner from 2024; ends January 2025 |

Frequency is about four readings a year (two for Rajasthan GW).

### 2.5 Telemetry (excluded)
Most resources are about 95–99 % negative (depth as negative). Odisha resource `da8860f9` is entirely positive.
Extremes include −5.8×10¹², 4.4×10⁶ and ±999 sentinels. Using it needs a per-resource sign rule and outlier policy.

## 3. Rainfall
- NWDP four-state station files (hourly telemetry, CWC / state manual daily): **zero values are absent**, so a missing
  day cannot be told from a dry day. Totals would require fabricating zeros.
- Exceptions: Tamil Nadu state manual daily records zeros but starts 2025-01-01; IMD district daily starts 2026-08-19.
- Hourly telemetry shows values up to a 511.5 ceiling (counter behaviour) and, in places, impossible values
  (up to 2.1×10⁹). CWC manual daily files carry several reading times a day with undocumented accumulation.
- India-WRIS (every 40th of 8,512 raw files sampled): does record zeros. Types: SRG manual daily, two "accumulated"
  types and two telemetry types of unstated interval, all `mm`. Progress 2026-12-04: 2,374,436 observations saved,
  14 districts processed of 154 source districts, 1,873 windows pending, runner `STOPPED_SOURCE_SAFETY` at that moment.

**To make rainfall usable:** finish the India-WRIS queue, export it, verify the SRG daily series (zeros, reading hour),
decide reset rules for accumulated types, or authorise a gridded daily product such as IMD's.

## 4. Evapotranspiration
- Provider India-WRIS, product "NRSC VIC MODEL", district resolution, 24 partition files.
- 292,069 rows, no duplicate district-product-date keys. Unit field is empty on every row.

| State | Rows | Districts | Dates present | Zeros | Max |
|---|---:|---:|---:|---:|---:|
| Madhya Pradesh | 98,583 | 51 | 1,934 | 230 | 13.62 |
| Odisha | 58,020 | 30 | 1,934 | 71 | 8.32 |
| Rajasthan | 63,822 | 33 | 1,934 | 305 | 7.37 |
| Tamil Nadu | 71,644 | 37 | 1,937 | 184 | 12.61 |

- Data run 2020-01-01 to 2025-06-30, although the configured period ends 2026-11-30. 1,661 windows were confirmed
  empty. A finished queue is not complete coverage (about 2,008 days exist in that span).
- Magnitudes look like mm/day. That is an inference, not verification.
- **Needed:** an official statement of unit, actual versus reference/potential ET, and the model's temporal meaning.

## 5. NWDP bulk and overlap with India-WRIS
- Bulk summary: groundwater 305 of 308 files complete (3 failed), rainfall 472 of 472; verification `PASS` (its own check).
- NWDP and India-WRIS are **not independent**. From `four_state_groundwater_comparison.csv`:

| Mode | NWDP station-days | WRIS station-days | Both | WRIS only | Same time, same value | Different value | Opposite sign |
|---|---:|---:|---:|---:|---:|---:|---:|
| Manual | 1,467,353 | 19,131 | 10,583 | 8,548 | 10,197 | 574 | 0 |
| Telemetric | 4,250,393 | 675,123 | 530,301 | 144,822 | 2,041,981 | 91,268 | 2,008 |

(The WRIS side is a snapshot of an unfinished collection.)

**Deduplication policy for a later integration:** identity = (rounded coordinates, mode, quantity, unit, timestamp).
Keep one value when both sources agree; quarantine the station-time when they differ; never merge manual with
telemetry; keep both source files untouched. This build used NWDP only, so no cross-source double counting occurs.
