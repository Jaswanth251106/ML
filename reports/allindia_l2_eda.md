# ALL-INDIA Level 2: dataset EDA

Release `level2_20261212`, built 2026-12-12T07:50:02+00:00 (status BUILT_PENDING_INDEPENDENT_VERIFICATION). No model was trained.
Source: `data/processed/allindia/level2_20261212/` and `data/processed/allindia/unit_registry.csv`.
Tiers A, B and C are separate datasets and are never pooled. 2025 rows outside MP/OD/RJ are SEALED: their
counts appear here only as row counts and class totals.

## 1. Rows by tier and target year

| tier | 2022 | 2023 | 2024 | 2025 | total |
|---|---|---|---|---|---|
| A | 2279 | 2277 | 2253 | 2289 | 9098 |
| B | 69 | 218 | 272 | 271 | 830 |
| C | 4737 | 4052 | 4220 | 4194 | 17203 |

## 2. Official category by tier (all target years)

| tier | Safe | Semi-Critical | Critical | Over-Exploited | Saline |
|---|---|---|---|---|---|
| A | 6465 | 1138 | 287 | 1015 | 193 |
| B | 827 | 3 | 0 | 0 | 0 |
| C | 12171 | 1907 | 577 | 2202 | 346 |

![class mix](allindia_l2/class_mix_by_tier_year.png)

## 3. Unit registry: tiers and downgrade reasons (all assessment years)

| tier | reason | unit-years |
|---|---|---|
| A | (state tier kept) | 11216 |
| B | (state tier kept) | 28 |
| B | STATE_HAS_NO_USABLE_GWL_SERIES_UNDER_M8_RULE | 888 |
| C | (state tier kept) | 13018 |
| C | NO_CERTIFIED_POLYGON | 8945 |

## 4. GWL stations by state and status

| state | ASSIGNED | INVALID_LAT_EQUALS_LON | INVALID_OUT_OF_RANGE | INVALID_ZERO_ZERO | LOCATED_NO_CERTIFIED_UNIT | OUTSIDE_FILED_STATE_POLYGON_NEAR_BOUNDARY | OUTSIDE_PILOT_STATE_POLYGONS | QUARANTINED_COORDINATE_INCONSISTENT | QUARANTINED_CROSS_STATE_RELOCATION_PROPOSED | QUARANTINED_EVIDENCE_CONFLICT | QUARANTINED_SWAP_CORRECTION_PROPOSED |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Andaman And Nicobar Islands | 0 | 0 | 0 | 0 | 109 | 1 | 0 | 0 | 0 | 0 | 0 |
| Andhra Pradesh | 0 | 0 | 0 | 0 | 2922 | 5 | 2 | 0 | 0 | 233 | 0 |
| Arunachal Pradesh | 0 | 0 | 0 | 0 | 33 | 0 | 0 | 0 | 0 | 2 | 0 |
| Assam | 185 | 0 | 0 | 0 | 287 | 0 | 1 | 0 | 0 | 6 | 0 |
| Bihar | 599 | 0 | 0 | 0 | 236 | 0 | 0 | 0 | 0 | 0 | 0 |
| Chandigarh | 31 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Chhattisgarh | 1588 | 0 | 0 | 0 | 470 | 0 | 0 | 0 | 0 | 42 | 0 |
| Delhi | 0 | 0 | 0 | 0 | 109 | 0 | 0 | 0 | 0 | 1 | 0 |
| Goa | 0 | 0 | 0 | 0 | 153 | 0 | 1 | 0 | 0 | 4 | 0 |
| Gujarat | 0 | 0 | 0 | 0 | 1078 | 2 | 0 | 0 | 0 | 11 | 0 |
| Haryana | 1307 | 0 | 6 | 0 | 279 | 0 | 0 | 0 | 0 | 16 | 0 |
| Himachal Pradesh | 35 | 0 | 0 | 0 | 103 | 0 | 0 | 0 | 0 | 1 | 0 |
| Jammu And Kashmir | 287 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| Jharkhand | 349 | 0 | 0 | 0 | 158 | 0 | 0 | 0 | 0 | 5 | 0 |
| Karnataka | 1447 | 0 | 0 | 0 | 590 | 0 | 0 | 0 | 0 | 3 | 0 |
| Kerala | 2002 | 0 | 0 | 102 | 650 | 3 | 4 | 0 | 9 | 3 | 0 |
| Madhya Pradesh | 6937 | 1 | 0 | 1 | 926 | 0 | 0 | 0 | 6 | 15 | 0 |
| Maharashtra | 0 | 0 | 0 | 0 | 1783 | 0 | 0 | 0 | 0 | 2 | 0 |
| Meghalaya | 10 | 0 | 0 | 0 | 77 | 0 | 0 | 0 | 0 | 0 | 0 |
| Nagaland | 10 | 0 | 0 | 0 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |
| Odisha | 2099 | 0 | 1 | 0 | 1062 | 2 | 2 | 0 | 2 | 3 | 15 |
| Puducherry | 0 | 0 | 0 | 0 | 24 | 0 | 0 | 0 | 0 | 0 | 0 |
| Punjab | 410 | 0 | 0 | 0 | 686 | 0 | 0 | 0 | 0 | 4 | 0 |
| Rajasthan | 3407 | 0 | 2 | 364 | 7307 | 0 | 0 | 0 | 2 | 9 | 0 |
| Tamil Nadu | 0 | 0 | 0 | 0 | 1749 | 2 | 1 | 0 | 0 | 0 | 0 |
| Telangana | 0 | 0 | 0 | 0 | 2481 | 0 | 1 | 4 | 0 | 14 | 0 |
| The Dadra And Nagar Haveli And Daman And Diu | 17 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Tripura | 103 | 0 | 0 | 0 | 19 | 0 | 19 | 0 | 0 | 1 | 0 |
| Uttar Pradesh | 644 | 0 | 0 | 0 | 347 | 0 | 0 | 0 | 0 | 0 | 0 |
| Uttarakhand | 156 | 0 | 0 | 0 | 52 | 0 | 0 | 0 | 0 | 3 | 0 |
| West Bengal | 1686 | 0 | 0 | 0 | 560 | 1 | 0 | 0 | 0 | 0 | 0 |

![stations](allindia_l2/stations_assigned_by_state.png)

## 5. Feature coverage, priors and near-boundary rows

`gwl` = a manual or telemetric window-median depth exists; `imd` = water-year rainfall exists; `near` = prior SoE
within 10 points of 70/90/100.

| tier | T | rows | gwl | imd | prior | prior SoE | near | SEALED |
|---|---|---|---|---|---|---|---|---|
| A | 2022 | 2279 | 328 | 2163 | 0 | 0 | 0 | 0 |
| A | 2023 | 2277 | 282 | 2161 | 1936 | 0 | 0 | 0 |
| A | 2024 | 2253 | 1198 | 2166 | 2246 | 0 | 0 | 0 |
| A | 2025 | 2289 | 680 | 2174 | 2272 | 457 | 144 | 1740 |
| B | 2022 | 69 | 0 | 69 | 0 | 0 | 0 | 0 |
| B | 2023 | 218 | 0 | 213 | 63 | 0 | 0 | 0 |
| B | 2024 | 272 | 0 | 267 | 63 | 0 | 0 | 0 |
| B | 2025 | 271 | 0 | 266 | 67 | 0 | 0 | 271 |
| C | 2022 | 4737 | 0 | 0 | 0 | 0 | 0 | 0 |
| C | 2023 | 4052 | 0 | 0 | 1243 | 0 | 0 | 0 |
| C | 2024 | 4220 | 0 | 0 | 1607 | 0 | 0 | 0 |
| C | 2025 | 4194 | 0 | 0 | 1596 | 4 | 1 | 3815 |

## 6. Transitions (consecutive official assessments of one unit)

| prior | next | link | changed | direction | pairs |
|---|---|---|---|---|---|
| 2017 | 2020 | LGD_IDENTITY_VERIFIED | no |  | 464 |
| 2017 | 2020 | LGD_IDENTITY_VERIFIED | yes | better | 5 |
| 2017 | 2020 | LGD_IDENTITY_VERIFIED | yes | worse | 23 |
| 2020 | 2022 | LGD_IDENTITY_VERIFIED | no |  | 2953 |
| 2020 | 2022 | LGD_IDENTITY_VERIFIED | yes | NA_SALINE | 2 |
| 2020 | 2022 | LGD_IDENTITY_VERIFIED | yes | better | 217 |
| 2020 | 2022 | LGD_IDENTITY_VERIFIED | yes | worse | 126 |
| 2020 | 2022 | NAME_MATCH_UNVERIFIED | no |  | 1891 |
| 2020 | 2022 | NAME_MATCH_UNVERIFIED | yes | better | 288 |
| 2020 | 2022 | NAME_MATCH_UNVERIFIED | yes | worse | 66 |
| 2020 | 2023 | LGD_IDENTITY_VERIFIED | no |  | 6 |
| 2020 | 2023 | LGD_IDENTITY_VERIFIED | yes | better | 3 |
| 2020 | 2023 | LGD_IDENTITY_VERIFIED | yes | worse | 2 |
| 2020 | 2023 | NAME_MATCH_UNVERIFIED | no |  | 24 |
| 2020 | 2023 | NAME_MATCH_UNVERIFIED | yes | better | 6 |
| 2020 | 2023 | NAME_MATCH_UNVERIFIED | yes | worse | 3 |
| 2020 | 2024 | LGD_IDENTITY_VERIFIED | no |  | 1 |
| 2020 | 2024 | NAME_MATCH_UNVERIFIED | no |  | 29 |
| 2020 | 2024 | NAME_MATCH_UNVERIFIED | yes | worse | 1 |
| 2020 | 2025 | NAME_MATCH_UNVERIFIED | no |  | 1 |
| 2022 | 2023 | LGD_IDENTITY_VERIFIED | no |  | 3835 |
| 2022 | 2023 | LGD_IDENTITY_VERIFIED | yes | NA_SALINE | 1 |
| 2022 | 2023 | LGD_IDENTITY_VERIFIED | yes | better | 104 |
| 2022 | 2023 | LGD_IDENTITY_VERIFIED | yes | worse | 40 |
| 2022 | 2023 | NAME_MATCH_UNVERIFIED | no |  | 1659 |
| 2022 | 2023 | NAME_MATCH_UNVERIFIED | yes | better | 42 |
| 2022 | 2023 | NAME_MATCH_UNVERIFIED | yes | worse | 28 |
| 2022 | 2024 | LGD_IDENTITY_VERIFIED | no |  | 9 |
| 2022 | 2024 | NAME_MATCH_UNVERIFIED | no |  | 4 |
| 2023 | 2024 | LGD_IDENTITY_VERIFIED | no |  | 4217 |
| 2023 | 2024 | LGD_IDENTITY_VERIFIED | yes | better | 89 |
| 2023 | 2024 | LGD_IDENTITY_VERIFIED | yes | worse | 117 |
| 2023 | 2024 | NAME_MATCH_UNVERIFIED | no |  | 1876 |
| 2023 | 2024 | NAME_MATCH_UNVERIFIED | yes | better | 34 |
| 2023 | 2024 | NAME_MATCH_UNVERIFIED | yes | worse | 51 |
| 2023 | 2025 | LGD_IDENTITY_VERIFIED | no |  | 30 |
| 2023 | 2025 | LGD_IDENTITY_VERIFIED | yes | better | 2 |
| 2023 | 2025 | LGD_IDENTITY_VERIFIED | yes | worse | 1 |
| 2023 | 2025 | NAME_MATCH_UNVERIFIED | no |  | 18 |
| 2023 | 2025 | NAME_MATCH_UNVERIFIED | yes | better | 1 |
| 2023 | 2025 | NAME_MATCH_UNVERIFIED | yes | worse | 1 |
| 2024 | 2025 | LGD_IDENTITY_VERIFIED | no |  | 4380 |
| 2024 | 2025 | LGD_IDENTITY_VERIFIED | yes | better | 107 |
| 2024 | 2025 | LGD_IDENTITY_VERIFIED | yes | worse | 107 |
| 2024 | 2025 | NAME_MATCH_UNVERIFIED | no |  | 1925 |
| 2024 | 2025 | NAME_MATCH_UNVERIFIED | yes | NA_SALINE | 1 |
| 2024 | 2025 | NAME_MATCH_UNVERIFIED | yes | better | 61 |
| 2024 | 2025 | NAME_MATCH_UNVERIFIED | yes | worse | 43 |

NAME_MATCH_UNVERIFIED pairs link units by state, district and normalised published name without an LGD identity;
use them for descriptive statistics only.
