# M3 offline planning dry run

- Planning version: `level1_groundwater m3-planning 0.3.0 (offline pre-collection development)`
- Planning date (`--today`): 2026-12-02
- Checkpoint (read-only, `immutable=1`): `E:\classification\data\checkpoints\groundwater_m2_sample.sqlite`
- Checkpoint SHA-256 before / after: `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7` / `ed1730a8c11173140b4a0d5fdeabbd6573afdd8880927cfbd0fc99ed1e175ae7`
- Network requests sent by this dry run: **0**
- Requests already in this checkpoint's ledger: 30

## Coverage claim

**NO_NATIONWIDE_CLAIM**

- state 01 Andhra Pradesh: DISTRICTS_UNDISCOVERED
- state 02 Arunachal Pradesh: DISTRICTS_UNDISCOVERED
- state 03 Assam: DISTRICTS_UNDISCOVERED
- state 04 Bihar: DISTRICTS_UNDISCOVERED
- state 05 Goa: DISTRICTS_UNDISCOVERED
- state 06 Gujarat: DISTRICTS_UNDISCOVERED
- state 07 Haryana: DISTRICTS_UNDISCOVERED
- state 08 Himachal Pradesh: DISTRICTS_UNDISCOVERED
- state 09 Jammu & Kashmir: DISTRICTS_UNDISCOVERED
- state 10 Karnataka: DISTRICTS_UNDISCOVERED
- state 11 Kerala: DISTRICTS_UNDISCOVERED
- state 12 Madhya Pradesh: DISTRICTS_UNDISCOVERED
- state 13 Maharashtra: DISTRICTS_UNDISCOVERED
- state 14 Manipur: DISTRICTS_UNDISCOVERED
- state 15 Meghalaya: DISTRICTS_UNDISCOVERED
- state 17 Nagaland: DISTRICTS_UNDISCOVERED
- state 18 Odisha: DISTRICTS_UNDISCOVERED
- state 19 Punjab: DISTRICTS_UNDISCOVERED
- state 20 Rajasthan: AGENCIES_PARTIALLY_DISCOVERED
- state 22 Tamil Nadu: AGENCIES_PARTIALLY_DISCOVERED
- state 23 Tripura: DISTRICTS_UNDISCOVERED
- state 24 Uttar Pradesh: DISTRICTS_UNDISCOVERED
- state 25 West Bengal: DISTRICTS_UNDISCOVERED
- state 26 Chhattisgarh: DISTRICTS_UNDISCOVERED
- state 27 Jharkhand: DISTRICTS_UNDISCOVERED
- state 28 Uttarakhand: DISTRICTS_UNDISCOVERED
- state 29 Telangana: DISTRICTS_UNDISCOVERED
- state 41 Andaman & Nicobar: DISTRICTS_UNDISCOVERED
- state 42 Chandigarh: DISTRICTS_UNDISCOVERED
- state 43 Dadra & Nagar Haveli: DISTRICTS_UNDISCOVERED
- state 45 Delhi: DISTRICTS_UNDISCOVERED
- state 47 Puducherry: DISTRICTS_UNDISCOVERED
- 12506 triple-day(s) NOT_PLANNED

## Discovery tasks

| Task kind | Status | Count |
|---|---|---|
| master_agencies | NOT_CHECKED | 103 |
| master_agencies | VERIFIED | 3 |
| master_districts | NOT_CHECKED | 30 |
| master_districts | VERIFIED | 2 |
| master_states | VERIFIED | 1 |

- Agency-list tasks not yet enumerable: UNKNOWN: agency-list tasks for the districts of 30 state(s) cannot be enumerated until their district lists are discovered
- State geography: {"AGENCIES_PARTIALLY_DISCOVERED": 2, "DISTRICTS_UNDISCOVERED": 30}
- District geography: {"DISCOVERED": 3, "UNKNOWN": 103}
- Registry drift against the archived discovery responses: CONSISTENT (6 task(s) checked)
- Phase A work queue: {"by_purpose": {"discover": 30, "refresh state list": 1}, "deferred_by_cap": 0, "size": 31}

## Collection manifest

- Range: 2020-01-01 .. 2026-11-30 (end policy LAST_COMPLETE_MONTH); 1-month windows, page size 1000
- Request triples: 5; windows generated: 415; manifest windows: 419 (415 from the plan, 4 existing windows already covering part of the range); to register: 411; scope ID `44ca6f11b282bc87b1ee8ea654e06ef0795aa5716f45cb79a7834623b87e7e0c`
- Eligibility: {"DONE_VERIFIED": 8, "PLAN_REQUIRED": 411}
- Reduced against days already planned (as `plan` does): 2; skipped by verified alias: 0
- Excluded, unknown geography (agency list not verified): 103 district(s)
- Excluded, unresolved spellings: 0
- Unavailable (agency list confirmed empty): 0 district ID(s)
- Verified aliases applied: 0; unverified variant groups kept: 1
- Mode: ALL_MODES_IN_RESPONSE (the data API has no acquisition-mode parameter; manual and telemetric records are separated per record by dataAcquisitionMode during export)

## Triple-day coverage over the manifest range

| Class | Triple-days |
|---|---|
| COLLECTED | 61 |
| NOT_PLANNED | 12506 |
| VERIFIED_EMPTY | 63 |

## Request estimate for the manifest (assumptions, not evidence)

- Minimum (one request per window): 419
- Ceiling without splits (419 windows x max pages): 8380
- Scenario `all_single_page` (share empty 0.0, mean pages 1.0): 419 requests, about 0.2 h at 0.5 req/s
- Scenario `m2_sample_like` (share empty 0.375, mean pages 7.0): 2148 requests, about 1.2 h at 0.5 req/s

## Bounded live-discovery budget (proposal only)

- Phase A in a **new M3 checkpoint** (applies): 33 planned (1 state list + 32 district lists) + 4 retries = cap **37**
- Phase A measured against this checkpoint's registry: base 31, cap 35 (the M3 collection checkpoint is new: district lists verified only in this (sample) checkpoint must be requested again there, so the new-checkpoint figure applies)
- Phase B (agency lists known now): base 103, cap 137; recompute after phase A: the agency lists of districts in 30 state(s) are not yet enumerable
- Budget ledger: {"checkpoints": [], "refused": [], "requests_allowed_now": 0}

## Late-arrival revisit schedule

- {"FINAL": 8}

## States and UTs against the 36 of India (report only; never a mapping)

- Source lists 32 of 36; exact name matches 29; matched only after '&' -> 'and': ['Jammu and Kashmir']
- UNRESOLVED (not shown by the source under a verified name): ['Mizoram', 'Sikkim', 'Andaman and Nicobar Islands', 'Dadra and Nagar Haveli and Daman and Diu', 'Ladakh', 'Lakshadweep']
- Source entries without a reference match: ['41 Andaman & Nicobar', '43 Dadra & Nagar Haveli']
- Unverified possible correspondences: ['41 Andaman & Nicobar ~ Andaman and Nicobar Islands', '43 Dadra & Nagar Haveli ~ Dadra and Nagar Haveli and Daman and Diu']

## Live execution gate

- M2 integration in place: **False**; register: {"path": "config\\m3_authorizations.json", "exists": false, "records": 0, "active": 0, "problems": []}
- Status: **LIVE_EXECUTION_BLOCKED: BLOCKED_BY_M2_INTEGRATION: the M2 collector CLI can still start an unbounded 'collection' run (PL-2) and re-requests the state list on every discover (PL-3); see docs/architecture/m3_planning/M3_m2_integration_requirements.md**

