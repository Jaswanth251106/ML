"""Read-only stat snapshot of the legacy AquaViz folders (M2 evidence that they were not modified).

Walks each root, never opens files for writing, and records per root: file count, total bytes,
latest modification time and a SHA-256 digest of the sorted (relative path, size, mtime_ns)
listing. Two snapshots with equal digests show no file was added, removed, resized or modified.

Usage: .venv\\Scripts\\python.exe tools\\legacy_stat_snapshot.py <label> [--out data/audit/m2/legacy_stat_snapshots.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "audit" / "m2" / "legacy_stat_snapshots.json"


def legacy_roots() -> list[Path]:
    cfg = json.loads((ROOT / "config" / "project.json").read_text(encoding="utf-8"))
    roots = [Path(p) for p in cfg.get("read_only_references", [])]
    for note in (cfg.get("read_only_reference_notes") or {}).values():
        for token in str(note).split():
            if "$RECYCLE.BIN" in token:
                roots.append(Path(token.strip(".,;")))
    return roots


def snapshot(root: Path) -> dict:
    if not root.exists():
        return {"root": str(root), "exists": False}
    h = hashlib.sha256()
    n = size = 0
    latest = 0
    errors = 0
    rows = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        dirnames.sort()
        for name in filenames:
            p = Path(dirpath) / name
            try:
                st = p.stat()
            except OSError:
                errors += 1
                continue
            rows.append((p.relative_to(root).as_posix(), st.st_size, st.st_mtime_ns))
    for rel, sz, mt in sorted(rows):
        h.update(f"{rel}\t{sz}\t{mt}\n".encode("utf-8"))
        n += 1
        size += sz
        latest = max(latest, mt)
    return {"root": str(root), "exists": True, "files": n, "bytes": size, "stat_errors": errors,
            "latest_mtime_utc": datetime.fromtimestamp(latest / 1e9, timezone.utc).isoformat() if n else None,
            "listing_sha256": h.hexdigest()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("label")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    out = args.out if args.out.is_absolute() else ROOT / args.out
    out.resolve().relative_to(ROOT.resolve())          # never write outside the project
    data = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"snapshots": []}
    snap = {"label": args.label, "taken_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "roots": [snapshot(r) for r in legacy_roots()]}
    data["snapshots"].append(snap)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1), encoding="utf-8")
    for r in snap["roots"]:
        print(r["root"], r.get("files"), r.get("listing_sha256", "")[:16])
    if len(data["snapshots"]) >= 2:
        a, b = data["snapshots"][-2], data["snapshots"][-1]
        same = [x.get("listing_sha256") for x in a["roots"]] == [x.get("listing_sha256") for x in b["roots"]]
        print(f"compared with {a['label']!r}: {'UNCHANGED' if same else 'CHANGED'}")
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
