# M8 real feature readiness

Implementation handoff, 2026-12-04/05 IST. **Status: REVIEW PENDING, EXPERIMENTAL.** This session wrote the build below,
so it needs a separate review. **No model was trained.** Counts come from
`data/processed/ml_features/real/feature_readiness_report.json`.

## 1. Prediction task
Screen an assessment unit's official category for assessment year Y from groundwater observations between
**1 April Y-1 and 31 March Y**. This is same-water-year screening, **not forecasting**. The 31 March basis follows the
dated "as on 31.3" statements (2023, 2025) and the water-year basis for other years; it is **not yet approved**.
The official assessment itself uses water-table fluctuation, so these features are close to one of its inputs. Stage of
extraction and category are never features.

## 2. Funnel
| Step | Labels |
|---|---:|
| 1. Verified primary four-class (nationwide) | 33,459 |
| 2. In the four pilot states | 7,786 |
| 3. Pilot with verified unit identity | 3,911 |
| 4. Pilot with certified unit polygon | 2,712 |
| Pilot primary records considered | 10,353 |
| Passing label rules (verified, TN taluk only, year ≥ 2022, district verified) | 4,287 |
| 5. Unit-level GWL features | 870 |
| District-level GWL features (includes the 870) | 2,605 |
| 6–7. Rainfall, or GWL + rainfall | **0** |
| 8–9. ET, or all three | **0** |
| 10. Rows with an observation after the cutoff | 0 |

## 3. Tiers
| | Tier A (unit polygon) | Tier B (district approximation) | Tier C (excluded) |
|---|---:|---:|---:|
| Examples | 870 | 1,735 | 7,748 |
| Unique unit keys | 480 | 756 | – |
| Districts | 93 | 127 | – |
| 2022 / 2023 / 2024 / 2025 | 231 / 459 / 153 / 27 | 356 / 637 / 483 / 259 | – |
| Safe / Semi-Critical / Critical / Over-Exploited | 540 / 70 / 25 / 235 | 741 / 200 / 109 / 685 | – |

Tier A and B rows are disjoint in `training_examples.csv` and must not be pooled without a separate resolution study.

### By state and year (Safe / SC / Critical / OE)
| Tier | State | Year | Safe | SC | Crit | OE | Total |
|---|---|---|---:|---:|---:|---:|---:|
| A | Madhya Pradesh | 2022 | 0 | 2 | 0 | 1 | 3 |
| A | Madhya Pradesh | 2023 | 146 | 40 | 3 | 20 | 209 |
| A | Madhya Pradesh | 2024 | 0 | 2 | 0 | 0 | 2 |
| A | Odisha | 2022 | 136 | 3 | 0 | 0 | 139 |
| A | Odisha | 2023 | 159 | 4 | 0 | 0 | 163 |
| A | Odisha | 2024 | 60 | 2 | 0 | 0 | 62 |
| A | Odisha | 2025 | 26 | 1 | 0 | 0 | 27 |
| A | Rajasthan | 2022 | 5 | 4 | 6 | 74 | 89 |
| A | Rajasthan | 2023 | 4 | 6 | 8 | 69 | 87 |
| A | Rajasthan | 2024 | 4 | 6 | 8 | 71 | 89 |
| B | Madhya Pradesh | 2022 | 3 | 6 | 0 | 6 | 15 |
| B | Madhya Pradesh | 2023 | 61 | 17 | 2 | 6 | 86 |
| B | Madhya Pradesh | 2024 | 3 | 5 | 0 | 4 | 12 |
| B | Odisha | 2022 | 128 | 3 | 0 | 0 | 131 |
| B | Odisha | 2023 | 112 | 2 | 0 | 0 | 114 |
| B | Odisha | 2024 | 83 | 1 | 0 | 0 | 84 |
| B | Odisha | 2025 | 29 | 0 | 0 | 0 | 29 |
| B | Rajasthan | 2022 | 33 | 16 | 16 | 145 | 210 |
| B | Rajasthan | 2023 | 34 | 15 | 15 | 143 | 207 |
| B | Rajasthan | 2024 | 33 | 15 | 19 | 143 | 210 |
| B | Tamil Nadu | 2023 | 70 | 41 | 25 | 94 | 230 |
| B | Tamil Nadu | 2024 | 63 | 31 | 15 | 68 | 177 |
| B | Tamil Nadu | 2025 | 89 | 48 | 17 | 76 | 230 |

## 4. Exclusions (Tier C, first failing reason)
| Reason | Records |
|---|---:|
| TN firka alternate-system verdicts (four-class 2,332 + Saline 68) | 2,400 |
| TN other non-taluk series (2020/2022 firka national list and similar) | 2,259 |
| No station with pre- and post-monsoon readings in the district | 1,682 |
| Year 2020: history before the cutoff is incomplete | 917 |
| District identity not verified | 323 |
| Saline (national-list system) | 128 |
| Duplicates, quarantines, not verified | 39 |

For Tier A there are further losses: 2,240 label-eligible rows have no certified polygon and 1,177 have a polygon but no
qualifying station.

## 5. Linkage rules
- Tier A: station inside the certified Bharat Maps 2017 block polygon. Tier B: inside the current district polygon,
  with `units_sharing_district_features` recorded. Never nearest-polygon.
- A station counts only with a pre-monsoon (April–June) and a post-monsoon (October–December) reading in the window.
- Features are the median across stations. Year-on-year change compares the same station and month. Four Tier A rows
  lack it; it is left empty.
- Some units rest on a single station (`gwl_station_count` minimum 1).

## 6. Split readiness (plan only: `models/experimental_baseline/split_plan.json`)
| Concern | Fact |
|---|---|
| Class is confounded with state | Unit-level Odisha: 381 of 391 Safe. Rajasthan: mostly Over-Exploited. |
| Tier A later-year test | 2025 has 26 Safe and 1 SC: unusable. 2024 (153) has only 8 Critical |
| Tier B later-year test | 2025: 259 rows, 17 Critical, no Rajasthan or MP |
| Leave Odisha out | Only two classes present |
| Spatial folds | Grouped by district; no district or unit crosses a fold. Critical per Tier A fold: 0–9 |
| Temporal splits | The same units appear in earlier and later years by design |

The data supports an exploratory comparison. It does **not** support a reliable estimate of Critical recall at unit level,
or any nationwide statement.

## 7. Training gate
`model3_classification/experiments/train_baseline.py --train` refuses without `config/m9_training_approval.json`
(label, mapping and cutoff approval plus the dataset hash). Verified: it exits 2 today. It contains a state-majority
comparator, majority dummy, logistic regression, random forest and histogram gradient boosting, weighted and
unweighted. **The model-fitting path has never run:** scikit-learn is not installed (new dependency, to be justified and
installed in an isolated environment on approval). Confidence intervals are not implemented.

## 8. Files, dependencies, commands
Created: `level4_features/real/` (builder), `level4_features/tests/test_real_features.py`,
`model3_classification/experiments/train_baseline.py` (and package `__init__.py` files),
`data/processed/ml_features/real/` (9 files), `data/audit/final_review_20261204/`,
`models/experimental_baseline/split_plan.json`, three reports in `docs/handoffs/`.
No existing file was modified. No new dependency (shapely was already in `.venv_geo`). The synthetic M8 outputs are untouched.

```powershell
.venv_geo\Scripts\python.exe -B level4_features\real\build_real_features.py
.venv_geo\Scripts\python.exe -B -m unittest level4_features.tests.test_real_features -v
.venv\Scripts\python.exe -B model3_classification\experiments\train_baseline.py --plan
```

## 9. Open items
1. Independent review of this build.
2. Approve cutoff, label snapshot, mapping snapshot.
3. Rainfall: complete, export and verify India-WRIS, or authorise another daily product.
4. More groundwater: export M3, verify units for the state monthly series, define telemetry sign rules.
5. `MILESTONES.md` was not edited (a collector reads project status); the status above should be recorded by its owner.
