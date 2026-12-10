"""Output manifest and final summary for an M8 build (checksums of every output; no timestamps inside datasets)."""
from __future__ import annotations

import os
from pathlib import Path

from .io_utils import sha256_file


def output_checksums(root: Path, dirs: list[Path]) -> list[dict]:
    out = []
    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if p.is_file() and not p.name.endswith(".part"):
                out.append({"path": os.path.relpath(p, root).replace("\\", "/"), "bytes": p.stat().st_size,
                            "sha256": sha256_file(p)})
    return out


def final_status(readiness: dict, written: dict, mode: str) -> str:
    if mode == "offline":
        return "OFFLINE_VALIDATION_SYNTHETIC_ONLY"
    if mode == "exploratory_snapshot":
        return "EXPLORATORY_SNAPSHOT_BUILD_NOT_FINAL"
    if readiness.get("blockers"):
        return "BLOCKED_BY_READINESS_GATES"
    if written.get("strict_unit_level") or written.get("gwl_rainfall_variant"):
        return "REAL_DATA_BUILD_COMPLETE"
    return "REAL_DATA_BUILD_RAN_NO_ELIGIBLE_ROWS"
