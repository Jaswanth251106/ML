"""M3 write-area protection (pure path rules; nothing here creates or deletes a file).

``tools/verify_m0.py`` (shared, not M3-owned) forbids every raw-data, checkpoint and collection path
except the bounded M2 sample (ADR-0004). M3 needs a *narrow* allowance once the user has started M3.
This module holds that allowance as data and as pure functions so it can be reviewed and tested
before anybody changes the shared verifier. The proposed verifier patch, which reuses exactly these
rules, is documented in ``docs/architecture/m3_planning/M3_verify_m0_path_allowance_proposal.md``.

Allowed M3 write areas (all only while M3 has started, i.e. M3 is not NOT STARTED and the project's
current milestone is M3 or later):

- ``data/raw/groundwater/collection/``      response bodies (``.body``) and sidecars (``.json``)
- ``data/raw/groundwater/revisit/R<NN>/``   the same, one folder per revisit round (R01..R99)
- ``data/processed/groundwater/collection/`` export tables (``.csv``, ``.json``)
- ``data/checkpoints/groundwater.sqlite``   the M3 collection checkpoint (exact name)
- ``data/checkpoints/groundwater_revisit_R<NN>.sqlite`` one checkpoint per revisit round
- ``data/audit/m3/``                        already covered by verify_m0's milestone audit-report rule

Everything else stays forbidden: other names, other suffixes, look-alike folders
(``collection_old/``, ``revisit/R1/``), path traversal, case variants (fail closed), legacy projects
and the M2 sample areas (closed to M3 writes; read-only evidence).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path, PurePosixPath

from .config import PROJECT_ROOT, UnsafePathError, _is_within, _resolved, legacy_roots

M3_DIRS: dict[str, frozenset[str]] = {
    "data/raw/groundwater/collection/": frozenset({".body", ".json"}),
    "data/processed/groundwater/collection/": frozenset({".csv", ".json"}),
}
M3_DIR_PATTERNS: list[tuple[re.Pattern, frozenset[str]]] = [
    (re.compile(r"^data/raw/groundwater/revisit/R(0[1-9]|[1-9][0-9])/"), frozenset({".body", ".json"})),
]
M3_FILES = frozenset({"data/checkpoints/groundwater.sqlite"})
M3_FILE_PATTERNS = [re.compile(r"^data/checkpoints/groundwater_revisit_R(0[1-9]|[1-9][0-9])\.sqlite$")]
M3_AUDIT_DIR = "data/audit/m3/"
M2_SAMPLE_AREAS = ("data/raw/groundwater/m2_sample/", "data/processed/groundwater/m2_sample/",
                   "data/checkpoints/groundwater_m2_sample.sqlite")
# SQLite and the writer lock create these next to a checkpoint while a run is active; they are allowed
# for the guard (a run needs them) but a verifier should report them as "run active or crashed".
TRANSIENT_SUFFIXES = ("-journal", "-wal", "-shm", ".lock")


def _clean_rel(rel: str) -> str | None:
    """A normalised project-relative POSIX path, or None if it is absolute, empty or traverses."""
    if not isinstance(rel, str) or not rel or "\\" in rel or ":" in rel:
        return None
    p = PurePosixPath(rel)
    if p.is_absolute() or any(part in ("", ".", "..") for part in rel.split("/")):
        return None
    return p.as_posix()


def m3_path_allowed(rel: str, include_transient: bool = False) -> bool:
    """True if ``rel`` (project-relative, POSIX, exact case) lies in an M3 write area with an allowed suffix.

    ``include_transient`` additionally allows the SQLite journal/WAL/SHM files and the writer lock of an
    allowed checkpoint (needed by the write guard while a run is active; a verifier should not use it).
    """
    r = _clean_rel(rel)
    if r is None:
        return False
    if r.startswith(M2_SAMPLE_AREAS):
        return False
    suffix = PurePosixPath(r).suffix.lower()
    name_ok = PurePosixPath(r).name not in ("", ".body", ".json", ".csv")
    for d, sfx in M3_DIRS.items():
        if r.startswith(d) and len(r) > len(d) and suffix in sfx and name_ok:
            return True
    for pat, sfx in M3_DIR_PATTERNS:
        m = pat.match(r)
        if m and len(r) > m.end() and suffix in sfx and name_ok:
            return True
    candidates = [r]
    if include_transient:
        candidates += [r[: -len(t)] for t in TRANSIENT_SUFFIXES if r.endswith(t)]
    for c in candidates:
        if c in M3_FILES or any(p.match(c) for p in M3_FILE_PATTERNS):
            return True
    return False


def m3_started(project_cfg: dict) -> bool:
    """Mirrors verify_m0's M2 rule: current milestone >= M3 and M3 not NOT STARTED. Strict on bad input."""
    try:
        cur = str(project_cfg.get("current_milestone", ""))
        idx = int(cur[1:]) if cur[:1].upper() == "M" and cur[1:].isdigit() else -1
        status = {m["id"]: m.get("status") for m in project_cfg["milestones"]}
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return idx >= 3 and status.get("M3") not in (None, "NOT STARTED")


def read_project_cfg(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def guard_m3_write(path: Path, project_cfg: dict, project_root: Path = PROJECT_ROOT,
                   legacy: list[Path] | None = None) -> Path:
    """Return the resolved path if an M3 component may write it now, else raise UnsafePathError.

    Order: outside the project or inside a legacy folder -> refused; inside ``data/`` -> must be an M3
    write area (``m3_path_allowed`` with transient files) or ``data/audit/m3/`` AND M3 must have started;
    elsewhere in the project (``logs/``, docs) -> allowed. Symlinks and junctions are resolved first,
    so a link that points into a legacy folder or outside the project is refused.
    """
    root = _resolved(project_root)
    p = _resolved(path if Path(path).is_absolute() else root / path)
    if not _is_within(p, root):
        raise UnsafePathError(f"refusing to write outside {root}: {p}")
    for lr in (legacy if legacy is not None else legacy_roots()):
        if _is_within(p, lr):
            raise UnsafePathError(f"refusing to write inside read-only legacy folder {lr}: {p}")
    rel = p.relative_to(root).as_posix()
    if os.path.normcase(rel.split("/")[0]) != os.path.normcase("data"):
        return p
    if rel.split("/")[0] != "data":
        raise UnsafePathError(f"refusing a case variant of data/: {rel}")
    in_area = m3_path_allowed(rel, include_transient=True) or (
        rel.startswith(M3_AUDIT_DIR) and len(rel) > len(M3_AUDIT_DIR))
    if not in_area:
        raise UnsafePathError(f"refusing to write {rel}: not an M3 write area")
    if not m3_started(project_cfg):
        raise UnsafePathError(f"refusing to write {rel}: M3 has not been started by the user")
    return p


def guard_profile(profile, project_cfg: dict, project_root: Path = PROJECT_ROOT) -> list[str]:
    """Problems with a profile's write paths for M3 use (empty list = all writable now)."""
    probs = []
    for label, p in (("checkpoint", profile.checkpoint_path), ("raw_dir", Path(profile.raw_dir) / "x.body"),
                     ("processed_dir", Path(profile.processed_dir) / "x.csv"), ("audit_dir", Path(profile.audit_dir) / "x.md")):
        try:
            guard_m3_write(p, project_cfg, project_root)
        except UnsafePathError as exc:
            probs.append(f"{label}: {exc}")
    return probs
