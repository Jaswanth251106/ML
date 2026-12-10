# M3 write-area allowance for `tools/verify_m0.py` (proposal, not applied)

- **Status:** PROPOSAL. `tools/verify_m0.py` is a shared foundation verifier and is **not** changed by
  M3 offline development. Applying this patch needs:
  - the user's authorization of M3;
  - a decision record;
  - independent review.
- **Date:** 2026-12-02. **Author:** Claude Code (M3 owner). **Reviewer:** OpenAI Codex.
- **Pre-live item:** PL-5 (`docs/handoffs/M3_implementation_report.md`).
- **Source of the rules:** `level1_groundwater/src/m3_paths.py` holds the same allowance as data and
  pure functions. Group S tests it (`PathGuardTests`). The patch below copies those constants into
  the verifier, so the verifier stays standalone and imports no project package.

## 1. Current behaviour (reviewed)
`find_unexpected_data_files` (verify_m0.py) treats a file under `data/`, `models/` or `logs/` as
unexpected unless one of these rules allows it:
- it is a placeholder (`.gitkeep`, `README.md`) or `data/audit/*.schema.json`;
- it is a small (≤ 25 MiB) `.csv`/`.json`/`.md` report under `data/audit/m<N>/`, where milestone M<N>
  has started and N ≤ the current milestone (ADR-0003);
- it is a run log (`.log`, `.txt`, ≤ 25 MiB) under `logs/`, after M0;
- it is an M2 sample output (ADR-0004), once M2 has started:
  - `data/raw/groundwater/m2_sample/` with `.body` or `.json`;
  - `data/processed/groundwater/m2_sample/` with `.csv` or `.json`;
  - exactly `data/checkpoints/groundwater_m2_sample.sqlite`;
  - all of these together ≤ 200 MiB.

Consequences for M3:
- **M3 audit reports** under `data/audit/m3/` are already allowed once M3 has started and the current
  milestone is M3.
- **M3 collection paths** are reported as unexpected (group S
  `test_current_verify_m0_still_forbids_m3_paths_and_the_proposal_documents_the_change` proves this):
  - `data/raw/groundwater/collection/`;
  - `data/processed/groundwater/collection/`;
  - `data/checkpoints/groundwater.sqlite`;
  - the revisit-round folders and checkpoints.

That is correct today, because M3 is NOT STARTED. When the user starts M3, verify_m0 would FAIL on the
first archived response.

## 2. Proposed allowance (narrow)
These are allowed only while **M3 has started**, meaning `current_milestone` ≥ M3 and M3 is not
`NOT STARTED`. This mirrors `m2_sample_allowed`.

| Area | Allowed suffixes | Notes |
|---|---|---|
| `data/raw/groundwater/collection/` | `.body`, `.json` | base round R00 archive (sub-folders allowed) |
| `data/raw/groundwater/revisit/R<NN>/` | `.body`, `.json` | NN = 01..99, exactly two digits, one folder per revisit round |
| `data/processed/groundwater/collection/` | `.csv`, `.json` | export tables |
| `data/checkpoints/groundwater.sqlite` | exact file | base collection checkpoint |
| `data/checkpoints/groundwater_revisit_R<NN>.sqlite` | exact name pattern | one checkpoint per revisit round |
| `data/audit/m3/` | `.csv`, `.json`, `.md` | already allowed by the existing milestone audit rule |

**No byte cap** like the M2 sample's 200 MiB. Nationwide size is unknown until measured. Space is
governed instead by the M3 disk preflight (`m3_preflight`, which blocks before any request). The
verifier should report the total M3 bytes as information.

**Transient files stay reported**:
- `groundwater.sqlite-journal`, `-wal`, `-shm` and `.lock`;
- the same suffixes on a revisit checkpoint.

A verifier run that finds them means a collector is running or has crashed. Run `verify_m0` after
collection invocations end.

## 3. Proposed patch (exact text, for the owner of `tools/verify_m0.py`)
```diff
@@ constants (after M2_SAMPLE_MAX_TOTAL_BYTES)
+# ADR-0009 (proposed): once M3 has started (current milestone >= M3, M3 not NOT STARTED), nationwide
+# collection outputs may exist in exactly these places. Same rules as level1_groundwater/src/m3_paths.py.
+M3_COLLECTION_DIRS = {
+    "data/raw/groundwater/collection/": {".body", ".json"},
+    "data/processed/groundwater/collection/": {".csv", ".json"},
+}
+M3_REVISIT_DIR_RE = re.compile(r"^data/raw/groundwater/revisit/R(0[1-9]|[1-9][0-9])/")
+M3_REVISIT_SUFFIXES = {".body", ".json"}
+M3_CHECKPOINT_FILES = {"data/checkpoints/groundwater.sqlite"}
+M3_REVISIT_CHECKPOINT_RE = re.compile(r"^data/checkpoints/groundwater_revisit_R(0[1-9]|[1-9][0-9])\.sqlite$")
@@ new function (after m2_sample_allowed)
+def m3_collection_allowed(root: Path) -> bool:
+    """True once M3 has started (current milestone M3 or later, M3 not NOT STARTED) per config/project.json."""
+    try:
+        cfg = json.loads((root / "config" / "project.json").read_text(encoding="utf-8"))
+        current = milestone_index(cfg.get("current_milestone"))
+        status = {m["id"]: m.get("status") for m in cfg["milestones"]}
+    except (OSError, ValueError, TypeError, KeyError, AttributeError):
+        return False
+    return current >= 3 and status.get("M3") not in (None, "NOT STARTED")
+
+
+def is_m3_collection_path(rel: str, suffix: str) -> bool:
+    if any(rel.startswith(d) and suffix in sfx for d, sfx in M3_COLLECTION_DIRS.items()):
+        return True
+    if M3_REVISIT_DIR_RE.match(rel) and suffix in M3_REVISIT_SUFFIXES:
+        return True
+    return rel in M3_CHECKPOINT_FILES or bool(M3_REVISIT_CHECKPOINT_RE.match(rel))
@@ def find_unexpected_data_files(root, report_areas=None, sample_allowed=None):
-def find_unexpected_data_files(root: Path, report_areas: tuple[set[str], bool] | None = None,
-                               sample_allowed: bool | None = None) -> list[str]:
+def find_unexpected_data_files(root: Path, report_areas: tuple[set[str], bool] | None = None,
+                               sample_allowed: bool | None = None, m3_allowed: bool | None = None) -> list[str]:
@@
     m2_ok = m2_sample_allowed(root) if sample_allowed is None else sample_allowed
+    m3_ok = m3_collection_allowed(root) if m3_allowed is None else m3_allowed
@@ (inside the walk, after the M2 sample rule)
+            if m3_ok and is_m3_collection_path(rel, path.suffix.lower()):
+                continue
             found.append(rel)
```
- **`re` import.** verify_m0 must `import re` if it does not already.
- **No other rule changes.** Raw data of other sources, models and any other checkpoint stay forbidden.
- **The M2 sample rule is unchanged.**
- **The audit-report rule already covers `data/audit/m3/`.**

## 4. Negative tests to add to `tools/tests/test_m0_foundation.py`
Each case must be **reported** (unexpected) even with `m3_allowed=True`. Each one is also a negative
case of `m3_paths.m3_path_allowed` in group S `PathGuardTests.FORBIDDEN`.

**Look-alike folders and wrong suffixes**
- `data/raw/groundwater/collection_old/a.body`
- `data/raw/groundwater/collection/a.sqlite`
- `data/raw/groundwater/collection/a.exe`

**The folder itself, not a file in it**
- `data/raw/groundwater/collection/`
- `data/raw/groundwater/collection`

**Malformed revisit-round names**
- `data/raw/groundwater/revisit/R1/x.body`
- `data/raw/groundwater/revisit/R00/x.body` (R00 is the base round, which lives in `collection/`)
- `data/raw/groundwater/revisit/R100/x.body`
- `data/raw/groundwater/revisit/x.body`

**Checkpoint look-alikes**
- `data/checkpoints/groundwater.sqlite.bak`
- `data/checkpoints/groundwater2.sqlite`
- `data/checkpoints/groundwater_revisit_R00.sqlite`
- `data/checkpoints/groundwater_revisit_R7.sqlite`

**M2 sample areas**
- `data/checkpoints/groundwater_m2_sample.sqlite` when the M2 sample rule is off; M3 never allows it
- `data/raw/groundwater/m2_sample/x.body` when the M2 sample rule is off
- `data/processed/groundwater/m2_sample/x.csv` when the M2 sample rule is off

**Traversal and paths outside the project**
- `data/raw/groundwater/collection/../m2_sample/x.body` (traversal; `m3_paths` refuses it, and the
  walker never produces it)
- `../Aqua/x.body`
- `/data/raw/x.body`
- `E:/Aqua/x.body` (outside the project; the walker never sees it, the guard refuses it)

**Case variants (fail closed)**
- `Data/raw/groundwater/collection/x.body`
- `DATA/checkpoints/groundwater.sqlite`

**Other sources and model files**
- `data/raw/rainfall/x.json` (another source)
- `models/model.joblib`

**Audit report under the wrong milestone**
- `data/audit/m3/x.md` before M3 has started (allowed by the audit rule only once M3 has started)

**Transient files (a run is active or has crashed)**
- `data/checkpoints/groundwater.sqlite-journal`
- `data/checkpoints/groundwater.sqlite.lock`

Positive tests (allowed only with `m3_allowed=True`, reported with `m3_allowed=False`):
- `data/raw/groundwater/collection/master_agencies/a.body`
- `data/raw/groundwater/collection/data/2024/x.meta.json`
- `data/raw/groundwater/revisit/R01/data/x.body`
- `data/raw/groundwater/revisit/R99/x.json`
- `data/processed/groundwater/collection/observations.csv`
- `data/checkpoints/groundwater.sqlite`
- `data/checkpoints/groundwater_revisit_R07.sqlite`

`m3_collection_allowed` itself needs tests too. It must be False in each of these cases:
- no config;
- unreadable JSON;
- current milestone M2;
- M3 NOT STARTED;
- missing milestones list.

## 5. Order of application
1. The user starts M3 (`config/project.json`, `MILESTONES.md`). M2 must be COMPLETED first.
2. The verify_m0 owner applies §3 and §4.
3. Codex reviews the change. Only then may the first M3 file be written under `data/`.
