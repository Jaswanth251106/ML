# Phase 0: safety, ownership and backup check (2026-12-10)

Written by the Claude Code implementation session, about 13:30 IST. Every check was read-only. No checkpoint was opened for writing, no collector was started, nothing was committed and nothing was pushed.

## Ownership and processes
- **Python processes:** the only ones running were two `headroom.EXE mcp serve` helpers, which are not project code. No collector, exporter or verification job was running.
- **Codex:** read-only, as recorded in ADR-0013. No other Claude Code session was writing to the repository.
- **Ownership:** the session that created the first v2 drafts (`offline_followup/step2_v2_publication.py`, `step3_env_qa_v2.py`, `rainfall_coverage.py` edits) ended without a handoff. This session took them over. The as-found copies are in `data/interim/step3_v2_corrections_20261210/code_before/`.

## Resources
- **Free RAM:** between 0.98 and 1.66 GB during the session. All Step 3 processing is streamed, and the MPS deduplication uses an on-disk SQLite work file.
- **Free disk:** about 58.7 GB on E:.
- **Physical disks:** C:, D: and E: are all partitions of one NVMe disk (disk 0). A copy to D: or C: is therefore **not** an independent backup.

## Inventory
| Area | Files | Size |
|---|---:|---:|
| `data/raw` | 387,342 | 40.0 GB |
| `data/processed` | 2,455 | 15.6 GB |
| `data/checkpoints` (13 SQLite files) | 29 | 0.4 GB |
| `data/audit` | 1,172 | 0.06 GB |
| `data/interim` | 16,952 | 0.1 GB |
| `logs` | 1,333 | 0.06 GB |
| Code, config, docs (outside `data`, `logs`, `.venv`) | 461 | 745.6 MB (739.6 MB of it is `Manual/` portal downloads, which git ignores) |

- **Per-file SHA-256** for code, config and docs: `data/audit/phase0_safety_20261210/code_config_docs_inventory.csv`.
- **Data sizes and checkpoint list:** `data/audit/phase0_safety_20261210/data_inventory_summary.json`.

## Git state
- **Commits:** none (`git rev-list --all --count` gives 0). No remote is configured.
- **`.gitignore`:** it excludes `/data/**` (except `.gitkeep`, README and schema files), `/logs/**`, `/models/**`, `/Manual/`, `.venv*`, `*.sqlite*`, `*.gz`, `*.parquet`, `.env*`, keys and credential files.
- **What a first commit would track:** 476 files, 6.1 MB in total. The list is in `data/audit/phase0_safety_20261210/git_would_track.txt`.
- **Contents check:** no checkpoint, `.gz`, CSV, PDF or `.env` file is in that list. A pattern scan found no literal secret values; the matches were policy text and variable names only.

## Preservation plan (needs operator approval; nothing done)
1. **Local code snapshot.** Run `git add -A` and `git commit` on a new branch (for example `snapshot/20261210`). This captures code, config and docs only, about 6 MB. Per CLAUDE.md it needs your explicit authorization. It protects against code loss but not against disk loss.
2. **Independent backup.** Copy these to a separate physical device (external USB drive or NAS), or to a cloud store you choose:
   - `data/checkpoints/` (0.4 GB)
   - `data/raw/` (40 GB)
   - `data/processed/` (15.6 GB)
   - `data/audit/`
   - the git snapshot.

   No such device is configured on this machine, so this step is blocked until you supply one. It should be a read-and-copy operation such as `robocopy /E /COPY:DAT` with a hash check afterwards. Nothing is moved or deleted.
3. **No remote push** unless you ask for one.

## Groundwater run 477 (interrupted gap retry): state only, unchanged
- **Run row:** `runs.run_id=477`, command `m3-D:M3-D-NAT-26-RAJASTHAN-C1`, started 2026-12-10T04:16:01Z, `ended_utc` NULL, status `RUNNING`. No process owns it.
- **Windows:**
  - 1 `IN_PROGRESS` (Rajasthan, Ajmer, 2023-12).
  - 556 `RETRY_PENDING`: Rajasthan 220, Odisha 202, Madhya Pradesh 63, Tamil Nadu 52, Gujarat 18 (out of scope) and Kerala 1.
  - 4 `REVIEW_REQUIRED` (Rajasthan).
- **Pending five-state windows** are all for November 2026 (KL 29, MP 105, OD 65, RJ 98, TN 67). That month is outside the collected range.
- **Already recovered:** 7 Rajasthan windows (3,849 readings) were completed after the reconciled export of 2026-12-09 14:09 UTC. `VERIFIED_COMPLETE` is now 24,311 against 24,155 in that export, so those readings are **not** in the reconciled groundwater export.
- **Options, for a separate operator decision:**
  - **A. Resume.** Run one groundwater runner with the usual queue command. Its startup recovery closes run 477 and the `IN_PROGRESS` window, then it retries the 556 windows inside the existing authorizations and at the same rate. Expect most `GGZ`-error and repeated-page windows to fail again. A full verify follows, then a new reconciled export version.
  - **B. Abandon.** Leave the checkpoint as it is and record in the Step 3 decision register that run 477 and the 556 windows are unrecovered gaps. Any later collector start would still run the recovery step.
  - **C. Abandon now, export later.** Same as B, but build a new reconciled export to pick up the 7 recovered Rajasthan windows. That is offline and makes no API calls.
- **Not chosen.** Collectors may not be restarted without separate approval.
