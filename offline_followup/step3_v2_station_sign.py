"""Per-station sign evidence for GGZ/HGZ depth (Step 3 v2, offline, read-only).

Classifies every (state, agency, mode, code, station) by the share of its non-zero readings that carry the
family's dominant sign: a station that is entirely reversed points to a station-level convention; scattered
opposite signs point to artesian / data-entry values. Nothing is normalised here; this is evidence only.
Run: .venv\\Scripts\\python.exe -B -m offline_followup.step3_v2_station_sign
"""
from __future__ import annotations

import csv
import gzip
import json
import math
from collections import Counter
from pathlib import Path

from offline_followup.step3_env_qa_v2 import GWL_PARTITIONS, RELEASE, SENTINELS, _write_csv


def station_class(neg: int, pos: int, code: str) -> str:
    exp, opp = (neg, pos) if code == "GGZ" else (pos, neg)
    if exp + opp == 0:
        return "NO_NONZERO_READINGS"
    if opp == 0:
        return "ALL_EXPECTED_SIGN"
    if exp == 0:
        return "ALL_REVERSED_SIGN"
    return "MIXED_MOSTLY_EXPECTED" if exp >= 0.9 * (exp + opp) else "MIXED_UNSTABLE"


def main() -> int:
    root = Path(".").resolve()
    cnt: dict[tuple, list[int]] = {}
    for gz in sorted((root / GWL_PARTITIONS).rglob("*.csv.gz")):
        with gzip.open(gz, "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            h = next(r)
            i = [h.index(k) for k in ("state", "agency", "acquisition_mode", "datatype_code", "station_code",
                                      "data_value")]
            for row in r:
                dc = row[i[3]]
                if dc not in ("GGZ", "HGZ"):
                    continue
                try:
                    v = float(row[i[5]])
                except ValueError:
                    continue
                if not math.isfinite(v) or v in SENTINELS or abs(v) > 500 or v == 0:
                    continue
                k = (row[i[0]], row[i[1]], row[i[2]], dc, row[i[4]])
                c = cnt.get(k)
                if c is None:
                    c = cnt[k] = [0, 0]
                c[0 if v < 0 else 1] += 1
    fam = Counter()
    fam_rows = Counter()
    for (st, ag, md, dc, _sc), (neg, pos) in cnt.items():
        cls = station_class(neg, pos, dc)
        fam[(st, ag, md, dc, cls)] += 1
        opp = pos if dc == "GGZ" else neg
        fam_rows[(st, ag, md, dc, cls)] += opp
    rows = [{"state": k[0], "agency": k[1], "acquisition_mode": k[2], "datatype_code": k[3], "station_class": k[4],
             "stations": v, "opposite_sign_readings": fam_rows[k]} for k, v in sorted(fam.items())]
    out = root / "data/audit" / RELEASE
    _write_csv(out / "gwl_station_sign_classes.csv", rows)
    tot = Counter()
    for r in rows:
        tot[r["station_class"]] += r["stations"]
    (out / "gwl_station_sign_summary.json").write_text(json.dumps({"stations_by_class": dict(tot)}, indent=1),
                                                         encoding="utf-8")
    print(json.dumps(dict(tot)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
