# AquaViz feature specification

Date 2026-12-06. REVIEW PENDING. Schema: `offline_preparation/integration/schema.py` (`aquaviz.m8.feature_table.v1`).
Existing calculations live in `level4_features/src/` and are reused. One row = unit x assessment year x label source.

## Cutoff and horizon
Features use observations dated on or before the cutoff (default 31 March of the assessment year). This is same-water-year
screening, not forecasting. A forecasting claim needs a cutoff at least one assessment cycle earlier and its own validation.
Not yet operator-approved. Forbidden predictors: stage of extraction, official category, extractable resource, extraction,
recharge, net availability (`features/leakage.py`).

| Feature | Source | Calculation | Window | Unit | Missing handling | Min coverage | Leakage risk | Validation |
|---|---|---|---|---|---|---|---|---|
| gwl_mean/median_depth_m | GWL | station medians, then median across stations | water year to cutoff | m below ground | row flagged, no fill | station needs pre- and post-monsoon readings | official assessment uses water-table data (close to the target) | GWL semantics per source verified |
| gwl_trend_m_per_year | GWL | least-squares slope of station-year medians | up to 5 years to cutoff | m/yr | empty if < 3 years | 3 years | none beyond cutoff | same |
| gwl_premonsoon / postmonsoon_depth_m | GWL | Apr-Jun / Oct-Dec median | water year | m | empty | 1 reading each | only Oct-Dec of the previous year falls before a 31 March cutoff | window dates checked against cutoff |
| gwl_std_m, gwl_recent_change_m | GWL | spread; same station and month, year on year | water year | m | empty | 2 years | none | same |
| rain_annual_mm / rain_monsoon_mm / rain_prev_year_mm | RF | sum of observed days | year / Jun-Sep | mm | None when daily coverage < 90%; a missing day is never 0 | 90% of days | none | RF source verified, gap rule |
| rain trend, anomaly | RF | slope; departure from a documented baseline | multi-year | mm | empty without baseline | 90% per year | baseline must exclude post-cutoff years | baseline chosen and documented |
| dry-spell indicator | RF | longest run of observed zero days | 365 days | days | only if no missing day | 100% | none | RF verified |
| et_* (annual, seasonal, trend) | ET | disabled | - | - | empty | - | none | `et_gate`: quantity type, unit, source, coverage verified |

All rows also carry coverage percentages, observation and station counts, missing flags, availability timestamp and
validation status. GWL depth below ground is canonical; elevation readings are not converted without a validated
ground level (`normalize_gwl`).
