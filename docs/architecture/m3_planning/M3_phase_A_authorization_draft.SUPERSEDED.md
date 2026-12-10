# SUPERSEDED: `M3_phase_A_authorization_draft.json` (rev1)

- **Status:** SUPERSEDED on 2026-12-03 by `M3_phase_A_authorization_draft_rev2.json`. Do not activate
  rev1.
- **Why rev1 must not be used:**
  - It carries the same authorization ID (`M3-A-0001`) and the same cap (37 / 20 per run) as rev2.
  - However, its scope has **no `expected_state_codes`**, so a changed India-WRIS state list would
    not stop Phase A (`STOPPED_REGISTRY_DRIFT`).
  - The rev2 draft adds the 32 expected codes from the archived state list.
- **Hashes:**
  - rev1 `record_sha256`: `1d6720026d802c1f1946d160f32fcb7e7ea230f12fed84dfbd4e538e8652a925`.
  - rev2 `record_sha256` (still DRAFT): `3c9c320a73b6d7c5d28be5041dd3292beeb8204ab6f0e5426f215701a6b359c0`.
- **Preservation:** rev1 is kept unchanged as historical evidence; its file content was not edited.
  The pre-live review recommended this marking
  (`docs/milestone_reports/M3_prelive_independent_review_20261203T105208.md`, item N2).
