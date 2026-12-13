"""Level 6 map layers: all-India state outlines, and district shapes for the Tier C units (no certified unit polygon).

    .venv_geo\\Scripts\\python.exe -B -m allindia_l5.export_outlines

Source: the archived Bharat Maps BM_DISTRICT_CURRENT boundaries (32 States/UTs nationwide + the 4-state M7 file). State outlines are the union of
their districts (the archived BM_STATE_CURRENT file holds four states only). A district is coloured by the most
common last official category of its Tier C units; a tie goes to the more stressed one. Units whose district cannot
be matched by LGD code or by (state, name) are counted in the file, never placed by guess.
"""
from __future__ import annotations

import csv
import html
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from shapely import set_precision
from shapely.geometry import MultiPolygon, Polygon, mapping, shape
from shapely.ops import unary_union
from shapely.validation import make_valid

from allindia_l5.export_geojson import GRID, _round, polygonal

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data/processed/geography/nationwide/boundaries/BM_DISTRICT_CURRENT"
M7 = ROOT / "data/processed/geography/district_boundaries/bm_district_current_4326.geojson"  # the other 4 states
UNITS = ROOT / "models/model3_allindia_v3/units.csv"
CROSSWALK = ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv"
STATES = ROOT / "reports/aquaviz_state_outlines.geojson"
DISTRICTS = ROOT / "reports/aquaviz_districts_tier_c.geojson"
SEVERITY = ("Saline", "Safe", "Semi-Critical", "Critical", "Over-Exploited")
# Published spelling or old name -> LGD district code, reviewed by hand, used to draw this map only. Fragments that
# merge two names (several Chhattisgarh rows) and non-districts (Nazul Land) are deliberately left unmatched.
ALIAS = {"Andaman And Nicobar Islands": {"N & M ANDAMAN": 632, "NICOBAR": 603},
         "Andhra Pradesh": {"Nellore": 515, "Manyam": 743}, "Assam": {"KAMRUP (M)": 618, "SIBSAGAR": 300},
         "Bihar": {"EAST CHAMPARAN": 213, "WEST CHAMPARAN": 211, "KAIMUR": 200, "PURNEA": 214},
         "Chhattisgarh": {"GOURELA-PENDRA-MARWAHI": 734}, "Goa": {"GOA NORTH": 551},
         "Gujarat": {"DANG": 444, "PANCHMAHAL": 454}, "Haryana": {"GURGAON": 62, "MEWAT": 604},
         "Himachal Pradesh": {"Sirmour": 24}, "Jammu And Kashmir": {"Kupwarar": 8},
         "Jharkhand": {"EAST SINGHBHUM": 327, "PALAMAU": 338}, "Karnataka": {"Kalburgi": 538, "Kolara": 542},
         "Kerala": {"KASARGOD": 558, "KOZHIKKODE": 561},
         "Maharashtra": {"Ahmednagar": 466, "Mumbai Sub": 483, "Yawatmal": 500},
         "Manipur": {"CHURACHANPUR": 254}, "Odisha": {"KHURDA": 362}, "Punjab": {"Muktsar": 39, "SBS Nagar": 40},
         "Sikkim": {"Gyalsingh": 228},
         "Telangana": {"Jagtial": 681, "Jangaon": 689, "Komarambheem Asifabad": 699, "Mulug": 720,
                       "Peddapalle": 682, "Rajanna Siricilla": 683},
         "Uttar Pradesh": {"BAGPAT": 124, "BULANDSHAHAR": 134, "G.B.NAGAR": 144, "LAKHIMPUR KHERI": 159,
                           "RAIBARELI": 175, "MAUNATH BHANJAN": 168},
         "West Bengal": {"HAORA": 313, "HUGLI": 312, "KOCH BIHAR": 308, "KOLKATTA": 315, "PASCHIMBARDDHAMAN": 704,
                         "PURBA BARDDHAMAN": 306}}


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))


def feature(g, tol: float, props: dict) -> dict:
    g = set_precision(g.simplify(tol, preserve_topology=True), GRID)
    if not g.is_valid:
        g = set_precision(polygonal(make_valid(g)), GRID)
    assert g.is_valid and not g.is_empty, props
    return {"type": "Feature", "properties": props,
            "geometry": {"type": g.geom_type, "coordinates": _round(mapping(g)["coordinates"])}}


def fill_slivers(g):
    """Drop the small holes a union of neighbouring districts leaves behind."""
    parts = [Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area > 0.01])
             for p in (g.geoms if isinstance(g, MultiPolygon) else [g])]
    return unary_union(parts)


def write(path: Path, feats: list, **extra) -> None:
    path.write_text(json.dumps({"type": "FeatureCollection", **extra, "features": feats}, separators=(",", ":")),
                    encoding="utf-8")
    print(path.name, len(feats), "features,", f"{path.stat().st_size:,} bytes", extra)


def load_boundaries() -> tuple[dict, dict, dict]:
    by_code, by_name, states = {}, {}, defaultdict(list)
    for f in [*sorted(SRC.glob("*.geojson")), M7]:
        for ft in json.loads(f.read_text(encoding="utf-8"))["features"]:
            p, g = ft["properties"], make_valid(shape(ft["geometry"]))
            state = p["aquaviz_state"] if f == M7 else f.stem.replace("_", " ")
            g = polygonal(g)
            code = str(p["dist_lgd"])
            by_code[code] = (p["dtname"], state, g)
            by_name[(norm(state), norm(p["dtname"]))] = code
            states[state].append(g)
    return by_code, by_name, states


def match_tier_c(by_code: dict, by_name: dict) -> tuple[list, dict, Counter]:
    """Tier C units grouped by LGD district code, and the unmatched (state / district) counts."""
    by_name = dict(by_name)
    tier_c = [r for r in csv.DictReader(open(UNITS, encoding="utf-8", newline="")) if r["tier"] == "C"]
    # published district spellings the project's crosswalk already ties to one LGD code (PURNEA, JAGTIAL, ...)
    seen = defaultdict(set)
    for r in csv.DictReader(open(CROSSWALK, encoding="utf-8", newline="")):
        if r["district_lgd_code"] in by_code:
            seen[(norm(r["state"]), norm(r["district_as_published"]))].add(r["district_lgd_code"])
    for key, codes in seen.items():
        if len(codes) == 1:
            by_name.setdefault(key, next(iter(codes)))
    for state, names in ALIAS.items():
        for name, code in names.items():
            assert str(code) in by_code, name
            by_name[(norm(state), norm(name))] = str(code)
    groups, unmatched = defaultdict(list), Counter()
    for r in tier_c:
        code = r["district_lgd_code"]
        if code not in by_code:
            code = by_name.get((norm(r["state"]), norm(r["district_name"])))
        if code:
            groups[code].append(r)
        else:
            unmatched[f"{r['state']} / {r['district_name']}"] += 1
    return tier_c, groups, unmatched


def main() -> int:
    by_code, by_name, states = load_boundaries()
    write(STATES, [feature(fill_slivers(unary_union(gs)), 0.01, {"state": s}) for s, gs in sorted(states.items())])

    tier_c, groups, unmatched = match_tier_c(by_code, by_name)
    feats = []
    for code, units in sorted(groups.items()):
        name, state, g = by_code[code]
        n = Counter(u["last_category"] for u in units)
        top = max(n, key=lambda c: (n[c], SEVERITY.index(c)))
        rows = "<br>".join(html.escape(f"{u['unit_name']}: {u['last_category']} ({u['last_assessment_year']}), "
                                       f"Tier {u['tier']}") for u in sorted(units, key=lambda u: u["unit_name"]))
        feats.append(feature(g, 0.01, {
            "district": name, "state": state, "category": top, "units": len(units),
            "note": "Unit maps not available - shown by district",
            "unit_list": f'<div style="max-height:220px;overflow:auto">{rows}</div>'}))
    drawn = sum(f["properties"]["units"] for f in feats)
    assert drawn + sum(unmatched.values()) == len(tier_c)
    write(DISTRICTS, feats, tier_c_units=len(tier_c), units_shown=drawn, units_unmatched=dict(sorted(unmatched.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
