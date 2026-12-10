# AquaViz Model 3: offline follow-up status (M6/M7 quality correction and forecasting readiness)

- **Date:** 2026-12-06.
- **Session:** Claude Code implementation session.
- **Status:** REVIEW PENDING. `MILESTONES.md` was not changed, nothing was committed, no model was trained, and no OCR was run or installed.

**Companion reports:**
- `docs/handoffs/AQUAVIZ_URBAN_UNIT_IMPACT_AUDIT.md`: Task A.
- `docs/handoffs/AQUAVIZ_TARGETED_OCR_PLAN.md`: Task B.
- `docs/handoffs/AQUAVIZ_FUTURE_FORECASTING_SPECIFICATION.md`: Task C.

## 1. Starting point

**Existing code:**
- `offline_preparation/`: label inventory, geography hierarchy, leakage rules, metrics and training gates. 22 tests.
- The M6 labels, the M7 crosswalk and identity registry, and the M8 Tier A/B/C feature tables.

**Known problems:**
- 47 `*_URBAN` crosswalk rows typed BLOCK.
- OCR outputs absent.
- Official GEC unit IDs absent.
- Same-year (H0) feature cutoff.

## 2. What was implemented (all new, inside `offline_followup/`, standard library only)

| Module | Purpose |
|---|---|
| `common.py` | Paths, streaming CSV reader, atomic writers |
| `unit_identity.py` | Unit-type resolution with evidence grades A/B/C, identity status, coverage |
| `label_review.py` | Stage/category recomputation, arithmetic checks, conflict groups (typed key), threshold proximity, district spelling variants, cross-source agreement |
| `urban_units.py` | Urban evidence registry (7 verified quotes), overlay (`PROPOSED_NOT_APPLIED`), idempotent apply, collision and training-type checks |
| `ocr_plan.py`, `ocr_workflow.py` | Page inventory, priority manifest, render/OCR command builders, TSV parser, candidate extraction (never approved), comparison with existing labels |
| `run_ocr.py` | Gated OCR runner. Refuses without `config/ocr_approval.json`, project-local tools and ≥3 GiB RAM. Only a dry run was executed (198 P1 page jobs) |
| `forecasting.py` | Cutoffs, label availability by posting date, row plan, target deduplication, temporal and spatio-temporal splits |
| `feature_eligibility.py` | Assessment timeline, horizon alternatives, GWL/rainfall/ET eligibility, leakage, separation and identity checks, Wilson intervals, class support, readiness (never self-approving) |
| `run_followup.py` | Runner for the steps `ocr, identity, review, forecast, urban, ocrmanifest`. Refuses below 2 GiB free RAM |

**No new dependencies.** OCR tools are assessed only; see the OCR plan.

**Outputs** are in `data/audit/offline_followup/`; logs are in `logs/offline_followup/`. No original M6/M7/M8 file was changed.

## 3. Results (from the final run)

**Unit identity (12,523 four-state records):**
- Unit type resolved: 12,523 of 12,523 (A 2,707, B 1,887, C 7,929).
- IDENTITY_VERIFIED: 5,534.
- UNIT_AS_PUBLISHED_PARENT_VERIFIED: 4,386.
- CANDIDATE: 2,200.
- UNRESOLVED: 403.
- **Official GEC unit IDs: 0.** None is published in the sources, and none was invented.

**Urban units:**
- 47 crosswalk rows: 13 confirmed, 6 supported, 21 review, 7 quarantined.
- All 80 label records: 26 / 19 / 21 / 14.
- M8 Tier A is unaffected. Tier B has 24 affected rows.
- The overlay adds no collisions.

**Label review:**
- Stage/category contradictions: 5 resolved by recomputation; 5 contradictions in RJ-2023 printed stages remain open.
- Arithmetic: 1 item, OD-2024 Tangarpalli, category unaffected.
- Conflict groups: 5 (11 records), all `EVIDENCE_FAVOURS`, awaiting the operator.
- Near-threshold records: 88.
- District spelling-variant groups: 153.
- RJ-2023 against CGWB-2023: 5 of 286 differ.

**OCR:**
- 75 documents and 1,542 pages without text (73 partly scanned, 2 image-only).
- P1: 46 documents, 198 targeted pages.
- OCR output is never an approved label.

**Forecasting:**
- H12 is recommended: cutoff 31 March T-1.
- 12,523 planned rows, 7,615 eligible.
- In every experiment, leakage, duplicate-target, type-mixing and geography checks report 0 problems.
- Critical support is insufficient for the BLOCK and TALUK tests.

## 4. Tests

| Suite | Tests | Result |
|---|---:|---|
| `offline_followup/tests` (new: 21 + 26) | 47 | **All pass** |
| `offline_preparation/tests` (existing) | 22 | **All pass** |
| **Total run in this session** | **69** | **0 failures, 0 new failures** |

Command: `.venv\Scripts\python.exe -B -m unittest discover -s offline_followup/tests -t .`

**Pre-existing failures not caused by this work (recorded earlier, not re-run here to protect RAM during collection):**
- the group-Y network-import test;
- the M0/M1 legacy checks in `tools/tests`.

## 5. Earlier follow-up brief: deliverable status

1. **OCR outputs:** none exist in the project. The plan, manifest and gated runner are ready; execution awaits approval.
2. **Unit-type completeness:** 100% resolved by evidence grade. 21 urban records still need review and 14 are quarantined.
3. **Official GEC unit IDs:** 0, because none is published.
4. **Conflicts:** typed-key false conflicts were removed (123 down to 0). 5 real groups remain, each with a favoured value, and the operator must decide.
5. **Cutoff proposal:** H12, with H0 and H24 documented.

## 6. Remaining issues and next steps

**Depend on the operator:**
- the RJ-2025 urban quarantine and the precedence rule;
- whether to apply the urban overlay as a versioned crosswalk;
- OCR tool installation and `config/ocr_approval.json`. The NSIS installer writes to the registry outside the project, so prefer the portable or extracted install described in the OCR plan;
- the horizon (H12 or H24);
- the label-availability evidence;
- RJ-2023 label precedence;
- whether Tamil Nadu trains on firka or taluk;
- handling of Critical;
- the label snapshot and training approval.

**Depend on collection** (deferred until collectors finish and RAM allows):
- rebuilding the M8 features with H12 windows;
- verifying rainfall missing-period handling and groundwater semantics on the full data.

**Verification:** an independent Claude Code session should review the three companion reports and rerun the tests (ADR-0013).

## 7. Live collection

**Not done in this session:**
- No collector was stopped, signalled or restarted.
- No STOP file, queue, lock, checkpoint, rate or budget was touched.
- No India-WRIS request or download was started.

**Checked read-only at the end of the session (2026-12-06):**
- Still running:
  - `collect_nationwide.py` (groundwater, three-state queue; started 09:13);
  - `collect_rainfall.py --parallel` (started 10:34);
  - `m3_collect.py` phase D for Odisha (another session's job; started 12:46).
- Free RAM was 2,319 MiB.
