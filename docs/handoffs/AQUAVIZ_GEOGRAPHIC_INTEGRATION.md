# AquaViz geographic integration design

Date 2026-12-06. REVIEW PENDING. Code: `offline_preparation/geography/hierarchy.py`. Existing M7 outputs are reused.

## Hierarchy
State -> District -> Assessment unit (typed) -> Observation location. Unit type is part of identity (BLOCK, MANDAL, TALUK,
FIRKA, ...). Types are never converted into each other. A district-level feature attached to a unit is labelled
DISTRICT_ONLY and is never a verified join (matches the existing Tier A / Tier B split).

## Four states
| State | Assessment units in the labels | Note |
|---|---|---|
| Madhya Pradesh, Odisha | unit type blank in all records | block-level units by report; type must come from official sources |
| Rajasthan | BLOCK 302, MANDAL 1, blank 1,811 | |
| Tamil Nadu | FIRKA 2,404, blank 3,271 | taluk vs firka systems coexist |

## Tamil Nadu ambiguity (operator decision needed)
Taluk and firka verdicts are different assessment systems. The existing M8 build trains on taluk series only and excludes
2,400 firka/alternate-system records. The schema supports both as separate experiments (`assert_same_unit_type` refuses a
mixed training set). Decision: which unit type is the TN training geography, and whether firka gets its own experiment.

## Join rules implemented
Official unit ID > exact name inside the district with the same unit type > fuzzy (never verified) > district only. A label
without a unit type cannot establish identity by name (ambiguous). Audits: duplicate identities, shared IDs, a name in several
districts, missing coordinates, unknown unit types.

## Required identifiers / gaps
Official unit IDs are absent for every four-state label record. Unit-name changes across years, boundary versions
(Bharat Maps 2017 blocks vs later) and unverified station coordinates remain governed by the M7 audits
(`data/audit/m7/`); only 2,712 of 7,786 pilot labels have a certified unit polygon. No coordinates or boundaries were created.
