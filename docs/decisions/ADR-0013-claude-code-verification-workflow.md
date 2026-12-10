# ADR-0013 — Verification by a separate Claude Code session; OpenAI Codex retired from the workflow

- **Status:** Accepted. This is the user's explicit decision ("All project implementation, testing and
  verification now use Claude Code. OpenAI Codex is no longer part of the workflow. Use separate Claude
  Code implementation and verification sessions. Do not self-approve your work.").
- **Recorded by:** the Claude Code M3 implementation session.
- **Date:** 2026-12-03.

## Decision
1. **Implementation session.** A Claude Code session implements a milestone task and writes the
   handoff (`docs/handoffs/<Milestone>_implementation_report.md`). It never marks its own work
   COMPLETED.
2. **Verification session.** A separate Claude Code session verifies:
   - it is started fresh, and does not continue the implementation conversation;
   - it works read-only unless the user hands over ownership;
   - it verifies by running commands and reading evidence, never by trusting the handoff's claims;
   - it writes `docs/milestone_reports/<Milestone>_verification_report.md`.
3. **Evidence-based review is mandatory.** Every PASS or FAIL cites:
   - commands with exit codes and logs;
   - test counts and warnings;
   - hashes of protected evidence;
   - reproduction steps for each finding.
4. **The user authorizes.** A verification PASS is a recommendation. A milestone becomes COMPLETED,
   and any live data collection is authorized, only by the user.
5. **History is preserved.**
   - Every Codex report and finding in `docs/milestone_reports/` stays unchanged as audit evidence, and
     remains authoritative for the defects it describes.
   - Open Codex findings (for example M2 Revision 6 §M, and M0 H3) stay open until a Claude Code
     verification session closes them with evidence.
   - Historical entries in `MILESTONES.md` that name Codex are not rewritten.
6. **Unchanged rules:** single writer per shared file; no concurrent writers to a checkpoint; no
   overlapping downloads.

## Changes made
- `AGENTS.md` and `CLAUDE.md`:
  - the roles section;
  - the shared-rules multi-agent lines, kept identical in both files (verify_m0 checks this);
  - the review-agent notes.
- `MILESTONES.md`: the default-roles line. Per-milestone "Verification agent" lines for milestones
  that have not started.
- `README.md`: "How future agents continue".
- `docs/handoffs/HANDOFF_TEMPLATE.md`: the responsible-agent line.

## Consequences
- **Independence must be procedural:** the same model family now implements and verifies.
  - The verification session must not reuse the implementation session's conclusions.
  - It re-runs every command itself, and probes adversarially (as Codex did).
  - It records the session separation in its report.
- **Coordination.** The concurrent M2 Revision 7 session and the M3 session share `MILESTONES.md`.
  Each edits only its own milestone section, and checks the file's modification time before writing.
