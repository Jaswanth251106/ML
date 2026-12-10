# AGENTS.md — AquaViz Model 3

Instructions for every coding agent working in this repository. `CLAUDE.md` contains the same
shared rules block below; the two blocks must stay identical. `tools/verify_m0.py` checks this.

Agent roles for this project (ADR-0013, from 2026-12-03):

- **Claude Code implementation session**: implements a task and writes the handoff.
- **Separate Claude Code verification session**: independent, evidence-based review, started fresh
  and read-only unless the user hands over ownership.
- **The user**: final authorization of every milestone status change and every live collection.
- OpenAI Codex is no longer part of the workflow. Its earlier reports and findings in
  `docs/milestone_reports/` are kept unchanged as audit evidence.

Before starting work, read: `README.md`, `MILESTONES.md`, `DATA_POLICY.md`, and the latest
report in `docs/handoffs/`.

<!-- SHARED-RULES:BEGIN -->
## Shared project rules (identical in AGENTS.md and CLAUDE.md)

### Workspace rules
- The only writable project is `E:\classification`. Every file an agent creates (code, config,
  tests, data, checkpoints, audits, logs, models) goes inside it.
- `E:\Aqua`, `E:\classification model` and `E:\MODEL` are older AquaViz projects and are
  **strictly read-only**. Do not modify, delete, rename, move or overwrite anything there.
  Do not run their scripts in a way that writes into them. Do not create symlinks or directory
  junctions that point into them.
- The same read-only rule covers older AquaViz data found in M1: `D:\AquaViz_Data`,
  `D:\AquaViz_Data_7Years`, `D:\AquaViz_Rainfall_7Years`, `D:\ML_data`, and the deleted
  `E:\classification model` folder now in the Recycle Bin (`E:\$RECYCLE.BIN\...\$RKM3CNG`).
  Do not restore, empty or edit the Recycle Bin copy; restoring it is the user's decision.
- Do not modify anything outside `E:\classification`. Do not change the system PATH or install
  or upgrade Python globally.
- Never delete previous AquaViz data.
- Never expose secrets: no credentials, tokens or `.env` contents in code, config, logs,
  commit messages or reports. No personal information in config or data outputs.
- Do not push to any remote, create remote repositories, or commit unless the user explicitly
  authorizes it.

### Implementation rules
- Python is the primary language. Use the project virtual environment `.venv`.
- Write modular, maintainable code. Use `pathlib` for Windows-compatible paths.
- Avoid unnecessary dependencies; justify every new dependency in the milestone handoff.
- Keep configuration in `config/` and make runs reproducible from it.
- Never silently change data semantics (units, sign conventions, timestamps, identifiers).
  Document any transformation.
- Preserve raw environmental observations exactly as received.
- Long-running collection must use checkpoints and be resumable.

### Multi-agent rules
- One session owns the implementation of a task; a separate verification session performs
  independent, evidence-based review. No session approves its own work.
- **Single writer for every shared file.** Only one agent at a time may edit any file in this
  repository: code, config, docs, status files (`MILESTONES.md`, `config/project.json`),
  data files and SQLite checkpoints. The reviewing agent works read-only unless the user
  hands over ownership. Ownership changes only through a handoff report.
- Never write concurrently to the same data file or SQLite checkpoint.
- Never run two collectors against the same checkpoint at the same time.
- **No overlapping downloads.** The same source, geography and date window must not be
  downloaded by two processes or agents at once, **even with separate checkpoints**. Each
  collection job has one owner. Its scope (source, states, districts, agencies, dates) is
  recorded in its plan before it starts, and any new job must not overlap a scope that is
  active or unfinished.
- Write the implementation handoff in `docs/handoffs/<Milestone>_implementation_report.md`
  and the independent review in `docs/milestone_reports/<Milestone>_verification_report.md`.
  Both use `docs/handoffs/HANDOFF_TEMPLATE.md`.
- Record outstanding problems in the handoff and in `MILESTONES.md` before changing a
  milestone's status.
- A milestone is COMPLETED only after independent verification by a separate session and the
  user's final authorization.

### Scope control
- Do not start a future milestone automatically. Work only on milestones the user has
  explicitly authorized.
- Completing one milestone does not authorize the next. Example: completing M0 does not
  authorize Level 1 API downloads.
- Allowed statuses: NOT STARTED, IN PROGRESS, BLOCKED, REVIEW PENDING, COMPLETED.

### Data integrity
- Raw environmental data is immutable once written.
- Never fabricate missing records, sample observations or results.
- Report unknown coverage as UNKNOWN, not as complete.
- Training labels must come from verified official GEC assessments. Never derive class labels
  from arbitrary environmental thresholds.
- Avoid target leakage: official extraction-stage values that define the class must not be
  used as predictor features in the environmental-input classifier.
- Make no claim of nationwide model accuracy until it has been evaluated.

### Scientific evaluation
Classification evaluation must report:
- Macro-F1.
- Balanced accuracy.
- Per-class precision and recall.
- Recall for the Critical class (and Over-Exploited), which matter most for stress screening.
- Confusion matrix.
- Geographic generalization (spatially held-out units).
- Chronological generalization where applicable.

Do not use regression R² as a classification metric.

### Verification commands
- Foundation check: `.venv\Scripts\python.exe tools\verify_m0.py`
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v`
- M1 audit check: `.venv\Scripts\python.exe tools\verify_m1.py` (add `--full` to re-hash sources)
- M1 audit rebuild (offline, read-only on legacy data): `.venv\Scripts\python.exe tools\run_m1_audit.py`
<!-- SHARED-RULES:END -->

## Notes for the verification session
- Start fresh; do not continue the implementation conversation or reuse its conclusions.
- Verify claims by running commands, not by reading reports. Cite commands, exit codes, test
  counts, warnings and hashes of protected evidence; give reproduction steps for each finding.
- Record the review in `docs/milestone_reports/<milestone>_verification_report.md`.
- A PASS is a recommendation. The milestone becomes COMPLETED in `MILESTONES.md` and
  `config/project.json` only on the user's authorization. On FAIL, list the defects.
- Earlier Codex findings stay open until a verification session closes them with evidence.
