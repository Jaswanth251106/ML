# Step 3 Report E — Rainfall Coverage & 80% / 90% / 95% Threshold Analysis

**Date:** 2026-12-10 (IST) | **Source:** [step3_rainfall_sensitivity_80_90_95.csv](file:///e:/classification/data/audit/step3_env_readiness_20261210/step3_rainfall_sensitivity_80_90_95.csv)

## 1. H12 Observed-Days Sensitivity for Primary Daily `MPS` (SRG)
Denominator = `365` days (`292` = 80%, `329` = 90%, `347` = 95%):

| State | Target Year | `MPS` Total Stations | `>=80%` (`>=292d`) | `>=90%` (`>=329d`) | `>=95%` (`>=347d`) |
|---|---|---:|---:|---:|---:|
| **Madhya Pradesh** | 2022 | 300 | 195 | **154** | 146 |
| **Madhya Pradesh** | 2023 | 340 | 167 | **153** | 141 |
| **Madhya Pradesh** | 2024 | 209 | 118 | **99** | 73 |
| **Madhya Pradesh** | 2025 | 177 | 149 | **144** | 133 |
| **Odisha** | 2022 | 134 | **105** | **38** | 12 |
| **Odisha** | 2023 | 127 | 78 | **75** | 74 |
| **Odisha** | 2024 | 90 | 81 | **80** | 80 |
| **Odisha** | 2025 | 90 | 74 | **71** | 71 |
| **Rajasthan** | 2022 | 371 | 350 | **328** | 328 |
| **Rajasthan** | 2023 | 372 | 350 | **350** | 350 |
| **Rajasthan** | 2024 | 374 | 364 | **349** | 349 |
| **Rajasthan** | 2025 | 379 | 296 | **296** | 292 |

## 2. Recommendation
- **Retain `>=90%` observed days as PROVISIONAL** for `MPS` (pending operator approval), as it preserves `99–154` stations/yr in MP, `71–80` in OD (`2023–2025`), and `296–350` in RJ.
- **Key sensitivity finding:** In **Odisha 2022**, `90%` drops `MPS` stations from `105` (`80%`) to `38` (`95%` drops to `12`). Step 4/5 should run an `80%` sensitivity variant to test Odisha `2022` spatial bias.
