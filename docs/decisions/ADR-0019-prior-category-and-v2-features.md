# ADR-0019 — Prior published category, explicit state, and v2 covariates (H12 feature contract v2)

- **Status:** APPROVED by the operator (2026-12-11, Level 7A decisions), with the condition below. Not yet implemented in model code.
- **Approval condition:** a prior category may be used only when its availability date is backed by a public release or an official citation, recorded in `data/audit/level7/label_availability_review.csv` with the source URL (`config/label_availability_approved.json`). An UNKNOWN date stays MISSING.
- **Amends:** ADR-0017 §1 decision 7 (forbidden predictors) for the H12 pilot only. Every other part of ADR-0017 stays in force.
- **Depends on:** the operator-approved dates in `config/label_availability_approved.json`, shown with their evidence in `data/audit/level7/label_availability_review.csv` (`tools/level7a_label_availability_review.py`).
- **Relates to:** ADR-0017, ADR-0018, `docs/handoffs/LEVEL4_IMPROVE_VALIDATE.md` (persistence beats every model), `docs/handoffs/LEVEL7A_CLEANUP_AND_RULES.md`.

## Context

ADR-0017 forbids every label-derived predictor (`category*`, `label*`, `official_*`, …). It allows a historical label only inside the separate persistence baseline, and only when `label_posted <= C(T)`. Levels 3 and 4 showed the effect: no environmental-input model beat persistence, and on the one-shot 2025 test persistence reached 95.3% accuracy (macro-F1 0.861) against 78.1% (0.558) for the packaged model. A forecaster working at the cutoff would in practice have the last published category, the state, and covariates that were already published. A model that may not see any of them cannot be compared fairly with persistence, and cannot show what environmental data adds on top of it.

## Decision (proposed)

### D1. Exactly one label-derived input: `prior_published_category`

For assessment unit `u` and target year `T`, with `C(T) = 31 March T-1` (ADR-0017):

```
prior_published_category(u, T) =
    official_category(u, A*)   where A* = max { A : A < T,
                                                availability(u, A) <= C(T),
                                                label(u, A) is eligible }
    MISSING                    if no such A exists
```

- **Value:** the official four-class GEC category (`Safe`, `Semi-Critical`, `Critical`, `Over-Exploited`) exactly as published, after the Step 2 v2 corrections. It is never a stage-of-extraction percentage, a resource or recharge figure, or any other number from the assessment.
- **availability(u, A):** the operator-approved `earliest_verified_availability` of that label. A label whose date is UNKNOWN (today: every 2017 and 2020 label) is never used, so it yields MISSING until the operator sets a date.
- **eligible:** same rules as Step 2 v2.
  - The unit is matched to the target unit by its certified `unit_identity` (the same block). There is no fuzzy name matching and no district fallback.
  - `CONFLICT_FLAGGED` and excluded labels yield MISSING.
- **Encoding:** the four categories plus an explicit `MISSING` level. MISSING is never imputed and never filled from a later year.
- **Strict allowlist:** the column name `prior_published_category` is the only exception to the forbidden prefixes. The following stay forbidden:
  - its age (`T - A*`);
  - a second-most-recent category;
  - neighbour, district or state aggregates of categories;
  - category transitions;
  - target or unit encodings.

### D2. Explicit state as a feature

`state` may be used as a one-hot input. It was already used implicitly through the state-majority baseline.

- Evaluation must keep the district-grouped geographic holdouts.
- Metrics must be reported per state.
- A state-held-out result, if one is reported, must say the state indicator is unseen there.
- This permission does not support any nationwide or unseen-state claim (CLAUDE.md: no nationwide accuracy claim until evaluated).

### D3. New environmental and demand-proxy covariates, gated on publication

New environmental and demand-proxy covariates may be used (for example population, irrigated or cropped area, well or pump counts, electricity, land use, night lights), but only when the vintage used was **published on or before C(T)**. That means the source's own release date, not just a reference period ending before C(T).

- Each covariate goes into a feature registry before it is built. The registry records:
  - source and issuing body;
  - vintage reference period;
  - publication date with its evidence (document and page, or catalogue entry);
  - unit and licence;
  - transformation.
- If the newest vintage was published after C(T), use the latest vintage published on or before C(T); otherwise the value is MISSING. No interpolation towards, or back-filling from, a later vintage.
- No covariate may be copied from a GEC assessment report or its annexures. The assessment's own extraction, draft, recharge and resource figures stay forbidden under `extraction*`, `recharge*`, `resource*` and `official_*`.
- Fetching any new source needs its own collection authorization (CLAUDE.md scope control). This ADR authorizes no download.

### D4. Everything else stays forbidden

- The ADR-0017 prefixes stay forbidden for every other column: `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, `future_*`.
- The label of the target year itself is never an input.
- Chronological backtests keep ADR-0017's training restriction `label_posted(T_train) <= C(T*)`.
- For a training row `(u, T_train)`, `prior_published_category` is computed at that row's own cutoff `C(T_train)`, never at `C(T*)`. A training row must not see a prior that was published after its own cutoff.
- The forbidden-column gate in code (`offline_preparation.modeling.gates` and the H12 builders) must accept exactly the D1 name and keep rejecting every other forbidden pattern. A unit test must show that `prior_category_age`, `category_prev2` and `label_x` are still rejected.

## Why D1 is not target leakage

Leakage means a feature carries information that would not be available at prediction time, or is derived from the target itself. D1 does neither:

1. **It is available at prediction time, by construction.** The gate `availability <= C(T)` uses verified public-availability dates. A forecaster working on 31 March T-1 could have downloaded that exact category from CGWB. The persistence baseline that ADR-0017 already approved uses the same information under the same gate. ADR-0019 only lets a model combine it with environmental inputs.
2. **It is not derived from the target.** The GEC category for year `T` is computed from that assessment's own extraction and recharge estimates for the water year ending 31 March T, all after C(T). The prior category comes from an earlier assessment `A* < T` with its own inputs. It is a lagged observation of the same series. This is the standard autoregressive input in forecasting, not a copy of `y(u,T)`.
3. **The values that define the class stay out.** CLAUDE.md forbids "official extraction-stage values that define the class". D1 admits the earlier published class only. It never admits the stage-of-extraction percentage, resource or recharge numbers, or anything from the target-year assessment.
4. **Dates are the only failure point, and they fail closed.** If a date were set too early, the feature would leak. For that reason:
   - D1 uses only operator-approved verified dates;
   - UNKNOWN dates give MISSING;
   - the Level 7A review lists every date and its evidence before anything is built.

## Consequences and risks (operator decision needed)

- **The availability dates decide whether D1 is useful at all.** Under the dates in force (`earliest_verified_availability`, catalogue posting), the first target year at which each label can serve as a prior is:

  | Label year | Date in use | First target year | Alternative earlier date (cover imprint, not a posting) | First target year |
  |---|---|---|---|---|
  | 2017 | UNKNOWN (proposed posting 2023-06-06) | 2025 | 2019-07-31 (PNM549 PDF p1 "July 2019") | 2021 |
  | 2020 | UNKNOWN (proposed posting 2023-06-07) | 2025 | 2021-06-30 (CGWB-NAT-2020 PDF p2 "June, 2021") | 2023 |
  | 2022 | 2023-06-07 (likely a bulk re-posting) | 2025 | 2022-10-31 (CGWB-NAT-2022 PDF p3 "October, 2022") | 2024 |
  | 2023 | 2024-02-20 (MP, OD, RJ) / 2025-01-10 (KL, TN) | 2025 / 2026 | — | — |

  With posting dates, `prior_published_category` is MISSING for every training target year from 2022 to 2024, so a model cannot learn to use it. With imprint dates it is present for 2023 and 2024. An imprint shows the document was printed, not that it was public. Accepting imprint dates would loosen ADR-0017's evidence standard, and that is the operator's call.
- **The 2025 test is spent.** Level 4 used it once. Any v2 model scored on 2025 is a development result, not an untouched test. A clean v2 test needs a new held-out target (for example the GWRA 2026 labels once published) or a new spatial holdout fixed in advance.
- **Success bar.** A v2 model is useful only if it beats persistence on the agreed held-out evaluation, including Critical and Over-Exploited recall. Matching persistence means the environmental inputs add nothing.
- **Gate code must change.** The forbidden-column gate needs an explicit one-name allowlist and tests, done under the implementation milestone that the operator authorizes after approving this ADR.

## Operator decisions (2026-12-11)

1. **D1–D4 approved**, with the evidence condition above.
2. **Availability dates** (`config/label_availability_approved.json`):

   | Label year | Approved date | Evidence |
   |---|---|---|
   | 2017 | UNKNOWN, so priors from 2017 stay MISSING | Candidate: PIB PRID 1705797, reportedly posted 2021-03-18, citing the 2017 results. Not readable by the implementation session, so not yet confirmed |
   | 2020 | 2022-01-31 | Economic Survey 2021-22 (released 31 Jan 2022), p. 236, cites the National Compilation 2020 |
   | 2022 | 2022-11-09 (replaces 2023-06-07; the June 2023 catalogue dates are a bulk re-posting) | PIB PRID 1874808, release of the 2022 report |
   | 2023–2025 | Step 2 v2 verified posting dates | CGWB catalogue |

3. **Prior-only rows:** the official 2017 and 2020 block labels for MP, Odisha and Rajasthan enter the pipeline as PRIOR-ONLY rows, never targets, mapped to the certified 2017 block polygons by the existing exact rules (`tools/level7a_prior_category_coverage.py`).
4. **Evaluation:** v2 model selection uses a rolling-origin backtest on target years 2023 and 2024. 2025 may be reported only as "previously seen once". The next untouched test is the next official assessment.

The open-question table under "Consequences and risks" was written before these decisions. The decisions above supersede it.

## Note — 2026-12-12 (operator ruling, ALL-INDIA Level 1): IMD gridded rainfall is judged by observation date

- **Ruling:** IMD 0.25° gridded daily rainfall is an **environmental observation**, not a D3 covariate. It is gated like groundwater levels: a value may be used for target year T only if its **observation date is ≤ C(T)** (31 March T-1). Its file or publication date is not tested.
- **Effect:** this closes the open D3 question recorded in Level 7B §7.1, Level 7C §7.1 and Level 7D §8.4 (`imd_publication_date_status = UNKNOWN_REQUIRES_OPERATOR_RULING_ADR0019_D3`). The water-year IMD columns (1 April T-2 .. 31 March T-1) satisfy the rule.
- **Still in force:** D3 continues to apply to demand-proxy and static covariates (population, land use, well counts and the like). They stay gated on their own publication date.
- **Not done by this note:** no feature table, dictionary or package was rebuilt. The Level 7C dictionary still carries `FEATURE_PENDING_AVAILABILITY` on the IMD columns. Promoting them is a rebuild that needs its own authorization.
