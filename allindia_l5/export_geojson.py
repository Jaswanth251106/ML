"""ALL-INDIA Level 5, item 5: reports/aquaviz_units_v3.geojson — one simplified certified polygon per v3 unit.

    .venv_geo\\Scripts\\python.exe -B -m allindia_l5.export_geojson      (shapely lives only in .venv_geo)

Properties per unit: tier, last official category and its assessment year, the frozen 2026 prediction (category,
change risk, method) from reports/prospective_2026/predictions_2026.csv. Units without a certified polygon (Tier C
and some others) cannot be drawn; they are counted in the sidecar manifest, never given a substitute shape.
Geometry: Douglas-Peucker with preserve_topology, tolerance raised until the file is < 25 MB; EPSG:4326, 4 decimals.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely import set_precision
from shapely.validation import make_valid

ROOT = Path(__file__).resolve().parents[1]
PRED = ROOT / "reports/prospective_2026/predictions_2026.csv"
ZONAL = ROOT / "data/processed/level7c/allindia_certified_zonal_features.csv"
OUT = ROOT / "reports/aquaviz_units_v3.geojson"
MAN = ROOT / "reports/aquaviz_units_v3.manifest.json"
CODE_KEY = {"LGD_BLOCK": "block_lgd", "LGD_SUBDISTRICT": "Subdt_LGD", "LGD_DISTRICT": "dist_lgd"}
LIMIT = 25 * 1024 * 1024
TOLERANCES = (0.002, 0.004, 0.008, 0.016)
GRID = 1e-4                                       # coordinates are written with 4 decimals (_round)
DISCLAIMER = "Screening estimate, not an official CGWB/GEC groundwater assessment."


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _round(o, nd=4):
    if isinstance(o, float):
        return round(o, nd)
    if isinstance(o, (list, tuple)):
        return [_round(x, nd) for x in o]
    return o


def polygons(keys: set[str]) -> dict:
    want = {}
    for z in csv.DictReader(open(ZONAL, encoding="utf-8", newline="")):
        if z["poly_key"] in keys:
            want.setdefault(z["geojson_source"], {})[(z["official_unit_id_type"], z["official_unit_id"])] = z["poly_key"]
    out = {}
    for src, w in sorted(want.items()):
        for ft in json.load(open(ROOT / src, encoding="utf-8"))["features"]:
            pr = ft["properties"]
            for t, k in CODE_KEY.items():
                pk = w.get((t, str(pr.get(k))))
                if pk and pk not in out and ft.get("geometry"):
                    out[pk] = shape(ft["geometry"])
    missing = keys - set(out)
    if missing:
        raise RuntimeError(f"{len(missing)} certified polygons not found: {sorted(missing)[:5]}")
    return out


FOUR = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
# What the v3 package serves (operator decision 2026-12-12): persistence in Tiers A/B (Tier A adds the change risk),
# official history only in Tier C. The frozen rf|none category is kept apart, as frozen_rf_category_2026.
SERVED_METHOD = {"A": "persistence_plus_change_risk", "B": "persistence", "C": "official_history"}


def served(r: dict) -> str | None:
    """The last published four-class category by C(2026); None for Tier C or without one (Saline counts as none)."""
    return r["prior_published_category"] if r["tier"] in ("A", "B") and r["prior_published_category"] in FOUR else None


def polygonal(g):
    """The polygon parts of a make_valid result (it can add stray lines or points)."""
    if g.geom_type in ("Polygon", "MultiPolygon"):
        return g
    parts = [p for p in getattr(g, "geoms", []) if p.geom_type in ("Polygon", "MultiPolygon")]
    return unary_union(parts)


def main() -> int:
    rows = list(csv.DictReader(open(PRED, encoding="utf-8", newline="")))
    drawn = [r for r in rows if r["poly_key"]]
    geoms = polygons({r["poly_key"] for r in drawn})
    for tol in TOLERANCES:
        feats, repaired = [], []
        for r in drawn:
            g = set_precision(geoms[r["poly_key"]].simplify(tol, preserve_topology=True), GRID)  # = the 4-decimal output
            if not g.is_valid:                   # source rings self-intersect in a few units; repair the map copy only
                g = set_precision(polygonal(make_valid(g)), GRID)
                repaired.append(r["unit_key"] or r["row_id"])
            if not g.is_valid or g.is_empty:
                raise RuntimeError(f"{r['unit_key'] or r['row_id']}: geometry still invalid after repair")
            feats.append({"type": "Feature", "geometry": {"type": g.geom_type, "coordinates": _round(mapping(g)["coordinates"])},
                          "properties": {"unit_id": r["unit_key"] or f"RECORD:{r['row_id']}", "state": r["state"],
                                         "district_lgd_code": r["district_lgd_code"], "unit_name": r["unit_name"],
                                         "unit_type": r["official_unit_type"], "tier": r["tier"],
                                         "category": r["last_category"],
                                         "last_assessment_year": int(r["last_assessment_year"]),
                                         "predicted_category_2026": served(r),
                                         "change_risk_2026": float(r["change_risk"]) if r["change_risk"] else None,
                                         "method_2026": SERVED_METHOD[r["tier"]],
                                         "frozen_rf_category_2026": r["predicted_category"] if r["tier"] == "A" else None}})
        fc = {"type": "FeatureCollection", "name": "aquaviz_units_v3", "disclaimer": DISCLAIMER, "features": feats}
        text = json.dumps(fc, separators=(",", ":"))
        if len(text.encode()) < LIMIT:
            break
    else:
        raise RuntimeError("GeoJSON stays above 25 MB at every tolerance")
    OUT.write_text(text, encoding="utf-8")
    man = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "path": OUT.name,
           "bytes": OUT.stat().st_size, "sha256": sha256(OUT), "simplify_tolerance_deg": tol,
           "features": len(feats), "units_total": len(rows), "units_without_certified_polygon": len(rows) - len(drawn),
           "units_without_polygon_by_tier": {t: sum(1 for r in rows if not r["poly_key"] and r["tier"] == t) for t in "ABC"},
           "geometries_repaired_with_make_valid": sorted(repaired),
           "source_predictions_sha256": sha256(PRED), "source_zonal_sha256": sha256(ZONAL), "disclaimer": DISCLAIMER}
    MAN.write_text(json.dumps(man, indent=1), encoding="utf-8")
    print(json.dumps(man, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
