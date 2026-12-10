# ADR-0017 — Step 1 Approved Initial Pilot Prediction Contract (AquaViz Model 3)

- **Status:** **APPROVED BY OPERATOR FOR INITIAL PILOT** (2026-12-10 IST), subject to documented scientific quality gates in Steps 2–4.
- **Scope:** Step 1 of 5 in the completion roadmap. **Does NOT alter** original M0–M12 milestone definitions or acceptance criteria in `MILESTONES.md`, and **does NOT modify** `config/project.json`, checkpoints, datasets, collectors, or source code.
- **Preserved Prior Step 1 Evidence:**
  - `docs/handoffs/AQUAVIZ_STEP1_PREDICTION_OBJECTIVE_REVIEW.md`
  - `docs/handoffs/AQUAVIZ_STEP1_PREDICTION_CONTRACT_PROPOSED.md`
- **Relates to:** `PROJECT_SCOPE.md`, `DATA_POLICY.md`, `ADR-0013` (verification workflow), `data/audit/offline_followup/forecasting_specification.json`, `docs/handoffs/M6_M7_FINAL_INDEPENDENT_REVIEW.md`, `docs/handoffs/M8_ENVIRONMENTAL_DATA_QUALITY.md`.

---

## 1. Operator-Approved Initial Pilot Design (9 Decisions)

1. **Prediction Objective:** Predict the official four-class GEC groundwater assessment category (`Safe`, `Semi-Critical`, `Critical`, `Over-Exploited`) for assessment unit $u$ at target reference date `31 March T`. Future groundwater status classification only—no groundwater-depth regression or extraction-percentage regression.
2. **Forecast Horizon:** **H12** (12-month-ahead forecasting), with prediction cutoff $C(T) = \text{31 March } T-1$, preceding 12-month environmental look-back (`1 April T-2 .. 31 March T-1`), and target assessment years **`2022–2025`** where official target dates and evidence permit (`2020` excluded; `2021` absent in national assessment series).
3. **Initial Geographic Scope:** Certified `BLOCK` assessment-unit subsets in **Madhya Pradesh, Odisha, and Rajasthan**. The **`2,614`** label/geography-eligible `BLOCK` rows (`1,033` MP + `836` OD + `745` RJ in `data/audit/offline_followup/forecasting_row_plan.csv`) are retained as **candidates only**; actual feature-matched H12 training eligibility remains to be established in Step 4.
4. **Geographic Evidence Tiers:** Keep **Tier A** (exact assessment-unit matching on certified polygons) strictly separate from **Tier B** (district-level approximation, `4,322` `DISTRICT_ONLY` rows). Never combine their training examples or evaluation metrics without a separately approved method.
5. **Environmental Inputs:**
   - **Groundwater (GWL):** Mandatory (`reconciled_five_state_v1_20261209_v1` `28,207,703` rows + NWDP manual).
   - **Rainfall (RF):** Included in the intended primary `GWL + RF` model, subject to Step 3 source-quality and coverage validation.
   - **Evapotranspiration (ET):** Not mandatory for the initial pilot (`319,173` five-state rows preserved = `292,069` four-state + `27,104` Kerala, ending `2025-06-30`) until its physical quantity, unit, and temporal coverage are validated.
6. **Rainfall Completeness:** Keep the proposed **`>=90%` observed-days threshold provisional**. Step 3 must validate it against the actual rainfall observation contract. **Never treat missing days as zero.**
7. **Label Availability & Leakage Rules:**
   - Future target labels $y_{u,T}$ are **not** required to be published before $C(T)$, but may only be used for model fitting once published.
   - Historical labels used as predictors in the separate persistence baseline must satisfy `label_posted <= C(T)`.
   - Chronological backtesting for held-out target year $T^*$ must restrict training rows $(u, T_{\text{train}})$ to `label_posted(T_train) <= C(T*)`.
   - Forbidden predictors: `official_*`, `stage*`, `extraction*`, `resource*`, `recharge*`, `category*`, `label*`, `future_*`.
8. **Evaluation:** Use leakage-controlled district-grouped geographic holdouts and chronological holdouts, reporting **Macro-F1**, **Balanced Accuracy**, per-class precision and recall, **Critical recall**, **Over-Exploited recall**, confusion matrices, state/unit-type breakdowns, and available baselines (Majority, State-majority, Persistence). Do not use $R^2$ or invent accuracy thresholds.
9. **Nationwide Objective:** Preserve the original nationwide expansion goal (`Contract B`). This initial pilot approval does not alter the acceptance criteria of the original M0–M12 milestones.

---

## 2. Unresolved Scientific Validation Requirements (Gates Before Training)

Approval of the pilot design **does not** certify data readiness. The following remain open and must pass in Steps 2–4:
1. **GWL Datum & Mode Separation (Step 3/4):** Enforce strict separation of `GGZ`/`HGZ` depth (`27,021,999` rows) vs. `MS4`/`MSL` elevation (`1,185,704` rows), `Manual` (`371,221` rows) vs. `Telemetric` (`27,836,482` rows), and exclude/flag `627` `CONFLICT_FLAGGED` Rajasthan rows; enforce `>=4` readings and pre/post-monsoon pair gate (`ABSTAIN_INSUFFICIENT_DATA` otherwise).
2. **Rainfall Source-Quality & Threshold Validation (Step 3):** Export `rainfall.sqlite` (`57,565,887` saved obs), resolve `55` `REVIEW_REQUIRED` windows, verify accumulation/reset intervals on SRG/accumulated/telemetry series, and empirically validate the provisional `>=90%` observed-days gate.
3. **ET Semantics (Step 3 / Optional):** Verify unit and actual-vs-reference ET meaning before enabling ET features.
4. **Actual H12 Feature-Matched Counts (Step 4):** Exact H12 training/evaluation row counts per class and state remain **UNKNOWN** until Step 4 builds the H12 feature table (and must satisfy class-support checks before training).

---

## 3. Deferred Scientific Decisions (Explicitly NOT Approved for Automatic Inclusion in Step 1)

Assigned to **Step 2 (M6/M7)** for independent evidence review, explicit eligibility decisions, and documented exclusion/correction rules:
- Rajasthan 2023 conflicting official label units (`5` units).
- Madhya Pradesh 2025 `Shahgarh` / `Chachoda` cases.
- Eleven (`11`) `EVIDENCE_FAVOURS` source rows.
- Proposed urban-unit correction overlay (`data/audit/offline_followup/urban_unit_correction_overlay.csv`, `80` rows, `PROPOSED_NOT_APPLIED`).
- Tamil Nadu `TALUK` / `FIRKA` unit-system alignment and polygon certification (`0` certified polygons currently).
- Kerala assessment-unit geographic integration (`0` rows in `forecasting_row_plan.csv` currently).
- Unverified historical polygon-vintage equivalence (Bharat Maps 2017 boundaries applied to 2020–2025 labels).
