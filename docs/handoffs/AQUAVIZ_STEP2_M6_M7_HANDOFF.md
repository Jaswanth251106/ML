# Step 2 Implementation Handoff — M6 Official Labels & M7 Geographic Quality

- **Roadmap Step:** Step 2 of 5 (follows Step 1 / `ADR-0017`).
- **Status:** **READY FOR AUTHORIZATION — NOT STARTED**
- **Prerequisite Authority:** Requires explicit user authorization and confirmed single-writer session ownership per `AGENTS.md` and `ADR-0013` before editing any code, data, or M6/M7 artifacts.
- **Governing Contract:** `docs/decisions/ADR-0017-step1-approved-pilot-prediction-contract.md` (initial pilot: H12, certified `BLOCK` units in Madhya Pradesh, Odisha, Rajasthan; Tier A separate from Tier B; nationwide M0–M12 goals preserved).

---

## 1. Objective of Step 2
Resolve verified M6 official label defects and M7 geographic linkage/polygon gaps so that certified assessment-unit labels and polygons are audit-clean before Step 3 (environmental readiness) and Step 4 (H12 feature table). **Never fabricate labels or invent missing geographic identities.**

---

## 2. Mandatory Scope & Work Packages

### 2.1 Deterministic Parser Defect Fix (Already Verified in M6/M7 Review)
- **Target:** `7` wrapped unit-name defects in `CGWB-BLOCK-2023` documented in `data/audit/final_review_20261204/wrapped_name_defects_2023.csv` (first part of wrapped block name attached to previous row).
- **Action:** Fix the parser/merge handling for those `7` records against the original source PDF/annexure evidence, regenerate the clean M6 merge, and verify zero regression on existing `33,459` four-class primary records.

### 2.2 Deferred Scientific Decisions Requiring Explicit Evidence Review & Eligibility Rules
Per `ADR-0017`, **none** of the following may be silently auto-corrected or auto-included; each requires primary-source verification, an explicit eligibility decision, and a documented exclusion or correction rule:
1. **Rajasthan 2023 Conflicting Units (`5` units):** Compare state vs. national CGWB 2023 tables; record exact source conflict and either resolve with authoritative primary evidence or keep quarantined/excluded.
2. **Madhya Pradesh 2025 `Shahgarh` / `Chachoda` Cases:** Verify `Shahnagar` (Panna) vs. `Shahgarh` (Sagar) and `Chachoda` against MP-2025 state recharge tables and CGWB-BLOCK-2025; document exact identity rule.
3. **Eleven (`11`) `EVIDENCE_FAVOURS` Source Rows:** Inspect the underlying source evidence for each of the `11` rows; either certify with primary evidence or formally exclude.
4. **Proposed Urban-Unit Correction Overlay (`80` rows):** Inspect `data/audit/offline_followup/urban_unit_correction_overlay.csv` (all currently `PROPOSED_NOT_APPLIED`); validate polygon/point-in-polygon evidence for urban units before any application, and keep `URBAN_AREA` separate from `BLOCK` Tier A.
5. **Tamil Nadu `TALUK` / `FIRKA` Unit-System Alignment & Polygons:** Keep `FIRKA` (`2,400` rows, `2020`/`2022`) and `TALUK` (`2023–2025`) strictly separate. Do not promote TN `TALUK` (`678` `UNIT` rows in `forecasting_row_plan.csv`) into Tier A unless certified taluk polygons are acquired/verified and cross-checked.
6. **Kerala Assessment-Unit Geographic Integration:** Integrate Kerala official GEC labels (`2020–2025`) and verify/certify Kerala assessment-unit identities and polygons (`0` rows currently in `forecasting_row_plan.csv`) without fabricating missing unit codes.
7. **Historical Polygon-Vintage Equivalence:** Evaluate the Bharat Maps 2017 block polygons applied to 2020–2025 labels (`M6_M7_FINAL_INDEPENDENT_REVIEW.md` §7), including rows upgraded from `HISTORICAL_GEOMETRY_REVIEW`. Document boundary-change risks (splits/merges/renames) and flag any units with unverified 2017-to-2020..2025 equivalence.

### 2.3 Refresh `forecasting_row_plan.csv` (Label/Geography Eligibility Only)
- Re-run the M6/M7/row-plan audit **read-only against environmental checkpoints** to reflect any newly certified labels/polygons, while preserving:
  - `C(T) = 31 March T-1` (H12) and verified `label_posted` dates.
  - Strict separation of Tier A (`BLOCK` certified polygons) vs. Tier B (`DISTRICT_ONLY`) vs. excluded/quarantined rows.
  - Explicit distinction between *label/geography-eligible candidates* and *actual H12 feature-matched training rows* (which remain Step 4).

---

## 3. Non-Negotiable Constraints & Guardrails
- **Do NOT** modify `data/checkpoints/*.sqlite`, `data/processed/groundwater/reconciled_five_state_v1_20261209_v1/`, `data/processed/evapotranspiration/`, or collector configs.
- **Do NOT** run India-WRIS API collection, OCR outside authorized scope, Step 3 environmental exports, or Step 5 model training.
- **Do NOT** modify `MILESTONES.md` or `config/project.json` without independent verification (`ADR-0013`) and explicit user authorization.
- **Single-writer & verification:** Implementation session writes Step 2 code/audits and a Step 2 implementation report; a separate fresh verification session reviews against `AGENTS.md` / `ADR-0013` before Step 3 begins.
