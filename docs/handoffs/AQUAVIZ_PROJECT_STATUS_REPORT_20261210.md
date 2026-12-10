# AquaViz Model 3 — Project Status Report

**Date:** 10 December 2026, 13:00 IST
**Purpose:** where the whole project stands, what is finished, what blocks the model, and what to decide next.
**Basis:** live checkpoints (read-only), `MILESTONES.md`, and the Step 1–3 reports and independent verifications written on 10 December.
Nothing was changed to produce this report.

---

## 1. Summary

1. **Data collection is essentially finished** for the five states (Madhya Pradesh, Odisha, Rajasthan, Tamil Nadu,
   Kerala), January 2020 to late 2026: about **87 million India-WRIS records** gathered over 7 days and roughly
   186,000 API requests.
2. **No model has been trained yet.** The prediction target and pilot design were approved today (ADR-0017). Label
   and geography work (Step 2) and environmental data checks (Step 3) passed independent review **with
   conditions**. Feature building (Step 4) has not started.
3. **The first model will be a pilot**, not nationwide: about **2,183 block-level examples in Madhya Pradesh,
   Odisha and Rajasthan**, predicting the official category 12 months ahead from groundwater levels and rainfall.
4. **The biggest risks** are a small and unbalanced label set (few Critical units), class strongly tied to state,
   a gap-retry left half-finished this morning, and the fact that **nothing in the repository is committed or
   backed up**.

---

## 2. What the project is

A classifier that predicts a groundwater assessment unit's official category — **Safe, Semi-Critical, Critical or
Over-Exploited** — from environmental observations (groundwater level, rainfall, optionally evapotranspiration).
Labels come only from official CGWB/state Ground Water Estimation Committee assessments. Official
extraction-stage values are never used as inputs (to avoid leakage).

**Approved pilot contract (ADR-0017, 10 Dec):**

| Item | Decision |
|---|---|
| Target | Official 4-class category at 31 March of year T |
| Horizon | 12 months ahead: features from 1 April T-2 to 31 March T-1 |
| Target years | 2022–2025 |
| Geography | Certified block units in MP, OD, RJ (Tier A); district approximation (Tier B) kept strictly separate |
| Inputs | Groundwater level (mandatory), rainfall (if it passes quality gates); ET off until its meaning is verified |
| Metrics | Macro-F1, balanced accuracy, per-class precision/recall, Critical and Over-Exploited recall, confusion matrix, geographic and chronological hold-outs, against majority / state-majority / persistence baselines |

---

## 3. Data collected (India-WRIS, 1 Jan 2020 onward)

| State | Groundwater readings | Rainfall observations | Evapotranspiration |
|---|---:|---:|---:|
| Madhya Pradesh | 7,022,065 | 9,441,356 | 98,583 |
| Odisha | 5,521,172 | 9,655,151 | 58,020 |
| Rajasthan | 5,521,039 | 17,258,005 | 63,822 |
| Tamil Nadu | 9,005,240 | 16,454,999 | 71,644 |
| Kerala | 2,140,436 | 4,756,376 | 27,104 |
| **Total** | **29,209,952** | **57,565,887** | **319,173** |

- Groundwater: verified readings in the checkpoint. The reconciled export used by Step 3
  (`reconciled_five_state_v1_20261209_v1`) holds **28,207,703** accepted rows from 28,343 stations in 165 districts,
  with 627 Rajasthan rows quarantined as conflicts.
- Rainfall: about 170 districts; ET: about 165 districts, ending 30 June 2025.
- Also available offline: NWDP bulk files (94 million groundwater, 11.4 million rainfall rows); only 123,306
  manual groundwater rows are conditionally usable.
- Effort: 81,745 groundwater requests (3–10 Dec) and 103,970 rainfall requests (4–10 Dec), at the approved
  0.5 + 0.5 requests per second.

### Gaps still open

| Dataset | Gap windows | Where | Cause |
|---|---:|---|---|
| Groundwater | 551 at the end of collection | Rajasthan 233, Odisha 202, MP 63, TN 52, Kerala 1 | India-WRIS returned nothing then data on re-ask (310), a server error on `GGZ` (72), or repeated pages (most of the rest) |
| Rainfall | 55 | Tamil Nadu 50, Kerala 5 | Repeated pages even at one-day windows |

Full list: `data/audit/collection_gaps_20261210.csv`. **498 of the groundwater gaps are in the three pilot
states**, so they matter for the pilot; the 55 rainfall gaps are outside the pilot.

---

## 4. Labels and geography (Step 2 — conditional pass)

| Item | Count |
|---|---:|
| Official label rows, 5 states, 2022–2025 | 8,870 |
| Eligible certified block rows (pilot) | **2,183** — MP 994, OD 836, RJ 353 |
| Removed from the 2,614 pilot candidates | 431 (414 geometry review, 17 conflicts or duplicates) |
| Kerala certified block rows (outside pilot) | 416 |
| Tamil Nadu certified polygons | 0 (taluk/firka layers not available) |

Conditions from the independent review:

- Block polygons are the **2017** Bharat Maps vintage applied to 2022–2025 labels; boundary changes since 2017
  cannot be fully ruled out. This caveat must travel with every result.
- Rajasthan 2023 has 5 units with conflicting official evidence, and MP 2025 has 3; all are excluded until adjudicated.
- 80 urban units are handled by a separate overlay; none enter the pilot.

**Expected class balance problem** (from the earlier exploratory baseline): Odisha units are almost all Safe and
Rajasthan units mostly Over-Exploited, so the model could learn "which state" instead of "which condition". Critical
examples are few, so a reliable Critical-recall estimate may not be possible at block level.

---

## 5. Environmental data quality (Step 3 — conditional pass)

Usable for the pilot, with restrictions:

- **Groundwater:** use depth readings (`GGZ`/`HGZ`) only; check sign per agency instead of taking absolute
  values (a few positive depths exist); keep Manual and Telemetric wells as separate variants; keep elevation
  readings (`MS4`/`MSL`) separate.
- **Rainfall:** use `MPS` manual rain-gauge data as the primary series (0 mm = dry day; missing days are not zero);
  at least 90% observed days, with an 80% sensitivity test.
- **ET:** disabled; what it physically measures has not been confirmed.

Defects that must be fixed before Step 4:

1. The QA script flags all elevations above 500 m as outliers — wrong for plateau regions (372,777 rows).
2. Rainfall has **3,767 station-days with two different values** in one MP-2022 sample; duplicates need a
   conflict-aware rule, not simple removal.
3. The rainfall export was cut off at 09:52 today: all 7 Rajasthan export files are truncated. The source data in
   the checkpoint is intact; the export just needs to be rerun offline.
4. The 2025 window needs a 366-day (leap year) denominator; tests need to cover these fixes.

---

## 6. Milestone status

`MILESTONES.md` is out of date: it still shows M3 IN PROGRESS and M4–M12 NOT STARTED, although groundwater, rainfall
and ET collection have run to the end of their queues and Steps 1–3 of the new roadmap are done. Its owner should
update it; the 5-step roadmap is tracked separately in `docs/handoffs/AQUAVIZ_STEP*` and ADR-0017.

| Area | Real state |
|---|---|
| M3 groundwater collection | Queue finished 9 Dec; gap retry interrupted (see section 7) |
| M4 rainfall collection | Queue finished 10 Dec 09:15; export truncated |
| M5 ET collection | Finished; meaning unverified |
| M6/M7 labels and geography | Step 2 conditional pass |
| M8 features | Not started under the approved contract (an older exploratory build exists, superseded) |
| M9–M12 training to packaging | Not started; scikit-learn not installed; no training approval file |

---

## 7. Operational issues found

1. **Interrupted gap retry.** The groundwater retry started at 09:46 stopped around 09:52 when the earlier Claude
   session ended. The checkpoint now shows run 477 as still `RUNNING`, **538 windows `RETRY_PENDING`** and 364
   `PENDING`, and no collector is alive. The rainfall retry never ran. The next groundwater run will close run 477
   and continue; until then the groundwater checkpoint is in a mid-retry state. Step 3's decision S3-D8 recommends
   **not** retrying the 55 rainfall windows.
2. **Collectors stopped by shutdowns and sign-outs** at least three times (8 Dec 16:24, 9 Dec 02:14 and 08:46), and
   by low memory several times (rainfall needs 1 GB free; the laptop often has under 0.7 GB with VS Code and the
   browser open).
3. **No version control in use.** The git repository has no commits; every file is untracked. There is no backup
   of code, configuration, checkpoints or raw archives outside E:. A disk failure would lose a
   week of collection.
4. **Many unreviewed changes** from the collection week (speed fixes, continuation budgets, verify interval set to
   "end of queue", Kerala additions) still await independent review.
5. Disk: 58.7 GB free on E:.

---

## 8. Recommended next steps

In order:

1. **Back up and commit.** Make a first commit of code, config and docs (data excluded), and copy
   `data/checkpoints` and `data/raw` to another drive.
2. **Settle the half-finished groundwater retry.** Either let one run finish it (pilot-state gaps are worth
   recovering), or record that it is abandoned. Do not retry the 55 rainfall windows.
3. **Rerun the rainfall export offline** (no API calls) to replace the truncated files.
4. **Decide the Step 3 items S3-D1 to S3-D4** (rainfall product, 90% gate, groundwater datum, Manual vs Telemetric).
5. **Fix the four Step 3 defects**, then start Step 4: build the H12 feature table for the 2,183 pilot rows.
6. **Approve and install scikit-learn** in an isolated environment, write `config/m9_training_approval.json`,
   and train the baselines (majority, state-majority, persistence) before any real model.
7. **Update `MILESTONES.md`** and have the independent session review the collection-week changes.

---

## 9. Open decisions for the team

| Decision | Options |
|---|---|
| Groundwater gap retry | finish it / abandon and document |
| Step 3 S3-D1 – S3-D8 | see `AQUAVIZ_STEP3_DECISION_REGISTER.md` |
| Rajasthan 2023 and MP 2025 label conflicts | adjudicate or keep excluded |
| Kerala (416 certified rows) | add to the pilot or keep for later |
| Tamil Nadu | find taluk polygons or stay with district approximation |
| ET | confirm its definition with NWIC or leave out |
| Training dependency | approve scikit-learn in a separate environment |
