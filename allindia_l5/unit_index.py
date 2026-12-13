"""Map index for the API: every unit's centroid and, for Tier C, its district feature.

    .venv_geo\\Scripts\\python.exe -B -m allindia_l5.unit_index

Tiers A and B: centroid of the unit polygon in reports/aquaviz_units_v3.geojson. Tier C: centroid of the district
polygon in reports/aquaviz_districts_tier_c.geojson, matched exactly as export_outlines matched it. A unit with no
match gets null coordinates (never placed by guess).
"""
from __future__ import annotations

import json

from shapely.geometry import shape

from allindia_l5 import export_outlines as O

UNIT_SHAPES = O.ROOT / "reports/aquaviz_units_v3.geojson"
INDEX = O.ROOT / "reports/aquaviz_unit_index_v3.json"


def centroid(geometry: dict) -> list:
    c = shape(geometry).centroid
    return [round(c.y, 4), round(c.x, 4)]


def main() -> int:
    units = {f["properties"]["unit_id"]: centroid(f["geometry"]) + [None]
             for f in json.loads(UNIT_SHAPES.read_text(encoding="utf-8"))["features"]}
    districts = json.loads(O.DISTRICTS.read_text(encoding="utf-8"))["features"]
    by_code, by_name, _ = O.load_boundaries()
    tier_c, groups, _ = O.match_tier_c(by_code, by_name)
    assert len(groups) == len(districts), "district file is stale: rerun export_outlines"
    for i, ((code, members), f) in enumerate(zip(sorted(groups.items()), districts)):
        p = f["properties"]
        assert (p["district"], p["state"], p["units"]) == (*by_code[code][:2], len(members)), p
        c = centroid(f["geometry"]) + [i]
        units.update({u["unit_id"]: c for u in members})
    for u in tier_c:
        units.setdefault(u["unit_id"], [None, None, None])
    INDEX.write_text(json.dumps(units, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    print(INDEX.name, len(units), "units,", sum(v[0] is None for v in units.values()), "without coordinates,",
          f"{INDEX.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
