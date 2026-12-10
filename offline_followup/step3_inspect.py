"""Read-only Step 3 inspection of rainfall.sqlite, partitions.__building__, and GWL manifest."""
from __future__ import annotations

import gzip
import json
import sqlite3
from collections import Counter
from pathlib import Path


def inspect_rainfall() -> dict:
    con = sqlite3.connect("file:data/checkpoints/rainfall.sqlite?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    win_cols = [r[1] for r in cur.execute("PRAGMA table_info(windows)").fetchall()]
    win_stats = [
        dict(r)
        for r in cur.execute(
            "SELECT status, COUNT(1) AS windows FROM windows GROUP BY status ORDER BY status"
        )
    ]
    rev_by_state = {}
    rev_samples = [
        dict(r)
        for r in cur.execute(
            "SELECT * FROM windows WHERE status='REVIEW_REQUIRED' LIMIT 3"
        )
    ]
    obs_cols = [r[1] for r in cur.execute("PRAGMA table_info(observations)").fetchall()] if "observations" in tables else []
    obs_cnt = cur.execute("SELECT COUNT(1) FROM observations").fetchone()[0] if "observations" in tables else 0

    # Check partitions.__building__
    bdir = Path("data/processed/rainfall/collection/partitions.__building__")
    bfiles = sorted(p for p in bdir.rglob("*") if p.is_file()) if bdir.exists() else []
    sample_types = Counter()
    sample_units = Counter()
    sample_modes = Counter()
    if bfiles:
        with gzip.open(bfiles[0], "rt", encoding="utf-8") as f:
            for idx, line in enumerate(f):
                if idx >= 5000:
                    break
                rec = json.loads(line)
                sample_types[rec.get("datatypeCode") or rec.get("dataType") or rec.get("datatype")] += 1
                sample_units[rec.get("unitCode") or rec.get("unit")] += 1
                sample_modes[rec.get("acquisitionMode") or rec.get("mode")] += 1

    return {
        "tables": tables,
        "win_cols": win_cols,
        "obs_cols": obs_cols,
        "obs_table_count": obs_cnt,
        "windows_by_status": win_stats,
        "review_required_by_state": rev_by_state,
        "review_required_samples": rev_samples,
        "building_files_count": len(bfiles),
        "building_first_file": str(bfiles[0]) if bfiles else None,
        "building_first_file_sample_keys": list(json.loads(gzip.open(bfiles[0], "rt", encoding="utf-8").readline()).keys()) if bfiles else [],
        "building_sample_types": dict(sample_types),
        "building_sample_units": dict(sample_units),
        "building_sample_modes": dict(sample_modes),
    }


if __name__ == "__main__":
    print(json.dumps(inspect_rainfall(), indent=2))
