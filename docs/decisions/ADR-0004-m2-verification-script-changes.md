# ADR-0004: Verification-script changes made during M2

- **Status:** Accepted by the implementer. Recorded retrospectively during M2 remediation; Codex
  verification pending.
- **Date of the changes:** 2026-12-02, 09:50–09:52 UTC. Both changes were made before the M2
  live test, which started at 09:52:28 UTC.
- **Date of this record:** 2026-12-02 (M2 remediation, Problem 3).
- **Deciders:** Claude Code (implementation).

## Evidence used
The repository has no commits (`git log`: "your current branch 'main' does not have any commits
yet"), so Git holds no earlier versions. The exact before and after text of both changes was
recovered from the implementing session's transcript. The patches were applied by scripts that
assert the replaced text occurs exactly once, so the "old" text below is what the file held
before the patch. The current files were compared with the patched text and match it.

| Script | Transcript patch | What it changed |
|---|---|---|
| `tools/verify_m0.py` | Bash patch at 09:50:25 UTC (with a new test in `tools/tests/test_m0_foundation.py`) | Data-file check gained an M2 sample allowance |
| `tools/verify_m1.py` | Bash patch at 09:51:44 UTC | Milestone-register check follows `current_milestone` |

No other M2-era change to either script was found. The earlier edits (M0 and M1) predate M2, are
covered by ADR-0003, and are outside this record. Later changes by others:
- Codex's M1 correction rounds did not touch these two functions.
- The M1 verification on 2026-12-02 changed only a test fixture in
  `tools/tests/test_m0_foundation.py` (`test_m0_completed_requires_verification_report`; see
  `docs/milestone_reports/M1_verification_report.md` §3).

## Change 1: `tools/verify_m0.py`, the data-file check (`find_unexpected_data_files`)

**Original behaviour** (verified from the pre-patch text). Under ADR-0003, a file under `data/`
was flagged as unexpected unless it was one of:
- a placeholder;
- a report in `data/audit/m<N>/` for a started milestone (`.csv`, `.json` or `.md`, at most
  25 MB each);
- a log in `logs/`.

**Reason for the change.** With M2 authorized, the bounded live test (at most 30 requests) had to
store its evidence. That meant a checkpoint, the raw responses and the derived sample CSVs. Under
the original rule `verify_m0` would have failed on legitimate, authorized M2 evidence. Disabling
the check would remove the guard against unauthorized collection.

**New behaviour.**
- New constants, with an explicit ADR-0004 comment:
  - `M2_SAMPLE_DIRS = {"data/raw/groundwater/m2_sample/": {".body", ".json"}, "data/processed/groundwater/m2_sample/": {".csv", ".json"}}`;
  - `M2_SAMPLE_FILES = {"data/checkpoints/groundwater_m2_sample.sqlite"}`;
  - `M2_SAMPLE_MAX_TOTAL_BYTES = 200 MB`.
- New `m2_sample_allowed(root)`. It is True only when `config/project.json` is readable,
  `current_milestone` is M2 or later, and M2's status is not NOT STARTED. It is False on any
  read or parse error, so the check fails closed.
- `find_unexpected_data_files(..., sample_allowed=None)` skips a file only when:
  - the allowance is on; and
  - the file is exactly the sample checkpoint, or lies under one of the two sample directories
    with an allowed suffix.

  The skipped files are summed, and a total above 200 MB is reported as an unexpected-data
  finding.

**Stricter or weaker?** Weaker, but only in a narrow, enumerated way. Everything else stays
flagged, including after M2 starts:
- the nationwide paths (`data/checkpoints/groundwater.sqlite`, `data/raw/groundwater/collection/**`);
- any other SQLite file, including one inside the sample folder;
- any rainfall or ET data;
- files with other suffixes.

The suffix list and the 200 MB cap stop the allowance becoming a back door. The live sample
uses 6.9 MB raw, 5.7 MB processed and 0.19 MB of checkpoint.

**Tests bypassed or assertions removed?** None. The check was not disabled, and no assertion was
deleted. A test was added: `test_m2_sample_areas_allowed_only_after_m2_started` in
`tools/tests/test_m0_foundation.py`. It shows that:
- the four sample files are flagged while the allowance is off, and accepted when it is on;
- the four "never allowed" files stay flagged in both cases;
- the allowance is off with no config, and off with M2 NOT STARTED and the current milestone M1;
- it is on only with the current milestone M2 and M2 IN PROGRESS.

**Can it hide a collector failure?** No. `verify_m0` checks *where* data may exist, not whether it
is correct. Collector integrity is checked by `collect_groundwater.py verify`, which re-hashes
every archived file and receipt and checks every window status against its evidence. It is
independent of this allowance. Nationwide output still fails `verify_m0` until a later decision
says otherwise.

**Residual risk.**
- The allowance is keyed to M2's status, not to the sample budget. A larger sample written to
  the same folders would pass `verify_m0` up to 200 MB. The collector's budget (the attempts
  ledger) is the control there, and `collect_groundwater.py verify` reports
  `requests_used` / `request_budget`.
- When M2 is COMPLETED the allowance stays on, which is intended: the evidence must be kept.

**Decision: accept, no rollback.** Rolling back would make `verify_m0` fail on preserved,
authorized M2 evidence. The only alternative would be deleting that evidence, which project rules
forbid.

## Change 2: `tools/verify_m1.py`, the milestone-register check

**Original behaviour** (verified from the pre-patch text):
```python
later = [m for m, s in status.items() if int(m[1:]) >= 2 and s != "NOT STARTED"]
r.add(ok and not later and <collection_status and training_status NOT STARTED>,
      "milestone register consistent (M1 status, M2+ NOT STARTED, no collection/training)", ...)
```
Every milestone from M2 onward had to be NOT STARTED.

**Reason for the change.** `verify_m1` was written while M1 was the current milestone. Once the
user authorized M2, the rule "M2+ NOT STARTED" made `verify_m1` fail whenever M2 was legitimately
IN PROGRESS. That was unrelated to the M1 deliverables it exists to check.

**New behaviour** (current file, lines 228–233):
```python
current = v0.milestone_index(pcfg.get("current_milestone"))
later = [m for m, s in status.items() if int(m[1:]) > max(current, 1) and s != "NOT STARTED"]
```
Milestones after the current one, or after M1 if the current one is earlier, must be NOT
STARTED. The rest of the check is unchanged and still enforced:
- the M1 status rule (IN PROGRESS, REVIEW PENDING or COMPLETED, equal in `MILESTONES.md` and
  `config/project.json`);
- the COMPLETED-needs-a-verification-report rule;
- `collection_status == "NOT STARTED"` and `training_status == "NOT STARTED"`.

**Stricter or weaker?**
- For milestones after the current one: unchanged in strength. The rule is the same as ADR-0003
  in `verify_m0`, which already enforces it independently.
- For M2 itself: weaker by design. M2 may now be started once it is the current milestone.
  M3–M12 are still checked.
- `max(current, 1)` keeps the original M1-era behaviour whenever `current_milestone` is M0 or
  M1, which happens if the pointer is missing or unreadable.

**Tests bypassed or assertions removed?** No test was skipped or deleted. No mandatory assertion
was removed: the M1 status, verification-report, collection and training conditions are intact.
No new `verify_m1` unit test was added for this branch.

The behaviour is exercised by every `verify_m1` run since the change, all PASS:
- with M2 IN PROGRESS;
- with M2 BLOCKED;
- after M1 COMPLETED (`M1=COMPLETED current=M2 later_started=[]`).

`verify_m0` independently fails if any milestone after the current one has started. That is
tested by `test_later_milestone_progress_rejected` in `tools/tests/test_m0_foundation.py`.

**Can it hide a collector failure?** No. The check concerns the milestone register only. It
reads no collector output.

**Residual risk.** Both verifiers trust `current_milestone`. Moving the pointer forward without
authorization would widen what both accept. The pointer is a status field, and is protected by
the same single-writer and handoff rules as the status values. A pointer ahead of the authorized
work would itself be a recorded process violation.

**Decision: accept, no rollback.** Rolling back would make `verify_m1` fail for as long as any later
milestone is legitimately in progress, so it would no longer verify M1.

**Optional hardening for Codex to consider.** Add a unit test in `tools/tests/test_m1_audit.py`
that builds a temporary `project.json` and asserts:
- `later_started` is empty for current M2 with M2 IN PROGRESS;
- `later_started` is non-empty for current M2 with M3 IN PROGRESS.

It is not added here because `tools/tests` belongs to M0/M1, and M1 is COMPLETED. Changing a
verified milestone's tests should be a reviewed decision.

## Consequences
- Both changes stay in place. This record explains them, and both verifiers PASS on the current
  tree. Run on 2026-12-02 during the M2 remediation: `verify_m0` PASS, `verify_m1` PASS, and
  63/63 `tools/tests` OK.
- The M1 results are unaffected. The M1 verification report already ran both verifiers with
  these changes in place.
