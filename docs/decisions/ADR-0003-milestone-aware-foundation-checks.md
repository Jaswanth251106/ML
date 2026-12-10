# ADR-0003: Milestone-aware foundation checks

- **Status:** Accepted (M1 implementation). Subject to Codex verification.
- **Date:** 2026-12-02
- **Deciders:** Claude Code (implementation)

## Context
`tools/verify_m0.py` was written for M0. It hardcoded three assumptions:
- `config/project.json` `current_milestone` must be `"M0"`;
- every milestone after M0 must be NOT STARTED;
- any file under `data/` other than `.gitkeep`/README is an unexpected data file.

M1 was authorized by the user, and M1's deliverables are audit tables under
`data/audit/m1/`. Once M1 starts, the M0 check would fail for legitimate work. If it were
simply disabled, it would stop guarding against the things it exists to catch: collected data
appearing early, and later milestones advancing without authorization.

## Decision
The foundation check follows the milestone recorded in `config/project.json`.
- `current_milestone` must be a registered milestone ID. Every milestone after it must be
  NOT STARTED. The current milestone, if it is after M0, must not be NOT STARTED. M0 keeps
  its own allowed statuses.
- A milestone may be COMPLETED only if `docs/milestone_reports/<id>_verification_report.md`
  exists (independent verification).
- `find_unexpected_data_files` allows only:
  - `data/audit/m<N>/**`, for started milestones up to the current one, with suffixes
    `.csv`, `.json`, `.md`, each file at most 25 MB;
  - `logs/*.log` and `logs/*.txt`.

  Anything else under `data/` is still flagged. That includes a SQLite file or raw page
  inside `data/audit/m1/`, and any file in `data/audit/m2/` while M2 is NOT STARTED.
- If `config/project.json` is unreadable, or `current_milestone` is M0, the strict M0 rules
  apply unchanged.

## Consequences
- The M0 tests were updated:
  - `test_only_m0_has_progressed` became `test_only_milestones_up_to_current_have_progressed`;
  - new tests: `test_later_milestone_progress_rejected`,
    `test_started_milestone_reports_allowed_but_data_still_flagged` and
    `test_report_areas_follow_config`.
- The 25 MB cap and the suffix list keep the audit area from becoming a back door for data
  copies.
- The verifier should review this change as part of M1, because it relaxes an M0 check.
