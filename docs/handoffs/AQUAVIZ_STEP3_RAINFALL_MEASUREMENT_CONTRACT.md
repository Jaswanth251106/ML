# Step 3 Report D — Rainfall Measurement Contract

**Date:** 2026-12-10 (IST) | **Scope Audited:** `36,354,512` MP + OD + RJ `COMPLETE` rows (`step3_rainfall_qa_summary.json`)

## 1. Observed Products (`unit = "mm"`, `stationType = "Surface Water"`)
| `datatypeCode` | Description | Mode | Rows (MP+OD+RJ) | Zeros (`0.0`) | Negatives | Contract Ruling |
|---|---|---|---:|---:|---:|---|
| **`MPS`** | `MANUAL-Rainfall - SRG(Standard Rain Gauge)` | Manual (`1,623,057`) + Telemetric (`1,084,303`) | **2,707,360** | 2,396,282 | 0 | **PRIMARY APPROVED DAILY SERIES** (explicit `0.0 mm` dry days; dedup overlapping district-alias rows per `(station, date)`) |
| **`GPC`** | `GPRS-Rain acumm (Daily)` | Telemetric | **11,995,778** | 10,493,893 | 0 | **NEEDS RESET/INTERVAL RULE** (running/accumulated daily counter; cannot sum raw rows) |
| **`GPR`** | `GPRS-Rainfall by Telemetry` | Telemetric | **10,971,256** | 10,170,349 | **16** | **NEEDS INTERVAL/NEGATIVE QA** (sub-daily telemetry; `16` negatives) |
| **`MPM`** | `INSAT-Rainfall by Telemetry` | Telemetric (`6,261,351`) + Manual (`92,311`) | **6,353,662** | 5,009,313 | **336** | **NEEDS INTERVAL/NEGATIVE QA** (`336` negatives) |
| **`IPC`** | `INSAT-Rain acumm` | Telemetric (`4,245,835`) + Manual (`79,918`) | **4,325,753** | 3,353,752 | 0 | **NEEDS RESET/INTERVAL RULE** (accumulated counter) |
| **`MPA`** | `MANUAL-Rainfall - ARG(Automatic Rain Gauge)` | Manual (`676`) + Telemetric (`27`) | **703** | 535 | 0 | Negligible (`703` rows; keep separate) |

## 2. Zero-Day & Missing-Day Rules
- India-WRIS `MPS` explicitly records `0.0 mm` (`88.5%` of `MPS` rows are `0.0`), so a verified `0.0 mm` day counts as **observed**, while an absent date is **missing** (never zero-filled).
- Duplicate `(stationCode, date, datatypeCode)` rows in H12 (`164,917` MP, `88,680` OD, `217,164` RJ for `MPS`) arise from multi-agency/district-alias window overlap and must be deduplicated at `(stationCode, date)` before counting observed days.
