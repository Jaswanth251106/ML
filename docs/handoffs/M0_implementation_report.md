# Handoff Report — M0: Project Foundation

## 1. Summary
- **Milestone ID:** M0
- **Responsible agent:** Claude Code (model: Claude Opus 5.5)
- **Role:** Implementation
- **Date and time:** 2026-12-02, about 12:09–13:25 IST (+05:30)
- **Resulting milestone status:** REVIEW PENDING (awaiting independent OpenAI Codex
  re-verification).
- **Review history:** Codex review 1 returned **M0 FAIL — CORRECTIONS REQUIRED** (0 critical,
  3 high, 5 medium, 2 low). A correction round followed on 2026-12-02; see **§12**, which
  supersedes earlier statements about the Python environment and test counts. Codex has not
  yet re-verified.

No groundwater, rainfall, ET or GEC data was downloaded. No India-WRIS or other API was
accessed in this milestone. No model was trained. No package was installed from the
internet. No Git commit was made and no remote was configured.

## 2. Pre-implementation inspection (actual results)
| Check | Result |
|---|---|
| Working directory | `E:\classification` |
| Absolute workspace path | `E:\classification` (resolved) |
| Writable | YES (temporary probe file created and removed) |
| Existing files | Only an early scaffold created by Claude Code earlier the same day (empty folders, empty `__init__.py` files, `README.md`, `config/level1_groundwater.json`, `docs/reuse_inventory.md`). No user files. |
| Existing Git repository | None (no `.git`) |
| Git | `C:\Program Files\Git\cmd\git.exe`, git 2.52.0.windows.1 |
| Python interpreters | One: Python 3.13.14 64-bit (Microsoft Store build). `python`, `python3` and `py` are WindowsApps aliases; `py -0p` lists only 3.13. |
| Python launcher | Available (`py.exe`) |
| pip (system) | pip 26.1.2 |
| PowerShell execution policy | CurrentUser RemoteSigned; Process Bypass |
| Legacy folders | `E:\Aqua` exists. `E:\MODEL` exists (contains `AquaViz_ML`, the earlier TN groundwater collector). **`E:\classification model` does not exist.** |
| Workspace restrictions | None blocking. The Claude Code auto-mode permission check timed out once on a batch of document writes; the retry succeeded. |

## 3. Files created
| Path | Purpose |
|---|---|
| `AGENTS.md` | Shared rules for all agents (Codex reviewer notes) |
| `CLAUDE.md` | Same shared rules plus Claude Code specifics |
| `README.md` | Project overview (rewritten; see section 4) |
| `PROJECT_SCOPE.md` | Scope, coverage, label requirement, uncertainties |
| `MILESTONES.md` | M0–M12 register with objective, agents, prerequisites, outputs, criteria, status, blockers |
| `DATA_POLICY.md` | Raw-data immutability, provenance, units, identity, duplicates, checkpoints, missing data, privacy, audits |
| `pyproject.toml` | Minimal metadata; no dependencies; recorded interpreter |
| `.gitignore` | Excludes venv, caches, data, checkpoints, model weights, logs, secrets |
| `.vscode/settings.json` | Uses `.venv`; unittest discovery; excludes data from the watcher and search |
| `config/project.json` | Project configuration (schema_version 1) |
| `docs/decisions/ADR-0001-workspace-and-boundaries.md` | Architecture decision record |
| `docs/handoffs/HANDOFF_TEMPLATE.md` | Standard handoff format |
| `docs/handoffs/M0_implementation_report.md` | This report |
| `level1_groundwater/README.md`, `level2_rainfall/README.md`, `level3_evapotranspiration/README.md`, `gec_labels/README.md`, `model3_classification/README.md` | Stage preparation notes (no code) |
| `tools/__init__.py`, `tools/tests/__init__.py` | Package markers for unittest discovery |
| `tools/verify_m0.py` | Read-only, stdlib-only foundation verifier (PASS / FAIL / BLOCKED; `--json`) |
| `tools/tests/test_m0_foundation.py` | 22 offline unittest tests |
| `.gitkeep` (empty) in: `docs/milestone_reports`, each stage's `src`/`tests`, `model3_classification/experiments`, `data/raw/{groundwater,rainfall,evapotranspiration,gec_labels}`, `data/processed`, `data/checkpoints`, `data/audit`, `models`, `logs` | Keep empty folders in Git |
| `.venv/` | Virtual environment (Python 3.13.14, pip only) |
| `.git/` | Local repository, branch `main`, no commits, no remotes |

## 4. Files modified / moved
| Path | Change |
|---|---|
| `README.md` | Replaced the earlier scaffold README with the M0 README |
| `docs/reuse_inventory.md` → `docs/architecture/legacy_inspection_notes.md` | Moved. A header now marks it as preliminary input to M1 (M1 NOT STARTED) with unverified API notes. |

## 5. Files removed (earlier scaffold only; no data)
All of these were created by Claude Code earlier on 2026-12-02 and held no data. A check
before removal confirmed that the directories contained no non-empty files.

| Path | Reason |
|---|---|
| `src/aquaviz/**` (6 empty `__init__.py`), `scripts/`, `tests/`, `archive/**`, `checkpoints/**`, `audit/**`, `outputs/**`, `data/interim/`, `data/reference/`, `data/raw/india_wris/**`, `models/model3/`, `logs/level*/` | Duplicated the M0 layout |
| `config/level1_groundwater.json` | Contained an API endpoint and parameters not verified live. M0 forbids unverified endpoints in config. The information remains in the legacy notes, marked unverified. |

**No file in `E:\Aqua` or `E:\MODEL` was modified.** `find /e/Aqua /e/MODEL -newermt "2026-12-02 12:09"` returned nothing.

## 6. Commands executed (main ones)
```text
Resolve-Path / write-probe / git --version / Get-Command python,py / py -0p / pip --version
  -> see section 2
python -m venv E:\classification\.venv                       -> exit 0
.venv\Scripts\python.exe -c "<print version, prefix>"         -> 3.13.14, in_venv True
.venv\Scripts\python.exe -m pip list                          -> pip 26.1.2 only
git -C E:\classification init -b main                         -> Initialized empty Git repository
.venv\Scripts\python.exe tools\verify_m0.py                   -> see section 7
.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v  -> see section 7
git status --porcelain -uall / --ignored                      -> only source/docs/config/.gitkeep untracked; data, venv, bytecode ignored
find /e/Aqua /e/MODEL -newermt "2026-12-02 12:09"             -> no output (legacy unchanged)
```

## 7. Tests performed and actual results
| Test / check | Command | Result | Notes |
|---|---|---|---|
| Verifier, first run (before this report existed) | `.venv\Scripts\python.exe tools\verify_m0.py` | FAIL (expected) | Only failure: `docs/handoffs/M0_implementation_report.md` missing. All 17 other checks PASS. |
| Unit tests, first run (before this report existed) | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t .` | 20 passed, 2 failed | Both failures were the missing report (required-files test and end-to-end verifier test). |
| Verifier, final run | `.venv\Scripts\python.exe tools\verify_m0.py` | **PASS** | 18 of 18 checks PASS, exit 0 (output below) |
| Unit tests, final run | `.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v` | **22 of 22 passed** | `Ran 22 tests ... OK`, exit 0 |

Checks covered by the verifier and tests:
- Project root and write access; no symlinks or junctions.
- All 27 required directories and 19 required files.
- `config/project.json`:
  - Valid JSON and required keys.
  - Root, classes, inputs and start date.
  - `LATEST_AVAILABLE` end date.
  - Collection and training NOT STARTED.
  - Every path relative, inside the root and not inside a legacy folder.
  - No credential or personal-data markers.
- Milestones: M0–M12 in order with exact names and allowed statuses. M0 is IN PROGRESS or
  REVIEW PENDING; M1–M12 are NOT STARTED. The `MILESTONES.md` table and sections both match
  the config.
- `AGENTS.md` and `CLAUDE.md` shared-rules blocks are byte-identical.
- `.venv` works and the verifier runs inside it.
- No data, checkpoint or model files anywhere.
- All `.py` files compile (checked in memory, no bytecode written).
- Git: repository root is the project; no remotes; 20 must-ignore paths are ignored and 22
  must-track paths are tracked.
- Negative tests: 13 invalid-config cases rejected; 8 bad paths rejected; a tampered
  milestone table is detected; planted data files in a temporary folder are detected; a
  syntax error is detected.

Final verifier output:
```text
[PASS   ] project root: E:\classification
[PASS   ] root is a real directory: not a symlink/junction
[PASS   ] root writable: os.access W_OK
[PASS   ] required directories: 27 present
[PASS   ] required files: 19 present
[PASS   ] no symlinks/junctions in project folders: none found
[PASS   ] config/project.json parses: valid JSON
[PASS   ] config structure, paths and statuses: 19 paths inside workspace
[PASS   ] MILESTONES.md matches config: 13 milestones; M0 = REVIEW PENDING; M1-M12 NOT STARTED
[PASS   ] AGENTS.md / CLAUDE.md shared rules identical: 3632 chars
[PASS   ] running interpreter: E:\classification\.venv\Scripts\python.exe (3.13.14)
[PASS   ] project virtual environment: .venv works (Python 3.13.14)
[PASS   ] verifier running inside .venv: yes
[PASS   ] no collected data, checkpoints or model artifacts: data/, models/, logs/ hold placeholders only
[PASS   ] Python sources compile: all project .py files compile
[PASS   ] git repository: repository root is the project root
[PASS   ] no git remotes: none configured
[PASS   ] .gitignore protects data/secrets and keeps source: 20 ignored, 22 tracked as expected

RESULT: PASS   (exit 0)

Unit tests: Ran 22 tests in 4.585s -- OK   (exit 0)
```

## 8. Blockers
- None for M0.
- Open question for the user: `E:\classification model` does not exist. The legacy collector
  is in `E:\MODEL\AquaViz_ML`. Both paths are listed as read-only in the config and agent
  rules. Please confirm `E:\MODEL` is the intended folder.

## 9. Pending tasks
- Independent Codex verification of M0.
- No Git commit was made (not authorized). After review, the user may authorize an initial
  commit.

## 10. Next recommended action
OpenAI Codex independently verifies M0:
1. Run `.venv\Scripts\python.exe tools\verify_m0.py` and the unittest command.
2. Inspect `.gitignore` with `git status --ignored` and `git check-ignore`.
3. Confirm no legacy files changed.
4. Review the docs for consistency with the M0 brief.
5. Record the result in `docs/milestone_reports/M0_verification_report.md`.

Only after that may M0 be set to COMPLETED. **M1 must not start until the user authorizes
it.**

## 11. Changes requiring independent review (original round)
- `.gitignore` rules, especially the `/data/**` re-include pattern for `.gitkeep`, `README.md`
  and `*.schema.json`, and secret patterns.
- `tools/verify_m0.py`: correctness of path containment (`check_config_path`, junction
  detection) and the data-file scan.
- Removal of the earlier scaffold (section 5) and the move of the legacy notes.
- Consistency of `AGENTS.md` and `CLAUDE.md`, and of `MILESTONES.md` with
  `config/project.json`.
- Statements about legacy API behaviour in `docs/architecture/legacy_inspection_notes.md`.
  They are marked unverified and should stay that way until M2.

---

## 12. Correction round 1 (response to Codex review 1)

- **Responsible agent:** Claude Code (implementation owner)
- **Date and time:** 2026-12-02, about 13:20–13:40 IST (+05:30)
- **Scope:** only the verified Codex findings. No data collection, training, API access, M1
  work, package install, internet download or Git commit. `E:\Aqua` and `E:\MODEL` were not
  modified (re-checked: zero files with a write time at or after 12:09).

### 12.1 Findings and resolution
Each finding was confirmed against the files before it was fixed.

| # | Severity | Finding (Codex) | Confirmed? | Fix |
|---|---|---|---|---|
| 1 | HIGH | `.venv` launcher exits 101 in the Codex context | **Yes.** `pyvenv.cfg` `home` was the per-user Store **app execution alias** (reparse tag `0x8000001b`). Such aliases cannot be started from another account or sandbox: Windows error 1920 ("The file cannot be accessed by the system"). | Copied the installed Python 3.13.14 runtime into the workspace (`.python313\`, 96.4 MB, git-ignored; no download). Deleted and recreated `.venv` from it; it again contains only pip 26.1.2. `pyvenv.cfg` `home = E:\classification\.python313`. The verifier now FAILs if the venv base is outside the workspace or a `WindowsApps` path. Decision and rebuild procedure: `docs/decisions/ADR-0002-workspace-local-python.md`. |
| 2 | HIGH | JSON `null` config skipped all config and milestone checks; non-object roots could crash | **Yes.** `run_checks` only checked `cfg is not None`, and `validate_config` used `.get` on any type. | New `check_config_file` and `check_milestone_register` always record a FAIL for an unparseable, null, array or scalar config. `validate_config` never raises; wrong-typed fields become errors. |
| 3 | HIGH | `validate_config` accepted: `label_source` removed, empty legacy list, 3 stages removed, groundwater stage redirected to `models` | **Yes** (reproduced all four). | `label_source` is required and must name the official GEC assessment. Stages must be exactly the four IDs with fixed milestones (M3–M6) and fixed `data/raw/*` destinations, with no duplicates. 14 core `paths` keys must hold their exact values. `read_only_references` must contain all three legacy folders. |
| 4 | MEDIUM | Verifier allows M0 COMPLETED, unit test did not | **Yes.** | One policy: M0 may be IN PROGRESS, REVIEW PENDING or COMPLETED. COMPLETED additionally requires `docs/milestone_reports/M0_verification_report.md` to exist, which preserves independent approval. The test now uses `v.M0_ALLOWED`, and both the verifier and tests enforce the report requirement. |
| 5 | MEDIUM | Shared rules covered only data files and checkpoints | **Yes.** | Added a single-writer rule for every shared file, a read-only reviewer by default, ownership changing only via handoff, and a ban on overlapping downloads of the same source, geography and window **even with separate checkpoints**. Identical text in `AGENTS.md` and `CLAUDE.md`, checked by the verifier. |
| 6 | MEDIUM | Provenance "exact URL" vs. no credentials in logs | **Yes.** | `DATA_POLICY.md` §2: provenance keeps non-secret request fields. Credential-bearing values (keys, tokens, passwords, cookies, `Authorization`, signed-URL signatures, `Set-Cookie`) are replaced with `[REDACTED]` before anything is persisted. |
| 7 | MEDIUM | No year-wise completeness in audits | **Yes.** | `DATA_POLICY.md` §9 and `level1_groundwater/README.md` now require per-year observation and station counts by state, district, agency and mode, with zero-observation and partial years listed explicitly. |
| 8 | MEDIUM | Data scan used a string prefix (`database_backup/` treated as `data/`) | **Yes.** | The scan compares the exact first path component. Added a regression test (`database_backup`, `models_old`, `logs2`). |
| 9 | LOW | Report location conflict; "14 requirements" not listed | **Yes.** | One canonical location: implementation → `docs/handoffs/<M>_implementation_report.md`; verification → `docs/milestone_reports/<M>_verification_report.md` (template, `AGENTS.md`, `CLAUDE.md`). The 14 requirements are enumerated in `MILESTONES.md` M0. |
| 10 | LOW | Legacy notes: claimed fixtures copied; overgeneralized sign convention | **Yes.** | Fixtures marked as *proposed, none copied*. Sign conventions described as source-specific and unverified, to be determined per source, agency and mode in M2. |

### 12.2 Files changed in this round
| Path | Change |
|---|---|
| `.venv/` | Deleted and recreated from `.python313` (pip only) |
| `.python313/` | **New**, workspace-local copy of the Python 3.13.14 runtime (git-ignored) |
| `.gitignore` | Ignore `/.python313/`; added `*.sqlite-shm`, `*.db-wal`, `*.db-shm` |
| `tools/verify_m0.py` | Fixes 1–4 and 8; new stage, path and legacy constants; `check_config_file`, `check_milestone_register`, `venv_base_problems`; ADR-0002 required; `.python313` excluded from scans; 3 more must-ignore paths |
| `tools/tests/test_m0_foundation.py` | 8 new tests; 14 new invalid-config cases; M0 policy test aligned |
| `AGENTS.md`, `CLAUDE.md` | Multi-agent rules extended (identical blocks) |
| `DATA_POLICY.md` | Credential redaction (§2); year-wise completeness (§9) |
| `level1_groundwater/README.md` | Year-wise audit, sign conventions, redaction requirements |
| `MILESTONES.md` | M0 acceptance requirements enumerated; M0 blocker note updated (status unchanged: REVIEW PENDING) |
| `docs/handoffs/HANDOFF_TEMPLATE.md` | Canonical report locations |
| `docs/architecture/legacy_inspection_notes.md` | Fixture and sign-convention statements corrected |
| `docs/decisions/ADR-0002-workspace-local-python.md` | **New** |
| `README.md`, `pyproject.toml` | Interpreter base documented |
| `docs/handoffs/M0_implementation_report.md` | This section; summary updated |

Unchanged: `config/project.json`, which Codex found correct and which passes the stricter
validator, plus `PROJECT_SCOPE.md`, ADR-0001, the other stage READMEs, `.vscode/settings.json`
and all placeholders.

### 12.3 Commands and actual results
```text
Remove-Item .venv -Recurse; .python313\python.exe -I -m venv .venv          -> exit 0
.venv\Scripts\python.exe -c "<sys.prefix/base_prefix>"   -> 3.13.14, prefix .venv, base .python313, in_venv True
.venv\Scripts\python.exe -m pip --disable-pip-version-check list            -> pip 26.1.2 only, exit 0
.venv\Scripts\python.exe -m unittest discover -s tools/tests -t . -v        -> Ran 30 tests in 5.082s, OK, exit 0
.venv\Scripts\python.exe tools\verify_m0.py                                 -> 19/19 PASS, RESULT: PASS, exit 0
.venv\Scripts\python.exe -B <scratch>\repro_codex_cases.py                  -> all 4 Codex config mutations
      and null / [] / 42 roots REJECTED, exit 0
Get-ChildItem E:\Aqua,E:\MODEL -Recurse -File | LastWriteTime >= 12:09      -> none
git remote -> (none); git check-ignore -v .python313/python.exe -> .gitignore:10:/.python313/
```

Verifier output (correction round):
```text
[PASS   ] project root: E:\classification
[PASS   ] root is a real directory: not a symlink/junction
[PASS   ] root writable: os.access W_OK
[PASS   ] required directories: 27 present
[PASS   ] required files: 20 present
[PASS   ] no symlinks/junctions in project folders: none found
[PASS   ] config/project.json parses: valid JSON
[PASS   ] config structure, paths and statuses: 19 paths inside workspace; stages, labels and legacy protections as required
[PASS   ] MILESTONES.md matches config: 13 milestones; M0 = REVIEW PENDING; M1-M12 NOT STARTED
[PASS   ] AGENTS.md / CLAUDE.md shared rules identical: 4477 chars
[PASS   ] running interpreter: E:\classification\.venv\Scripts\python.exe (3.13.14)
[PASS   ] project virtual environment: .venv works (Python 3.13.14)
[PASS   ] venv base interpreter inside workspace: base = .python313 (no per-user Store alias)
[PASS   ] verifier running inside .venv: yes
[PASS   ] no collected data, checkpoints or model artifacts: data/, models/, logs/ hold placeholders only
[PASS   ] Python sources compile: all project .py files compile
[PASS   ] git repository: repository root is the project root
[PASS   ] no git remotes: none configured
[PASS   ] .gitignore protects data/secrets and keeps source: 23 ignored, 22 tracked as expected

RESULT: PASS
```

### 12.4 Unresolved / needs Codex confirmation
- **Finding 1 is fixed in principle, but Claude Code cannot reproduce the Codex sandbox
  account.** The root cause (a per-user Store alias as the venv base) is removed, and the
  venv now depends only on files inside `E:\classification`, which Codex could already read.
  Supporting evidence from `icacls`: the workspace grants the `CodexSandboxUsers` group
  inherited Modify, which includes execute. Both `.python313\python.exe` and
  `.venv\Scripts\python.exe` carry that grant, plus `BUILTIN\Users:(RX)`. This also confirms
  that Codex runs as a separate sandbox account, which is why the per-user Store alias failed.
  Codex must still confirm that `.venv\Scripts\python.exe` starts in its own context.
  - If it still fails, the remaining causes would be ACLs on `.python313`/`.venv` or a policy
    blocking executables in the workspace. The user's fallback is option 2 in ADR-0002: a
    python.org all-users install, which needs user approval.
- `.python313` is a frozen copy and does not receive Store updates (see the ADR-0002
  rebuild procedure).
- The open question about `E:\classification model` remains for the user.
- The legacy timestamp scan cannot prove historical deletions (as Codex noted). No other
  evidence is available.

### 12.5 Next recommended action
Codex independently re-verifies M0 and writes the result to
`docs/milestone_reports/M0_verification_report.md`:
1. Start `.venv\Scripts\python.exe` from the Codex context.
2. Run `pip list`.
3. Run `tools\verify_m0.py` and the unittest command.
4. Re-run the four invalid-config cases.

M0 stays **REVIEW PENDING**. M1 has not started and needs separate user authorization.
