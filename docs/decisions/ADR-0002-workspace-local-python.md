# ADR-0002: Workspace-local base interpreter for `.venv`

- **Status:** Accepted (M0 correction round). Subject to Codex re-verification.
- **Date:** 2026-12-02
- **Deciders:** Claude Code (implementation), prompted by the Codex M0 review (finding: HIGH,
  venv launcher exits 101)

## Context
The only Python on this machine is Python 3.13.14 from the **Microsoft Store**. The first
`.venv` was created from the Store's **app execution alias**
(`%LOCALAPPDATA%\Microsoft\WindowsApps\...\python.exe`, reparse tag `0x8000001b`). Its
`pyvenv.cfg` recorded that alias as `home`, so `.venv\Scripts\python.exe` re-launches the
alias.

App execution aliases resolve only for the user who installed the app, in a normal session.
Codex runs commands in a separate Windows sandbox account. There the alias fails with
`ERROR_CANT_ACCESS_FILE` ("The file cannot be accessed by the system"), and the venv launcher
exits 101. Claude Code's runs succeeded only because they ran as the installing user. Both
agents must be able to run the foundation tools.

## Options considered
1. **Build `.venv` from the real package path**
   (`C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.13_3.13.3824.0_x64__...`).
   The folder grants `BUILTIN\Users` read and execute, but the versioned folder name changes
   on every Store auto-update, which would silently break the venv. Rejected.
2. **Install python.org Python for all users.** Forbidden in M0 (no global installs, no
   internet downloads). It remains an option the user may choose later.
3. **Copy the same installed runtime into the workspace and build `.venv` on it.** No
   download, no global change, the same 3.13.14 build, and the result does not depend on a
   per-user alias or a Store version path. **Chosen.**

## Decision
- `E:\classification\.python313\` holds a file copy of the installed Store Python 3.13.14
  runtime (`python.exe`, `pythonw.exe`, `python3.dll`, `python313.dll`, the VC runtime DLLs,
  `DLLs\`, `Lib\`, `include\`, `libs\`, `tcl\`, `LICENSE.txt`; about 96 MB). Store packaging
  metadata (`Appx*`, `_resources`, `resources.pri`) was not copied. Python is distributed
  under the PSF licence, whose text is in `LICENSE.txt`.
- `.venv` is created from it: `pyvenv.cfg` `home = E:\classification\.python313`.
- `.python313/` is git-ignored and excluded from source scans. It is a regenerable runtime,
  not project code.
- `tools/verify_m0.py` fails if `pyvenv.cfg` `home` or `executable` points outside the
  workspace or into a `WindowsApps` path.

## Rebuild procedure (no internet required)
Run in PowerShell, as the user who has Store Python installed:
```powershell
$pkg = (Get-AppxPackage PythonSoftwareFoundation.Python.3.13).InstallLocation
$dst = "E:\classification\.python313"
New-Item -ItemType Directory $dst | Out-Null
'python.exe','pythonw.exe','python3.dll','python313.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt' |
  ForEach-Object { Copy-Item -LiteralPath (Join-Path $pkg $_) -Destination $dst }
'DLLs','Lib','include','libs','tcl' |
  ForEach-Object { Copy-Item -LiteralPath (Join-Path $pkg $_) -Destination $dst -Recurse }
& "$dst\python.exe" -I -m venv E:\classification\.venv
```

## Consequences
- Both agents can start `.venv\Scripts\python.exe` provided their account can read
  `E:\classification`. Claude Code could not reproduce the Codex sandbox itself, so this needs
  Codex confirmation.
- The workspace runtime does not receive Store updates. Security or patch updates require
  re-copying (procedure above) and recreating `.venv`, followed by re-running the verifier.
- Packages installed later go into `.venv` only, never into `.python313`.
