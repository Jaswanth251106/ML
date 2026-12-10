# Evapotranspiration unit and meaning: evidence review, 2026-12-06

Implementation session, REVIEW PENDING. This is evidence, not independent verification, and it does not switch ET features on.

## Question
The India-WRIS ET rows are `{stateName, stateCode, districtName, date, dataValue}` with no unit and no quantity type. Is `dataValue`
in mm per day, and is it actual, reference or potential ET?

## Evidence
1. **Source identity.** Every ET row comes from agency "NRSC VIC MODEL" (`POST /Dataset/Evapo Transpiration`).
2. **Official NRSC documentation (external).** The NRSC Bhuvan hydrological-fluxes product, derived with the VIC-3L model,
   states that runoff and evapotranspiration are represented in mm, averaged at a 24-hour time step, and that the model is
   rainfall-driven with irrigation not accounted. The NRSC NHP material describes daily ET from the VIC framework.
   Limitation: these pages describe the NRSC product; none states that the India-WRIS endpoint serves exactly this layer.
   Grid size differs between pages (9 arc-min vs 5.5 km).
3. **Values (this project, 319,173 rows, 2020-01-01..2025-06-30, no negatives).** Daily means by month, mm:

| State | Jan | Feb | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov | Dec | max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Rajasthan | 0.35 | 0.36 | 0.42 | 0.36 | 0.66 | 1.42 | 3.34 | 3.66 | 2.99 | 1.43 | 0.33 | 0.21 | 7.37 |
| Madhya Pradesh | 0.41 | 0.35 | 0.50 | 0.43 | 0.77 | 1.99 | 3.83 | 4.08 | 3.92 | 2.50 | 0.58 | 0.31 | 13.62 |
| Odisha | 0.67 | 0.54 | 0.83 | 1.17 | 1.89 | 2.89 | 3.71 | 4.16 | 3.99 | 3.37 | 1.41 | 0.76 | 8.32 |
| Tamil Nadu | 1.08 | 0.75 | 0.68 | 1.03 | 1.70 | 2.26 | 2.67 | 3.00 | 2.94 | 3.04 | 2.82 | 2.23 | 12.61 |
| Kerala | 1.84 | 1.21 | 1.44 | 2.75 | 3.86 | 4.03 | 3.91 | 3.83 | 4.04 | 4.41 | 4.08 | 3.02 | 13.66 |

## Reading
- **Unit: mm per day** is strongly supported (NRSC states mm and a 24-hour step; daily values of 0-8 mm with means 0.2-4.4 are
  physically plausible; a per-day value of this size could not be a monthly or annual total).
- **Type: simulated actual (moisture-limited) ET, not reference or potential ET.** Reference or potential ET peaks in
  April-May and is several mm/day in dry seasons. These values are lowest in dry months and peak in the monsoon in Rajasthan, Madhya Pradesh and
  Odisha, as water-limited ET does. Kerala and Tamil Nadu are less seasonal, as expected for wetter or bimodal-rain regions.
- **Residual doubts:** the India-WRIS endpoint's own definition was not found; maxima of 12.6-13.7 mm/day in Madhya Pradesh,
  Tamil Nadu and Kerala are high for district averages and need an outlier check; district values are model-grid aggregates, not
  measurements; irrigation is not modelled, so irrigated areas may be under-represented.

## Status
Unit: SUPPORTED (documentation + physical plausibility), pending India-WRIS confirmation.
Quantity type: SUPPORTED as modelled actual ET by seasonal behaviour, pending India-WRIS confirmation.
`unit_verified` / `quantity_verified` in the feature gate were NOT changed; a separate verification session and the operator decide.
Suggested follow-ups: ask NWIC to confirm the endpoint definition (add to the draft question in the throughput review); outlier check on values above 8 mm/day.

## Running it
ET collection is complete for all five states (run 9 ended QUEUE_FINISHED, 0 failed windows). A rerun with the current queue
sends no request. Months after June 2025 were confirmed empty by the source.
