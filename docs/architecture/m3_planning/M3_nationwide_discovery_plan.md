# M3 Nationwide Geographic Discovery Plan (groundwater level, India-WRIS)

- **Status:** PROPOSED (offline). M3 is **NOT STARTED**. No request in this plan has been made.
- **Author:** Claude Code (implementation agent). **Reviewer:** OpenAI Codex.
- **Date:** 2026-12-02.
- **Prerequisites before any request:**
  - M2 COMPLETED after independent verification (Codex's latest verdict on M2 Revision 4 is FAIL;
    see `M3_api_budget_authorization_proposal.md` §1);
  - explicit user authorization of a numbered budget phase;
  - the pre-live corrections PL-1 to PL-8 (`docs/handoffs/M3_implementation_report.md` §7).
- **Planning code:** `level1_groundwater/src/m3_planning.py`.
- **Dry run:** `level1_groundwater/plan_m3.py` → `docs/architecture/m3_planning/dry_run/`.

## 1. What is known now (local evidence only)
All figures come from the M2 sample checkpoint `data/checkpoints/groundwater_m2_sample.sqlite`. It was
opened read-only, and its SHA-256 `ed1730a8…5ae7` was unchanged before and after.

| Level | Source evidence | Known | Status |
|---|---|---|---|
| State/UT list | `/masterState/StateList`, attempt 2 (OK, 32 records) | 32 entries, codes 01–15, 17–20, 22–29, 41–43, 45, 47 | VERIFIED once (2026-12-02) |
| District lists | `/masterDistrict/getDistrictbyState` | Tamil Nadu (22): 41 district IDs; Rajasthan (20): 65 district IDs | 2 of 32 VERIFIED; **30 UNCHECKED** |
| Agency lists | `/masterAgency/AgencyListInAnyCase` | district IDs 133112 (Coimbatore), 384 (Jaipur), 108116 (JAIPUR) | 3 of 106 VERIFIED; **103 UNCHECKED**; the rest cannot be enumerated yet |
| Request triples | registry rows that are VERIFIED and can be sent exactly as spelled | 5 | — |
| Unresolved padded spellings | — | 0 | — |
| Legacy pilot pairs | Recycle Bin snapshot, never imported | 0 imported | not used by M3 |

Registry status: **INCOMPLETE**. Nothing here supports a national claim.

### Observations that shape the plan (evidence, not assumptions)
1. **Two district-ID schemes.**
   - *Rajasthan:* 65 IDs carry only 34 distinct names. 31 names appear twice: a title-case spelling
     with an old-style ID (e.g. `368 Ajmer`) and an upper-case spelling with a `108xxx` ID (e.g.
     `108101 AJMER`).
   - *Tamil Nadu:* 41 IDs carry 35 names. 6 names appear twice with the *same* spelling (e.g.
     `407` and `133118` Cuddalore).
   - Altogether, 74 of 106 district rows share a name with another row.
2. **Agency lists differ between the two IDs of one district.** `384 Jaipur` lists CGWB only;
   `108116 JAIPUR` lists CGWB and Rajasthan GW. Agency lists must therefore be requested **per
   district ID**, never per name.
3. **The data endpoint takes names, not IDs.**
   - Two IDs with the same exact spelling become **one** request. That request covers both IDs, and
     whether it returns both IDs' data is UNVERIFIED.
   - Spellings that differ only in letter case are **two** requests, unless a VERIFIED alias with
     archived evidence exists. One exists today: Tamil Nadu / Coimbatore / CGWB.
   - In January 2024, Jaipur/CGWB and JAIPUR/CGWB were both independently confirmed empty.
4. **The state list has 32 entries.** India currently has 36 states and union territories.
   - No entry resembles Ladakh, Lakshadweep, Mizoram or Sikkim.
   - Dadra & Nagar Haveli is listed alone, without Daman & Diu (the two were merged in 2020).
   - Codes 16, 21, 30–40, 44 and 46 are absent.

   Whether the source holds groundwater data for these areas under other names is **UNKNOWN**. The
   audit will list them as "not in the source state list"; nothing will be inferred about them.

## 2. Discovery tasks (durable identity and status)
A discovery task is one master-endpoint request.
- **Identity:** `task_id = sha256("discovery|<kind>|<canonical JSON payload>")[:24]`, built with the
  exact payloads of `api_contract.master_payload_*` (`m3_planning.task_id`). The same task always has
  the same ID across runs, invocations and checkpoints.
- **Status:** derived only from the attempt ledger (`attempts.kind`, `attempts.json_body`,
  `attempts.classification`):

| Status | Meaning | May the plan rely on it? |
|---|---|---|
| `VERIFIED` | An archived OK response; its rows are in the registry | yes |
| `SOURCE_EMPTY_CONFIRMED` | At least `empty_confirm_attempts` (2) separate archived no-data responses, and no OK | yes: the district has no agency; nothing to request |
| `SOURCE_EMPTY_UNCONFIRMED` | Exactly one documented no-data response | **no**: needs a second, independent confirmation |
| `CONFLICTING_RESPONSES` | OK and no-data responses for the same task | no: operator review |
| `INCONSISTENT` | An OK response with records, but no registry rows | no: operator review |
| `UNCERTAIN` | Reserved or uncertain attempt; the outcome is unknown and stays charged | no: startup recovery first |
| `FAILED` | Only error outcomes so far | no: retry in a later authorized phase |
| `UNCHECKED` | Never requested | no |

Tasks are only enumerated from what has been discovered:
- district-list tasks for the states in the state list;
- agency-list tasks for the district IDs in a verified district list.

Agency-list tasks for districts of states whose district list is unknown are reported as
**UNKNOWN**, not invented (`discovery_summary.agency_list_tasks_unknown`).

## 3. Workflow
Each phase runs only under its own numbered user authorization (see the budget proposal). Each phase
starts with startup recovery and ends with `status`, `verify` and an offline `plan_m3.py` dry run
whose output is attached to the phase report.

1. **Phase A: state list and district lists.**
   - Refresh the state list once. The 2026-12-02 list is evidence for that date; a refresh shows
     whether it has changed.
   - Request the district list of every state whose task is not `VERIFIED`: 30 today.
   - A state whose district list returns the no-data envelope is not "empty". It raises a
     `DiscoveryError` and is reviewed, never assumed to have no districts.
2. **Phase B: agency lists, per district ID.**
   - Request every agency list whose task is not `VERIFIED` or `SOURCE_EMPTY_CONFIRMED`.
   - Request a second, independent confirmation for every `SOURCE_EMPTY_UNCONFIRMED`.
   - The exact count is computed offline after phase A (`discovery_budget`) and authorized before
     phase B starts.
3. **Registry review (offline).**
   - Recompute tasks, the coverage matrix and the manifest.
   - Report:
     - case-variant groups (requested separately);
     - shared-name ID groups (one request covers several IDs: UNVERIFIED);
     - padded spellings (UNRESOLVED, never trimmed);
     - districts with confirmed-empty agency lists;
     - every task that is not `VERIFIED`.
4. **Alias evidence (optional, inside collection).** For case-variant groups, the first collected
   month of both variants is compared offline. Identical bodies (SHA-256) or identical record
   sets can support a new VERIFIED alias entry. It is added by hand to
   `config/groundwater_request_aliases.json`, with its attempt UIDs, its scope (state, agency,
   district variants) and a review note. Until then both variants are requested, and duplicate
   observations are removed at export by observation identity (`observations.dedupe`).
5. **Manual and telemetric availability.** These are not discoverable from master endpoints, which
   have no mode dimension. They are observed per record (`dataAcquisitionMode`) in the historical
   availability probes and in collection (`M3_historical_availability_plan.md`).

## 4. Missing, failed and unresolved combinations
| Case | Recorded as | Effect on the plan | Effect on coverage |
|---|---|---|---|
| State with no verified district list | `DISTRICTS_UNDISCOVERED` | nothing planned | UNKNOWN |
| District with an unverified agency list | `excluded_unknown_geography` | nothing planned | UNKNOWN |
| District with a confirmed-empty agency list | `SOURCE_EMPTY_CONFIRMED` | nothing to request | "source lists no agency" (not data coverage) |
| Padded source spelling | `excluded_unresolved_spellings` | not requested | UNRESOLVED_SPELLING |
| Case variants without a verified alias | `unverified_variant_groups_kept` | each requested | each its own coverage |
| Same spelling, several IDs | `source_district_ids` on one request | one request | coverage attributed to the name; ID split UNVERIFIED |
| Legacy pilot rows | `LEGACY_UNVERIFIED` | never planned | counted only |
| Conflicting or inconsistent discovery | task status | nothing planned from it | review |

## 5. Resumability
- **Durable record.** Discovery checkpoints are the M3 collection checkpoint's own tables:
  `geo_*` for the registry rows and `attempts` for the ledger. Every response is archived as a
  `.body` file with a `.meta.json` sidecar.
- **Task-level resume.** Because a task's status is derived from the ledger by payload, a resumed
  phase skips every task already `VERIFIED` or `SOURCE_EMPTY_CONFIRMED`. This needs the driver
  correction PL-3: the current `cmd_discover` re-requests the state list in every invocation, fetches
  agency lists only for districts named on the command line, and stops the whole run at the first
  failing task.
- **Crash recovery.** The M2 ledger rules apply unchanged:
  - reserve before send, so an interrupted attempt stays charged;
  - an attempt left `RESERVED` becomes `UNCERTAIN`, or `RECOVERED_*` from its sidecar;
  - the retry deadline is persisted.

## 6. Coverage matrix
`m3_planning.coverage_matrix` produces four levels. Columns are listed in
`M3_coverage_audit_specification.md`.

| Level | What it shows |
|---|---|
| State | district-list status, districts known, agency-list status counts, request triples, triple-days by class, geography status |
| District (per source ID) | agency-list status, agencies, IDs sharing its name, `DISCOVERED` or `UNKNOWN` |
| Request triple | source district IDs, days by coverage class, provisional days |
| Triple-month | days by class, month status, provisional days |

The guard (`completeness_claim`) returns `NO_NATIONWIDE_CLAIM` with every blocking reason. Even with
perfect evidence it returns at most `COMPLETE_FOR_SOURCE_LISTED_GEOGRAPHY[_PROVISIONAL]`, with the
caveat that the source list is not proof of national coverage.
