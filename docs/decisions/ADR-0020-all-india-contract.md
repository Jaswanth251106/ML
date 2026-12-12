# ADR-0020 — ALL-INDIA prediction contract (H12)

- **Status:** APPROVED 2026-12-12 by the operator (ALL-INDIA Level 2 brief: "ADR-0020 (APPROVED)"). Drafted 2026-12-12 in ALL-INDIA Level 1. Implemented for the dataset in `allindia_l2/` (Level 2); no model code uses it yet.
- **Supersedes on approval:** ADR-0017 §1 decision 3 (MP/OD/RJ pilot scope) and ADR-0019 D1 (one label-derived input only), for the all-India work. Every other ADR-0017 and ADR-0019 rule stays in force, including the 2026-12-12 ADR-0019 note (IMD gridded rainfall is judged by observation date).
- **Depends on:** `config/label_availability_approved.json` (with its `allindia` block), `docs/handoffs/ALLINDIA_L0_DATA.md` (tiers), `docs/handoffs/ALLINDIA_L1_RULES.md`.

## 1. Target

- **Class:** the official four-class GEC category of assessment unit `u` (`Safe`, `Semi-Critical`, `Critical`, `Over-Exploited`) at the reference date 31 March T, as published, after the Step 2 v2 corrections.
- **Target years:** T = 2022, 2023, 2024, 2025.
- **Unit:** each state's **own official unit type** for that year (BLOCK, TALUK, MANDAL, TEHSIL, FIRKA, DISTRICT, UT, …), as printed in the official source. No unit is re-cut to another system, and no district fallback is used for a sub-district unit.
- **Saline:** a unit published as `Saline` (or with a saline/poor-quality qualifier) carries a separate tag `is_saline`. Saline is not a fifth class:
  - a row whose published category is Saline only has no four-class target. It is excluded from fitting and from the four-class metrics, and counted in its own table;
  - a row with a four-class category and a saline qualifier keeps its target and the tag.

## 2. Cutoff

`C(T) = 31 March T-1`. Every input must have been observable or published on or before C(T) (rules in §3). Training rows follow ADR-0017: for a held-out target year T*, a row (u, T_train) may be fitted only if its own label was available on or before C(T*).

## 3. Allowed inputs

| Input | Gate |
|---|---|
| Environmental observations: groundwater levels, IMD gridded rainfall, station rainfall, ET once validated | **Observation date ≤ C(T)** |
| `prior_published_category` | ADR-0019 D1: the latest eligible label A* < T of the same certified unit with approved availability ≤ C(T); otherwise `MISSING` |
| `prior_published_soe_pct` | The published stage of extraction (%) of the same assessment A* that supplies `prior_published_category`; `MISSING` if that assessment printed no numeric value |
| `prior_distance_to_boundary_pct` | `prior_published_soe_pct` minus the nearest GEC class boundary (70, 90, 100 %), signed; `MISSING` when the SoE is missing |
| `prior_soe_change_pct` | `prior_published_soe_pct(A*)` minus the published SoE of the next earlier eligible assessment A** < A*, also available ≤ C(T); `MISSING` if either is missing |
| Static covariates (population, land cover, well counts, …) | **Publication date ≤ C(T)** (ADR-0019 D3 registry); else the latest earlier vintage, else `MISSING` |
| `state` | ADR-0019 D2 (one-hot; per-state metrics) |

- The four `prior_*` names are an explicit allowlist. Each is computed at the row's own cutoff `C(T_train)` for training rows, never at C(T*).
- `MISSING` is a level, never imputed from a later assessment.
- **Coverage warning:** national compilations before 2023 print no numeric SoE for most units (Level 0 §7: 0 % in 2017/2020/2022, 23.5 % in 2023). The three numeric priors will be mostly `MISSING` until a 2023+ assessment is the prior.

## 4. Forbidden inputs

- The **target-year** category, SoE, extraction, draft, recharge, resource or any other figure of the assessment for T.
- All ADR-0017 prefixes for every column not in the §3 allowlist: `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, `future_*`.
- The ADR-0019 D1 deny list still applies: prior age (`years_since_prior`, `T - A*`), any category other than A*'s (the A** **category**; only its SoE enters, through `prior_soe_change_pct`), neighbour, district or state aggregates of categories or SoE, category transitions, target or unit encodings.
- Any covariate copied from a GEC report or its annexures, other than the §3 priors.
- Station counts as predictors (Level 7C: quality columns only).
- The gate in code must accept exactly the §3 names and keep rejecting the rest, with a unit test for each deny pattern.

## 5. Tiers

| Tier | Definition (ALLINDIA_L0_DATA §5) | States/UTs today |
|---|---|---|
| A | Certified unit polygons and groundwater observations | 25 |
| B | Certified unit polygons, no groundwater observations | 2 (Lakshadweep, Sikkim) |
| C | No certified assessment-unit polygons | 9 (AP, Delhi, Goa, Gujarat, Ladakh, Maharashtra, Puducherry, TN, Telangana) |

- **Tiers are never pooled in one metric.** Every reported number belongs to exactly one tier.
- A model may be fitted per tier, or fitted on several tiers if the operator approves it separately, but its results are always reported per tier.
- A tier assignment is recorded per state and year in the dataset manifest before any training. A state changes tier only through a new data release, never after results are seen.

## 6. Evaluation

1. **Selection:** nested cross-validation grouped by district (`district_lgd_code`): outer folds for the estimate, inner grouped folds for tuning, on the development years. The rule (candidates, metric, tie-break, "must beat persistence") is written, committed and hash-pinned before any training, as in Levels 4 and 7D.
2. **Leave-one-state-out check:** each state held out in turn, reported per state. It must say that the state indicator is unseen there (ADR-0019 D2). It is a check, not a selection criterion.
3. **2025:**
   - **Sealed** for every state except Madhya Pradesh, Odisha and Rajasthan. Not read before the one-shot test.
   - For MP, OD and RJ, 2025 was scored in Level 4. It is reported only as **"previously seen once"**, never as a held-out test.
4. **Frozen prospective test:** the next official assessment (GWRA 2026, or whichever comes next). The model, its code hash and its predictions are committed before that assessment is published. It is scored once.
5. **No nationwide accuracy claim** until the frozen prospective test has been scored (CLAUDE.md).

## 7. Metrics

Reported per tier, and within a tier per state and per year, next to every baseline:

- macro-F1, balanced accuracy, accuracy;
- per-class precision and recall, with Critical and Over-Exploited recall always shown, and their support (a recall on fewer than 10 rows is marked not reportable);
- confusion matrix;
- **change detection** on rows with a prior: precision, recall and PR-AUC for "category differs from the prior";
- **near-boundary results:** the same metrics on rows whose `|prior_distance_to_boundary_pct|` is at most 5 points, where the SoE is known;
- **baselines:** majority, state-majority and persistence (prior category; state-majority when no prior), scored on exactly the same rows.

No R². No invented accuracy thresholds.

## 8. Open points for the operator (before approval)

1. **Kerala 2025 has been seen.** The Level 7D backtest scored the Kerala supplement on 2025 (87 rows). Under §6.3 as drafted Kerala 2025 counts as sealed. Recommendation: treat Kerala 2025 as "previously seen once" too.
2. **Numeric priors weaken ADR-0019 D1**, which allowed the category only. The three SoE inputs are closer to "the values that define the class" (CLAUDE.md), but from an earlier assessment published before C(T). Approving §3 is an explicit operator decision.
3. **Label availability decisions** in ALLINDIA_L1_RULES §4 decide how many rows have any prior. Above all: the 2017 date, and whether the 2023 national release (1 Dec 2023) counts.
4. **Unit-type changes between years** (for example Sikkim: 6 units in 2023, 38 in 2024; J&K: 20 in 2023, 149 in 2024) give no prior under the exact same-unit rule. This is intended.

## Note — 2026-12-12: operator rulings after the ALL-INDIA final audit

Recorded by the session that carried out the decisions. Evidence: `docs/milestone_reports/ALLINDIA_FINAL_AUDIT.md`, `docs/handoffs/ALLINDIA_L5_DELIVERY.md` §0.

1. **The 2025 result is labelled "one-shot, not blind".** Sealed class counts were seen in Level 2.
2. **Kerala 2025 = SEEN_ONCE** (resolves §8.1). The Level 4 SEALED figures already include Kerala's rows. The selected model's per-row 2025 predictions were not saved, so the result cannot be re-split. Kerala's own block (SEALED, n = 104): macro-F1 rf|none 0.564 vs persistence 0.974 (`reports/allindia_l4_test_results.json`).
3. **Near-boundary margin: 10 points is primary; 5 points is a sensitivity** (amends §7, which said 5). `allindia_l2.rules.NEAR_POINTS = 10` stays. Reports give both margins.
4. **A Saline prior is no four-class prior (`MISSING`)** (amends §3).
   - It is applied where results are produced from now on: v3 serving (`predict.prior_at`), where Tiers A/B then abstain with status `ABSTAIN_SALINE_PRIOR` and the reason (operator decision 2026-12-12, second ruling), and the v3 map.
   - The Level 2 release `level2_20261212`, the Level 4 results and the frozen 2026 predictions were built with Saline as a level. They are **not rebuilt**: they are pinned or frozen, and a rebuild needs a new release.
   - A future Level 2 release must apply the ruling in `rules.prior_features`.
5. **Package decision (POST HOC, after the 2025 result).** v3 returns the last published four-class category (persistence) in every tier.
   - Tier A adds the rf|none change-risk score 1 − P(prior class), raw. Evidence: change PR-AUC 0.376 vs 0.071 (development) and 0.173 vs 0.080 (2025 SEALED).
   - The pre-committed Level 4 rule had selected rf|none for Tier A. This deviation is recorded, not hidden.
   - The frozen 2026 file keeps rf|none's category as `predicted_category` and persistence as `baseline_persistence`. The one-shot 2026 score reports both.
6. `.venv_graphify` is exempt from `verify_m0` and the source scans, exactly like `.venv_ml`.
7. The Level 1 open decisions keep their conservative defaults:
   - 2017 availability stays UNKNOWN;
   - the 2023 national release date is not applied;
   - Kerala/Sikkim 2023 keep the posting rule.
