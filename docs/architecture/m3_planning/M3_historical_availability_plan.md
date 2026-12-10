# M3 Historical Availability Plan (2020-01-01 to the latest available observations)

- **Status:** PROPOSED (offline). M3 **NOT STARTED**. No request made.
- **Date:** 2026-12-02. **Author:** Claude Code. **Reviewer:** OpenAI Codex.

## 1. What is known now
| Question | Local evidence | Status |
|---|---|---|
| Earliest available year | One-day window Tamil Nadu / Coimbatore / CGWB, 2020-01-01: `VERIFIED_EMPTY` (2 confirmations). M1 asset GW05 (the legacy pilot's India-WRIS responses, Recycle Bin, not imported): 769,928 records dated 2020-01-01 … 2026-06-04 in 4 districts | the source has served 2020 data for some districts. Nationwide 2020 availability is **UNKNOWN**: one empty day and 4 pilot districts prove nothing about other districts or agencies |
| Data density | Coimbatore/CGWB: 6,696 records in 2024-01 and 6,276 in 2024-02; 7 pages of 1,000 each | observed for one district and agency only |
| Acquisition modes | All 13,012 exported sample rows are `Telemetric`; manual 0 | manual **not observed**; its availability is UNKNOWN |
| Empty windows | Jaipur/CGWB and JAIPUR/CGWB, 2024-01: both `VERIFIED_EMPTY` | per window only |
| Latest available date | not measured | UNKNOWN; the plan uses the last complete month |
| Late arrivals | not measured | UNKNOWN; handled by revisit rounds |

## 2. Date windows
Plan windows come from `request_planner.plan`, unchanged from M2.
- **Shape:** calendar-month windows, half-open `[start, end_exclusive)`, sent with inclusive whole-day
  API dates: `startdate = start`, `enddate = end_exclusive − 1 day`.
- **Leap years and month ends:** these are handled by the calendar. February 2020 and February 2024
  end on the 29th, February 2023 on the 28th (tested: `test_full_range_dates_leap_years_and_inclusive_end_dates`).
- **Tiling:** each request triple's windows tile the range exactly, with no gap or overlap
  (`validate_plan`). Windows of an earlier plan are never re-planned over (`_without_overlap`).
- **Start date:** `2020-01-01` (`PROJECT_START`; earlier dates are refused).
- **Bulk end date:** the **last day of the previous complete calendar month**
  (`planning_end(today, "LAST_COMPLETE_MONTH")`); 2026-11-30 for a plan made on 2026-12-02.
  - No bulk window is open-ended, so no bulk window can be marked verified while its period is still
    receiving observations.
  - The current partial month is collected only by revisit rounds
    (`M3_recovery_and_late_arrival_strategy.md`).
  - The current CLI already accepts an explicit end: `plan --end 2026-11-30`. Using it is an
    operating rule (PL-7).
- **Smaller windows:** when a window reaches `max_pages_per_window` (20 pages, i.e. 20,000 records)
  or the pagination evidence is inconsistent, the M2 collector splits it atomically into two halves
  by days, down to `min_window_days` (1). No window is planned smaller than a month in advance,
  because density is unknown and splitting is evidence-driven.
- **Window count:** 83 monthly windows per request triple for 2020-01 to 2026-11.

## 3. Manual versus telemetric
- The data API has **no acquisition-mode parameter**. One request returns every mode for its
  (state, district name, agency, dates).
- Mode is a per-record field (`dataAcquisitionMode`). Export writes `observations_manual.csv`,
  `observations_telemetric.csv` and `observations_unclassified.csv` separately (DATA_POLICY §4).
- So mode is **not** a manifest dimension. Planning one request per mode would duplicate every
  request and could not be sent anyway.
- Mode availability is an **observed** coverage dimension: per triple, mode and month, the audit
  reports whether records of that mode were observed. "No manual record observed" is never reported
  as "manual source-confirmed empty". The empty envelope is per request, not per mode.
- **Frequencies.**
  - Telemetric stations report several times a day. In the sample export, consecutive readings of
    the 64 telemetric stations were 6 hours apart in 12,916 of 12,948 intervals (Coimbatore/CGWB
    only).
  - Manual readings are expected to be a few campaign rounds a year. This is a widely published CGWB
    practice (e.g. January, pre-monsoon, August, November), **not verified** for India-WRIS.
  - Consequences:
    - a month with no manual record is normal and must not be read as missing data;
    - completeness for manual data is judged per year by campaign rounds, never per month;
    - month-level manual "gaps" are reported as observed counts only.

## 4. Historical availability probes (phase C, optional, separately authorized)
**Purpose:** to measure, before committing a bulk budget:
- whether 2020 data exist;
- whether manual readings appear;
- how many pages a month typically needs, so that the phase D (bulk) estimate rests on evidence.

**Design.** Computed offline after phase B; nothing is chosen by hand.
- For every (state, agency) pair in the verified registry, take one request triple: the one with the
  lowest source district ID that lists that agency.
- Collect two monthly windows for it, using the ordinary M2 collector with full pagination and empty
  confirmation:
  - `2020-01` (start of the project range; January is a manual campaign month in the CGWB practice
    above);
  - the last complete month.
- Probes are ordinary windows in the M3 collection checkpoint. Their evidence counts toward
  coverage, and they are never collected twice.

**Cost.** Two windows per (state, agency) pair.
- Each window costs 2 requests if empty, or 1 per page if it has data.
- Ceiling: `2 × pairs × max_pages_per_window` (20). Proposed cap: `2 × pairs × 8`, with a stop at
  the cap. The sample's densest month needed 7 pages.
- The exact pair count exists only after phase B.
- The sample registry alone has 4 (state, agency) pairs, which gives 8 windows and at most 64
  requests under the proposed cap.

**Outputs:** per probe window:
- status;
- pages;
- records;
- modes observed;
- the earliest and latest `dataTime`;
- records outside the window (`records_outside_window`).

## 5. Bulk collection (phase D, separately authorized)
- **Windows.** The manifest (`build_manifest`) lists every window with its stable ID and
  eligibility. Bulk collection runs state by state (or in batches of states), and each batch's scope
  is recorded before it starts (AGENTS.md "No overlapping downloads"):
  - scope ID: SHA-256 of the sorted window IDs;
  - states;
  - dates;
  - request budget.
- **Request estimate.** `estimate_requests` gives the minimum (one request per window), a ceiling
  without splits (windows × 20) and scenarios. Scenario inputs are assumptions until phase C
  measures them.
- **Illustration only (assumptions labelled).** Suppose:
  - the 30 undiscovered states had the sample's average of 53 district IDs per state;
  - 1.67 agencies per district ID were found, as in the 3 verified lists;
  - some IDs shared names, so roughly 2,000–2,800 request triples remained.

  The minimum would then be about 166,000–232,000 windows, i.e. requests. At the configured
  0.5 requests per second that is 92–129 hours before any extra pages, confirmations or retries.
  These numbers are **not evidence** and are not proposed as a budget. Phase D's budget is computed
  from the real manifest after phases A–C.
- **Latest available date.** The bulk plan stops at the last complete month. The newest data
  actually available is recorded as an observation: the latest `dataTime` per triple and mode.
  Coverage ends are reported per triple, never as one national end date.

## 6. Missing observations are never manufactured
- Records are stored exactly as received: raw bodies plus derived CSVs.
- Gaps stay gaps:
  - no interpolation;
  - no filling;
  - no carrying values forward;
  - no synthetic rows;
  - no inferring "zero" from "no record".
- An empty window is only the source's documented no-data envelope, confirmed twice
  (`SOURCE_CONFIRMED_EMPTY`). Any other outcome is FAILED, NEEDS_REVIEW or PENDING, never empty.
- Missing periods are *reported* (`missing_periods.csv` in the audit specification), never filled.
