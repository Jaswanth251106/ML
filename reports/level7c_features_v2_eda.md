# Level 7C: v2 H12 feature tables: exploratory data analysis

Release `level7c_features_v2_20261211` (status BUILT_PENDING_INDEPENDENT_VERIFICATION). Descriptive statistics only: **no model was trained**. All numbers come from the hashed release files; the 2025 rows are the sealed Level 4 test year and are described here only as counts and missingness, never used to select features.

- `GWL_IMD_PRIMARY`: 1462 rows, 28 predictors, sha256 `ec566ff2df01bd738b66a43850595d4544d2df2d2c2d831350b0c256822c508b`
- `GWL_ONLY_SENSITIVITY`: 1462 rows, 28 predictors, sha256 `c78d69ad4dc1b3bb63fafa1795c21d1e62e7d95e1a6cdccecd00540e9291daf7`

## 1. Rows and classes by state and year

| state year | Safe | Semi-Critical | Critical | Over-Exploited | total |
|---|---|---|---|---|---|
| Kerala 2022 | 69 | 9 | 2 | 0 | 80 |
| Kerala 2023 | 48 | 8 | 1 | 0 | 57 |
| Kerala 2024 | 58 | 13 | 2 | 0 | 73 |
| Kerala 2025 | 73 | 12 | 2 | 0 | 87 |
| Madhya Pradesh 2022 | 8 | 0 | 0 | 2 | 10 |
| Madhya Pradesh 2023 | 16 | 0 | 0 | 1 | 17 |
| Madhya Pradesh 2024 | 157 | 40 | 4 | 21 | 222 |
| Madhya Pradesh 2025 | 87 | 26 | 3 | 15 | 131 |
| Odisha 2022 | 110 | 2 | 0 | 0 | 112 |
| Odisha 2023 | 121 | 4 | 0 | 0 | 125 |
| Odisha 2024 | 188 | 5 | 0 | 0 | 193 |
| Odisha 2025 | 163 | 6 | 0 | 0 | 169 |
| Rajasthan 2022 | 0 | 0 | 2 | 22 | 24 |
| Rajasthan 2023 | 0 | 2 | 2 | 34 | 38 |
| Rajasthan 2024 | 2 | 6 | 6 | 48 | 62 |
| Rajasthan 2025 | 2 | 9 | 5 | 46 | 62 |

Total: 1462 rows; classes {'Safe': 1102, 'Semi-Critical': 142, 'Critical': 29, 'Over-Exploited': 189}.

## 2. Missing share per column and target year (GWL_IMD_PRIMARY)

Predictors first, then the IMD columns pending availability and the ADR-blocked `years_since_prior`. `prior_published_category` = MISSING is a category, not a missing value; see section 4.

| column | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|
| gwl_manual_pre_monsoon_depth_m | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_pre_monsoon_depth_m_state_year_z | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_post_monsoon_depth_m | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_post_monsoon_depth_m_state_year_z | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_fluctuation_m | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_fluctuation_m_state_year_z | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_window_median_depth_m | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_window_median_depth_m_state_year_z | 0.19 | 0.46 | 0.18 | 0.78 |
| gwl_manual_march_recession_depth_m | 0.77 | 0.94 | 0.98 | 1.00 |
| gwl_manual_march_recession_depth_m_state_year_z | 0.77 | 0.94 | 0.99 | 1.00 |
| gwl_manual_pre_monsoon_trend_m_per_yr | 1.00 | 0.43 | 0.63 | 0.07 |
| gwl_manual_post_monsoon_trend_m_per_yr | 1.00 | 0.09 | 0.07 | 0.09 |
| gwl_telemetric_pre_monsoon_depth_m | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_pre_monsoon_depth_m_state_year_z | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_post_monsoon_depth_m | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_post_monsoon_depth_m_state_year_z | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_fluctuation_m | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_fluctuation_m_state_year_z | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_window_median_depth_m | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_window_median_depth_m_state_year_z | 0.35 | 0.27 | 0.39 | 0.08 |
| gwl_telemetric_march_recession_depth_m | 0.73 | 0.36 | 0.39 | 0.09 |
| gwl_telemetric_march_recession_depth_m_state_year_z | 0.74 | 0.36 | 0.39 | 0.09 |
| gwl_telemetric_pre_monsoon_trend_m_per_yr | 1.00 | 0.47 | 0.65 | 0.22 |
| gwl_telemetric_post_monsoon_trend_m_per_yr | 1.00 | 0.35 | 0.43 | 0.19 |
| prior_published_category | 0.00 | 0.00 | 0.00 | 0.00 |
| worldcover_cropland_share | 1.00 | 0.00 | 0.00 | 0.00 |
| worldpop_density_per_km2 | 0.00 | 0.00 | 0.00 | 0.00 |
| state_categorical | 0.00 | 0.00 | 0.00 | 0.00 |
| imd_monsoon_jjas_total_mm | 0.00 | 0.00 | 0.00 | 0.00 |
| imd_water_year_total_mm | 0.00 | 0.00 | 0.00 | 0.00 |
| imd_water_year_anomaly_pct | 0.00 | 0.00 | 0.00 | 0.00 |
| imd_monsoon_anomaly_pct | 0.00 | 0.00 | 0.00 | 0.00 |
| years_since_prior | 1.00 | 0.26 | 0.00 | 0.00 |

## 3. Median of each numeric column by class (T = 2022-2024; 2025 excluded)

| column (median, T<=2024) | Safe | Semi-Critical | Critical | Over-Exploited |
|---|---|---|---|---|
| gwl_manual_pre_monsoon_depth_m | 5.89 | 8.85 | 10 | 14.5 |
| gwl_manual_pre_monsoon_depth_m_state_year_z | -0.193 | 0.12 | -0.186 | -0.0251 |
| gwl_manual_post_monsoon_depth_m | 3.16 | 4.46 | 3.9 | 6.25 |
| gwl_manual_post_monsoon_depth_m_state_year_z | -0.172 | -0.0241 | -0.625 | -0.236 |
| gwl_manual_fluctuation_m | 2.25 | 3.28 | 3.95 | 2.95 |
| gwl_manual_fluctuation_m_state_year_z | -0.211 | 0.159 | 0.569 | -0.064 |
| gwl_manual_window_median_depth_m | 3.81 | 5.79 | 4.69 | 8.43 |
| gwl_manual_window_median_depth_m_state_year_z | -0.178 | 0.0298 | -0.564 | -0.135 |
| gwl_manual_march_recession_depth_m | 5.15 | 7.79 | 3.48 | 24.6 |
| gwl_manual_march_recession_depth_m_state_year_z | -0.302 | -0.107 | -0.928 | -0.0502 |
| gwl_manual_pre_monsoon_trend_m_per_yr | -0.025 | -0.19 | 0.125 | 0.601 |
| gwl_manual_post_monsoon_trend_m_per_yr | -0.05 | -0.255 | -0.525 | -0.275 |
| gwl_telemetric_pre_monsoon_depth_m | 7.2 | 9.47 | 14.7 | 18.6 |
| gwl_telemetric_pre_monsoon_depth_m_state_year_z | -0.209 | -0.0916 | -0.169 | -0.0984 |
| gwl_telemetric_post_monsoon_depth_m | 4.57 | 4.44 | 11.6 | 9.06 |
| gwl_telemetric_post_monsoon_depth_m_state_year_z | -0.254 | -0.474 | -0.358 | -0.184 |
| gwl_telemetric_fluctuation_m | 2.06 | 3.17 | 2.68 | 0.875 |
| gwl_telemetric_fluctuation_m_state_year_z | -0.139 | 0.213 | -0.0137 | -0.284 |
| gwl_telemetric_window_median_depth_m | 5.73 | 7.1 | 12.8 | 13.9 |
| gwl_telemetric_window_median_depth_m_state_year_z | -0.266 | -0.401 | -0.0412 | -0.0668 |
| gwl_telemetric_march_recession_depth_m | 7.27 | 8.57 | 15 | 16.6 |
| gwl_telemetric_march_recession_depth_m_state_year_z | -0.249 | -0.357 | -0.0519 | -0.0386 |
| gwl_telemetric_pre_monsoon_trend_m_per_yr | -0.0252 | -0.33 | -0.144 | 0.237 |
| gwl_telemetric_post_monsoon_trend_m_per_yr | -0.112 | -0.237 | -0.265 | 0.375 |
| worldcover_cropland_share | 0.416 | 0.521 | 0.621 | 0.72 |
| worldpop_density_per_km2 | 330 | 381 | 351 | 277 |
| imd_monsoon_jjas_total_mm | 1.14e+03 | 1.18e+03 | 767 | 693 |
| imd_water_year_total_mm | 1.51e+03 | 1.4e+03 | 1e+03 | 854 |
| imd_water_year_anomaly_pct | -3.91 | 1.51 | 7.16 | 4.14 |
| imd_monsoon_anomaly_pct | -4.75 | -4.14 | 7.61 | -2.45 |
| years_since_prior | 2 | 2 | 2 | 2 |

## 4. prior_published_category coverage (ADR-0019 D1, approved dates)

| state year | Critical | MISSING | Over-Exploited | Safe | Semi-Critical |
|---|---|---|---|---|---|
| Kerala 2022 | 0 | 80 | 0 | 0 | 0 |
| Kerala 2023 | 0 | 57 | 0 | 0 | 0 |
| Kerala 2024 | 2 | 0 | 0 | 58 | 13 |
| Kerala 2025 | 2 | 0 | 0 | 72 | 13 |
| Madhya Pradesh 2022 | 0 | 10 | 0 | 0 | 0 |
| Madhya Pradesh 2023 | 0 | 5 | 1 | 11 | 0 |
| Madhya Pradesh 2024 | 4 | 1 | 21 | 156 | 40 |
| Madhya Pradesh 2025 | 2 | 0 | 15 | 90 | 24 |
| Odisha 2022 | 0 | 112 | 0 | 0 | 0 |
| Odisha 2023 | 0 | 0 | 0 | 123 | 2 |
| Odisha 2024 | 0 | 0 | 0 | 189 | 4 |
| Odisha 2025 | 0 | 0 | 0 | 164 | 5 |
| Rajasthan 2022 | 0 | 24 | 0 | 0 | 0 |
| Rajasthan 2023 | 3 | 0 | 33 | 0 | 2 |
| Rajasthan 2024 | 4 | 0 | 51 | 3 | 4 |
| Rajasthan 2025 | 6 | 0 | 48 | 2 | 6 |

Prior vs current class (T <= 2024):

| prior \ class (T<=2024) | Safe | Semi-Critical | Critical | Over-Exploited |
|---|---|---|---|---|
| Critical | 0 | 2 | 10 | 1 |
| MISSING | 240 | 20 | 5 | 24 |
| Over-Exploited | 0 | 1 | 2 | 103 |
| Safe | 536 | 4 | 0 | 0 |
| Semi-Critical | 1 | 62 | 2 | 0 |

## 5. Strongly correlated predictor pairs (|Spearman| >= 0.8, T <= 2024, excluding a column and its z-score)

| a | b | spearman |
|---|---|---|
| gwl_manual_pre_monsoon_depth_m | gwl_manual_window_median_depth_m | 0.81 |
| gwl_manual_pre_monsoon_depth_m | gwl_manual_march_recession_depth_m | 0.83 |
| gwl_manual_pre_monsoon_depth_m_state_year_z | gwl_manual_window_median_depth_m_state_year_z | 0.81 |
| gwl_manual_pre_monsoon_depth_m_state_year_z | gwl_manual_march_recession_depth_m_state_year_z | 0.87 |
| gwl_manual_post_monsoon_depth_m | gwl_manual_window_median_depth_m | 0.93 |
| gwl_manual_post_monsoon_depth_m | gwl_manual_march_recession_depth_m | 0.94 |
| gwl_manual_post_monsoon_depth_m_state_year_z | gwl_manual_window_median_depth_m_state_year_z | 0.92 |
| gwl_manual_post_monsoon_depth_m_state_year_z | gwl_manual_march_recession_depth_m_state_year_z | 0.86 |
| gwl_manual_window_median_depth_m | gwl_manual_march_recession_depth_m | 0.95 |
| gwl_manual_window_median_depth_m_state_year_z | gwl_manual_march_recession_depth_m_state_year_z | 0.90 |
| gwl_telemetric_pre_monsoon_depth_m | gwl_telemetric_post_monsoon_depth_m | 0.81 |
| gwl_telemetric_pre_monsoon_depth_m | gwl_telemetric_window_median_depth_m | 0.90 |
| gwl_telemetric_pre_monsoon_depth_m | gwl_telemetric_march_recession_depth_m | 0.89 |
| gwl_telemetric_pre_monsoon_depth_m_state_year_z | gwl_telemetric_window_median_depth_m_state_year_z | 0.87 |
| gwl_telemetric_pre_monsoon_depth_m_state_year_z | gwl_telemetric_march_recession_depth_m_state_year_z | 0.87 |
| gwl_telemetric_post_monsoon_depth_m | gwl_telemetric_window_median_depth_m | 0.93 |
| gwl_telemetric_post_monsoon_depth_m | gwl_telemetric_window_median_depth_m_state_year_z | 0.80 |
| gwl_telemetric_post_monsoon_depth_m | gwl_telemetric_march_recession_depth_m | 0.88 |
| gwl_telemetric_post_monsoon_depth_m_state_year_z | gwl_telemetric_window_median_depth_m_state_year_z | 0.94 |
| gwl_telemetric_post_monsoon_depth_m_state_year_z | gwl_telemetric_march_recession_depth_m_state_year_z | 0.87 |
| gwl_telemetric_window_median_depth_m | gwl_telemetric_march_recession_depth_m | 0.95 |
| gwl_telemetric_window_median_depth_m | gwl_telemetric_march_recession_depth_m_state_year_z | 0.80 |
| gwl_telemetric_window_median_depth_m_state_year_z | gwl_telemetric_march_recession_depth_m | 0.80 |
| gwl_telemetric_window_median_depth_m_state_year_z | gwl_telemetric_march_recession_depth_m_state_year_z | 0.94 |

Full matrix: `data/audit/level7c/eda/spearman_predictors_2022_2024.csv`.

## 6. WorldCover vintage used per target year (latest published <= C(T))

| target_year | 2020.0 | 2021.0 | none |
|---|---|---|---|
| 2022 | 0 | 0 | 226 |
| 2023 | 237 | 0 | 0 |
| 2024 | 0 | 550 | 0 |
| 2025 | 0 | 449 | 0 |

No WorldCover map was published by C(2022) = 2021-03-31, so 2022 rows have no cropland share.

## 7. GWL_ONLY_SENSITIVITY

Same 1462 rows in the same order as GWL_IMD_PRIMARY: True. It drops 5 IMD columns and has 28 predictors. The two tables are never pooled.

## 8. Dictionary roles

| role | columns |
|---|---|
| FEATURE | 28 |
| QUALITY | 9 |
| AUDIT_ONLY | 7 |
| ID | 4 |
| FEATURE_PENDING_AVAILABILITY | 4 |
| GROUP | 1 |
| TARGET | 1 |
| ADR_BLOCKED | 1 |
| STATUS | 1 |

