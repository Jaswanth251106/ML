"""ALL-INDIA Level 2: unit registry, station matching, H12 features v3, TRANSITIONS, tier tables (ADR-0020).

Offline: reads only files already on disk; no network; no training. Run with .venv_ml:
    .venv_ml\\Scripts\\python.exe -B -m allindia_l2.build

Reuses Step 4 location QA / GWL gates (offline_followup.step4_h12_dataset), the Step 3 v3 window rules and the
Level 7C feature definitions (level7c_features.checks; build_v2 formulas copied where build_v2 cannot be imported
because it pulls in shapely, which .venv_ml does not have).
GWL source per state: India-WRIS reconciled export for MP/OD/RJ/KL (as in Level 7C); NWDP manual series with unit
'm' elsewhere (M8 readiness ruling: provisionally usable, positive = below ground). NWDP telemetry and rows without
a unit are excluded, so Telemetric columns are missing outside the four WRIS states.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import shutil
import statistics
import sys
from array import array
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from allindia_l2 import rules  # noqa: E402
from level7c_features import checks  # noqa: E402
from offline_followup import step3_v3_corrections as v3  # noqa: E402
from offline_followup import step4_h12_dataset as s4  # noqa: E402
from offline_preparation.features.leakage import assert_no_leakage  # noqa: E402

csv.field_size_limit(10 ** 9)
RELEASE = "level2_20261212"
OUT_BASE = ROOT / "data/processed/allindia"
OUT = OUT_BASE / RELEASE
REGISTRY = OUT_BASE / "unit_registry.csv"
CROSSWALK = ROOT / "data/processed/geography/nationwide/label_geography_crosswalk.csv"
LABELS = ROOT / "data/processed/groundwater_labels/nationwide/corrected_labels.csv"
PRIOR_ONLY = ROOT / "data/processed/groundwater_labels/level7a_prior_only_20261211/prior_only_labels.csv"
APPROVED = ROOT / "config/label_availability_approved.json"
ZONAL = ROOT / "data/processed/level7c/allindia_certified_zonal_features.csv"
ZONAL_MANIFEST = ROOT / "data/processed/level7c/manifest.json"
M7_DISTS = ROOT / "data/processed/geography/district_boundaries/bm_district_current_4326.geojson"
NAT_DISTS = ROOT / "data/processed/geography/nationwide/boundaries/BM_DISTRICT_CURRENT"
NWDP = ROOT / "data/processed/nwdp/groundwater/partitions"
IMD7B = ROOT / "data/processed/rainfall_imd_gridded/level7b_imd_rf25_block_daily_v1"
IMDNW = ROOT / "data/processed/rainfall_imd_gridded/imd_rf25_nationwide_v1"
WRIS_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Kerala")
ELIGIBLE = {"VERIFIED_FOUR_CLASS", "VERIFIED_SALINE"}
MODES = ("manual", "telemetric")
DEPTH = ("pre_monsoon_depth_m", "post_monsoon_depth_m", "fluctuation_m", "window_median_depth_m",
         "march_recession_depth_m")
TREND_FIRST_YEAR, IMD_FIRST_YEAR = 2020, 2018
WORLDCOVER = [("2020", "2021-10-20"), ("2021", "2022-10-28")]     # (map year, publication date), as Level 7C
WORLDPOP_PUB = "2020-06-20"
CODE_KEY = {"LGD_BLOCK": "block_lgd", "LGD_SUBDISTRICT": "Subdt_LGD", "LGD_DISTRICT": "dist_lgd"}
OBS = "OK_OBSERVATION_DATE_LE_CUTOFF"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def _fmt(x, nd: int = 4) -> str:
    return "" if x is None else f"{x:.{nd}f}"


def _f(s):
    return float(s) if s not in (None, "") else None


# ------------------------------------------------------------------------------------------------ labels
def load_labels() -> list[dict]:
    soe = {}
    with open(LABELS, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            soe[r["record_id"]] = (r["extraction_stage_percent"], r["source_document_id"])
    appr = json.loads(APPROVED.read_text(encoding="utf-8"))["allindia"]["state_year"]
    out = []
    with open(CROSSWALK, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["verified_eligibility"] not in ELIGIBLE:
                continue
            s, doc = soe[r["record_id"]]
            y = r["assessment_year"]
            lgd = f"{r['official_unit_id_type']}:{r['official_unit_id']}" \
                if r["identity_status"] == "IDENTITY_VERIFIED" and r["official_unit_id_type"] else ""
            out.append({"record_id": r["record_id"], "state": r["state"], "state_lgd": r["state_lgd_code"],
                        "assessment_year": int(y), "district_lgd_code": r["district_lgd_code"],
                        "district_as_published": r["district_as_published"],
                        "unit_name": r["unit_name_as_published"], "official_unit_type": r["official_unit_type"],
                        "lgd_identity": lgd, "identity_status": r["identity_status"],
                        "geometry_status": r["geometry_status"], "geometry_vintage": r["geometry_source_vintage"],
                        "poly_key": lgd if r["geometry_status"] == "GEOMETRY_CERTIFIED" else "",
                        "category": r["category"], "is_saline": r["category"] == "Saline",
                        "soe": _f(s), "source_document_id": doc,
                        "availability": (appr.get(y, {}).get(r["state"]) or {}).get("date")})
    return out


# ------------------------------------------------------------------------------------------------ geometry
def _merge(geoms: list[dict]) -> dict:
    """Districts of one state as one MultiPolygon (no union needed: the even-odd test runs per part)."""
    parts = []
    for g in geoms:
        parts += [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    return {"type": "MultiPolygon", "coordinates": parts}


def state_layer(canon: dict) -> tuple[s4.PolygonLayer, list[str]]:
    """State polygons named as in the crosswalk (via state LGD code; the M7 file carries aquaviz_state)."""
    by = defaultdict(list)
    srcs = [M7_DISTS] + sorted(NAT_DISTS.glob("*.geojson"))
    for p in srcs:
        for ft in s4.iter_features(p):
            if ft.get("geometry"):
                pr = ft["properties"]
                by[canon.get(str(pr.get("state_lgd")), pr.get("aquaviz_state"))].append(ft["geometry"])
    lay = s4.PolygonLayer()
    for st, gs in sorted(by.items()):
        lay.add(st, {"state": st}, _merge(gs))
    return lay, [_rel(p) for p in srcs]


def unit_layers(zonal: dict) -> tuple[dict, dict]:
    """One PolygonLayer per LGD unit type, keyed by poly_key, from the files the zonal features were cut from."""
    by_file = defaultdict(dict)
    for pk, z in zonal.items():
        by_file[z["geojson_source"]][(z["official_unit_id_type"], z["official_unit_id"])] = pk
    layers, files = {}, {}
    for src, want in sorted(by_file.items()):
        files[src] = sha256(ROOT / src)
        for ft in s4.iter_features(ROOT / src):
            pr = ft["properties"]
            for t, k in CODE_KEY.items():
                pk = want.get((t, str(pr.get(k))))
                if pk is None:
                    continue
                lay = layers.setdefault(t, s4.PolygonLayer())
                if pk not in lay.index:
                    lay.add(pk, {"state": zonal[pk]["state"], "district": pr.get("district") or pr.get("dtname") or "",
                                 "block_lgd": pk}, ft["geometry"])
    missing = [pk for pk, z in zonal.items() if pk not in layers.get(z["official_unit_id_type"], s4.PolygonLayer()).index]
    if missing:
        raise RuntimeError(f"{len(missing)} certified polygons not found in their geojson source: {missing[:5]}")
    return layers, files


# ------------------------------------------------------------------------------------------------ GWL
def collapse_days(days: dict) -> tuple[dict, int]:
    """date -> set of values -> (date -> value, number of days dropped because their values conflict)."""
    kept, bad = {}, 0
    for d, vs in days.items():
        if len(vs) == 1:
            kept[d] = next(iter(vs))
        else:
            bad += 1
    return kept, bad


def _add(gs: dict, key: tuple, d: date, depth: float, code: str) -> None:
    st, ag, md, sc = key
    for t in v3.target_years_for(d):
        k = (st, t, md, ag, sc)
        bit = 1 << v3.day_index(t, d)
        w = gs["win"].get(k)
        if w is None:
            gs["win"][k] = [1, bit, {code}]
        else:
            w[0] += 1; w[1] |= bit; w[2].add(code)
        sv = gs["vals"].setdefault(k, {"all": array("d"), "pre_monsoon_AM": array("d"), "post_monsoon_OND": array("d"),
                                       "late_window_march_recession": array("d"), "dmin": d, "dmax": d})
        sv["all"].append(depth)
        sv["dmin"], sv["dmax"] = min(sv["dmin"], d), max(sv["dmax"], d)
        sea = s4.season_of(t, d)
        if sea:
            sv[sea].append(depth)


def stream_nwdp(canon: dict, log=print) -> tuple[dict, dict, dict]:
    """NWDP manual unit-m readings, Apr 2020 .. Mar 2024, outside the WRIS states. Same structure as s4.stream_gwl."""
    days = defaultdict(lambda: defaultdict(set))
    meta, stat, files = {}, Counter(), {}
    for p in sorted(NWDP.glob("state=*/year=*/*.csv.gz")):
        if not 2020 <= int(p.parent.name.split("=")[1]) <= 2024:
            continue
        files[_rel(p)] = sha256(p)
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["observation_type"] != "GWL_MANUAL" or r["unit"] != "m":
                    stat[f"EXCLUDED_{r['observation_type']}_unit_{r['unit']}"] += 1
                    continue
                st = canon.get(r["state_lgd"])
                if st is None:
                    stat[f"EXCLUDED_STATE_LGD_UNMAPPED:{r['state_lgd']}"] += 1
                    continue
                if st in WRIS_STATES:
                    stat["SKIPPED_WRIS_STATE"] += 1
                    continue
                try:
                    d = date.fromisoformat(r["obs_date"])
                except ValueError:
                    stat["EXCLUDED_UNPARSEABLE_DATE"] += 1
                    continue
                if not v3.target_years_for(d):
                    continue
                key = (st, r["agency"], "Manual", r["station_id"])
                m = meta.get(key)
                if m is None:
                    m = meta[key] = {"coords": Counter(), "districts": Counter(), "rows": 0, "source": "NWDP_MANUAL_M"}
                m["rows"] += 1
                c = (r["latitude"], r["longitude"])
                if len(m["coords"]) < 20 or c in m["coords"]:
                    m["coords"][c] += 1
                if len(m["districts"]) < 5:
                    m["districts"][r["district_label"]] += 1
                days[key][d].add(_f(r["value"]) if r["value"] not in ("", None) else None)
    gs = {"meta": meta, "sign": {}, "win": {}, "vals": {}}
    for key, dd in days.items():
        kept, bad = collapse_days(dd)
        stat["EXCLUDED_DAY_CONFLICTING_VALUES"] += bad
        e = o = 0
        for d, v in kept.items():
            # NWDP manual 'm' = depth below ground, positive (M8 ruling): the strict WRIS HGZ reading rule applies.
            s, depth = v3.depth_reading(v, "HGZ")
            stat[f"NWDP:{s}"] += 1
            e += s == "SIGN_CONVENTION_EMPIRICAL"
            o += s == "SIGN_AMBIGUOUS"
            if depth is not None:
                _add(gs, key, d, depth, "HGZ")
        gs["sign"][key] = [e, o]
    log(f"[{_now()}] NWDP: {len(meta)} manual stations, {len(files)} files")
    return gs, dict(stat), files


def stream_wris(log=print) -> tuple[dict, dict]:
    inp = s4.Inputs(root=ROOT, pilot_states=WRIS_STATES)
    hashes = s4.verify_inputs(inp)
    gs = s4.stream_gwl(inp, collect_values=True)
    for m in gs["meta"].values():
        m["source"] = "INDIA_WRIS_RECONCILED"
    log(f"[{_now()}] WRIS: {len(gs['meta'])} stations")
    return gs, hashes


def match_stations(gs: dict, states: s4.PolygonLayer, layers: dict) -> tuple[dict, list[dict]]:
    """Step 4 location QA with the state test on district-derived state polygons and strict containment in every
    certified unit layer. Returns station -> {unit type: poly_key} and the QA rows."""
    all_states = set(states.index)
    blocks = layers.get("LGD_BLOCK", s4.PolygonLayer())
    assign, qa = {}, []
    for key, m in sorted(gs["meta"].items()):
        st, ag, md, sc = key
        dist = m["districts"].most_common(1)[0][0] if m["districts"] else ""
        q = s4.station_location_qa("GWL", st, ag, sc, m["coords"], dist, states, blocks, all_states)
        got = {}
        if q["location_status"] == "LOCATED_IN_FILED_STATE":
            lat, lon = float(q["latitude_original"]), float(q["longitude_original"])
            for t, lay in layers.items():
                status, pk = s4.assign_block(lay, st, lon, lat)
                q[f"assignment_{t}"] = status
                if status == "ASSIGNED":
                    got[t] = pk
        q.update({"acquisition_mode": md, "gwl_source": m["source"], "rows_total": m["rows"],
                  "assigned_poly_keys": "|".join(sorted(got.values())),
                  "station_status": "ASSIGNED" if got else
                  ("LOCATED_NO_CERTIFIED_UNIT" if q["location_status"] == "LOCATED_IN_FILED_STATE"
                   else q["location_status"])})
        assign[key] = got
        qa.append(q)
    return assign, qa


def unit_gwl(gs: dict, elig: dict, assign: dict) -> tuple[dict, dict]:
    """(poly_key, T, mode) -> station features (primary >= 4 same-cycle gate, sign-restricted) and Level 7C trends."""
    by = defaultdict(list)
    series = defaultdict(lambda: defaultdict(dict))          # (station, poly_key) -> season -> {Y: median}
    for k, e in elig.items():
        st, t, md, ag, sc = k
        if not e["sign_restricted"]:
            continue
        sv = gs["vals"][k]
        for pk in assign.get((st, ag, md, sc), {}).values():
            if e["primary_ge4_same_cycle"]:
                by[(pk, t, md)].append(s4.gwl_station_features(sv))
            for season, sk in (("pre_monsoon", "pre_monsoon_AM"), ("post_monsoon", "post_monsoon_OND")):
                if len(sv[sk]):
                    series[(st, ag, md, sc, pk)][season][t - 2] = (statistics.median(sv[sk]), sv["dmax"])
    trends = {}
    for (st, ag, md, sc, pk), seasons in series.items():
        for t in rules.TARGET_YEARS:
            for season, ser in seasons.items():
                pts = [(y, v[0]) for y, v in ser.items() if TREND_FIRST_YEAR <= y <= t - 2]
                s = checks.sen_slope(pts) if len(pts) >= 2 else None
                if s is None:
                    continue
                o = trends.setdefault((pk, t, md.lower()), {"pre_monsoon": [], "post_monsoon": [], "years": [],
                                                           "dmax": []})
                o[season].append(s)
                o["dmax"] += [v[1] for y, v in ser.items() if TREND_FIRST_YEAR <= y <= t - 2]
                if season == "pre_monsoon":
                    o["years"].append(len(pts))
    return by, trends


# ------------------------------------------------------------------------------------------------ IMD
def imd_units(zonal: dict) -> tuple[dict, dict]:
    """(poly_key, T) -> Level 7C IMD columns from the daily block / district releases (hash-checked).
    shortcut: Karnataka taluks (LGD_SUBDISTRICT) have no daily release -> IMD missing; cut them from the grid with
    .venv_geo if they are needed."""
    want = defaultdict(dict)                                   # release dir -> code -> poly_key
    for pk, z in zonal.items():
        t, c = z["official_unit_id_type"], z["official_unit_id"]
        if t == "LGD_BLOCK":
            want["7B" if z["state"] in WRIS_STATES else "NW_BLOCK"][c] = pk
        elif t == "LGD_DISTRICT":
            want["NW_DIST"][c] = pk
    srcs = {"7B": (IMD7B, "daily/", "block_lgd", "block_registry.csv"),
            "NW_BLOCK": (IMDNW, "daily_block_remaining/", "block_lgd", "block_remaining_registry.csv"),
            "NW_DIST": (IMDNW, "daily_district/", "dist_lgd", "district_registry.csv")}
    wy = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    js = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    land, hashes = {}, {}
    for rel_id, (d, prefix, code_col, reg) in srcs.items():
        man = json.loads((d / "manifest.json").read_text(encoding="utf-8-sig"))
        hashes[_rel(d / "manifest.json")] = sha256(d / "manifest.json")
        codes = want[rel_id]
        with open(d / reg, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r[code_col] in codes:
                    land[codes[r[code_col]]] = r["imd_land_area_fraction"]
        for rel, meta in sorted(man["outputs"].items()):
            if not rel.startswith(prefix) or not rel.endswith(".csv.gz"):
                continue
            p = d / rel
            h = sha256(p)
            if h != meta["sha256"]:
                raise RuntimeError(f"{rel} does not match its IMD release manifest")
            hashes[_rel(p)] = h
            with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    pk = codes.get(r[code_col])
                    if pk is None or r["rain_mm"] == "":
                        continue
                    dd = date.fromisoformat(r["date"])
                    mm = float(r["rain_mm"])
                    w = wy[pk][dd.year if dd.month >= 4 else dd.year - 1]
                    w[0] += 1; w[1] += mm
                    if 6 <= dd.month <= 9:
                        j = js[pk][dd.year]
                        j[0] += 1; j[1] += mm
    out = {}
    for pk in zonal:
        for t in rules.TARGET_YEARS:
            y = t - 2
            full_wy = {yy: v[1] for yy, v in wy[pk].items()
                       if v[0] == (date(yy + 1, 4, 1) - date(yy, 4, 1)).days and IMD_FIRST_YEAR <= yy <= y}
            full_js = {yy: v[1] for yy, v in js[pk].items() if v[0] == 122 and IMD_FIRST_YEAR <= yy <= y}
            cur_w, cur_j = full_wy.get(y), full_js.get(y)
            mw = statistics.fmean(full_wy.values()) if full_wy else None
            mj = statistics.fmean(full_js.values()) if full_js else None
            out[(pk, t)] = {
                "imd_monsoon_jjas_total_mm": _fmt(cur_j, 1), "imd_water_year_total_mm": _fmt(cur_w, 1),
                "imd_water_year_anomaly_pct": _fmt(100 * (cur_w - mw) / mw if cur_w is not None and mw else None, 2),
                "imd_monsoon_anomaly_pct": _fmt(100 * (cur_j - mj) / mj if cur_j is not None and mj else None, 2),
                "imd_land_area_fraction": land.get(pk, "")}
    return out, hashes


def static_row(z: dict | None, t: int) -> dict:
    v = checks.latest_vintage(WORLDCOVER, t)
    if z is None:
        return {"worldcover_cropland_share": "", "worldcover_vintage": v or "", "worldpop_density_per_km2": ""}
    if date.fromisoformat(WORLDPOP_PUB) > checks.cutoff(t):
        raise RuntimeError("WorldPop vintage published after C(T)")
    return {"worldcover_cropland_share": z[f"worldcover_{v}_cropland_share"] if v else "",
            "worldcover_vintage": v or "", "worldpop_density_per_km2": z["worldpop_2020_density_per_km2"]}


# ------------------------------------------------------------------------------------------------ dictionary v3
def dictionary() -> list[dict]:
    rows = []

    def d(col, role, definition, unit="", span="", source="", status="", pred=False):
        rows.append({"column": col, "role": role, "definition": definition, "unit": unit, "time_span": span,
                     "source": source, "availability_status": status, "allowed_as_predictor": pred})

    for c, r, x in (("row_id", "ID", "crosswalk record_id of the label row"), ("state", "ID", "state (LGD name)"),
                    ("target_year", "ID", "official assessment year T"),
                    ("unit_key", "ID", "LGD identity (type:code) if IDENTITY_VERIFIED, else empty"),
                    ("poly_key", "ID", "certified polygon key (empty = no certified polygon)"),
                    ("official_unit_type", "ID", "unit type as recorded in the crosswalk"),
                    ("unit_name", "ID", "unit name as published"),
                    ("district_lgd_code", "GROUP", "LGD district: key for district-held-out evaluation"),
                    ("official_category", "TARGET", "official GEC category of the label row (Saline kept as published)"),
                    ("is_saline", "TARGET", "True if the published category is Saline (excluded from four-class targets)"),
                    ("tier", "AUDIT_ONLY", "ADR-0020 tier of the unit-year (A/B/C); tiers are never pooled"),
                    ("downgrade_reason", "AUDIT_ONLY", "why the unit-year sits below its state's tier"),
                    ("holdout_status", "AUDIT_ONLY", "DEVELOPMENT; 2025: SEEN_ONCE for MP/OD/RJ, else SEALED"),
                    ("prediction_cutoff", "AUDIT_ONLY", "C(T) = 31 March T-1"),
                    ("label_availability", "AUDIT_ONLY", "this row's own label availability (config allindia block)"),
                    ("prior_assessment_year", "AUDIT_ONLY", "assessment year A* of the prior"),
                    ("prior_availability", "AUDIT_ONLY", "availability date of A* (<= C(T), asserted)"),
                    ("gwl_source", "QUALITY", "INDIA_WRIS_RECONCILED / NWDP_MANUAL_M / NONE")):
        d(c, r, x)
    for m in MODES:
        src = ("India-WRIS reconciled (MP/OD/RJ/KL) or NWDP manual unit m (other states)" if m == "manual"
               else "India-WRIS reconciled (MP/OD/RJ/KL only; NWDP telemetry excluded)")
        base = f"{src}, strict depth, {m.title()} mode, stations passing the >= 4 same-cycle gate in the unit polygon"
        d(f"gwl_{m}_n_stations", "QUALITY", f"{base}: station count (never a predictor)", "count",
          "1 Apr T-2 .. 31 Mar T-1", src, OBS)
        for c, span in zip(DEPTH, ("1 Apr-31 May T-2", "1 Oct-31 Dec T-2", "T-2 cycle", "1 Apr T-2 .. 31 Mar T-1",
                                   "1-31 Mar T-1")):
            d(f"gwl_{m}_{c}", "FEATURE", f"{base}: median over stations of the station median (Level 7C v1)", "m",
              span, src, OBS, True)
            d(f"gwl_{m}_{c}_state_year_z", "FEATURE", f"z-score of gwl_{m}_{c} within (tier, state, T) over the tier "
              "table's rows (sample sd); missing if fewer than 5 values or zero spread", "", span, "derived", OBS, True)
        for season in ("pre_monsoon", "post_monsoon"):
            d(f"gwl_{m}_{season}_trend_m_per_yr", "FEATURE", f"{src}: median over the unit's stations of the "
              f"Theil-Sen slope of the yearly {season} median over Y = 2020..T-2 (>= 2 years); positive = deepening",
              "m/year", "Apr 2020 .. Dec T-2", src, OBS, True)
        d(f"gwl_{m}_trend_n_stations", "QUALITY", "stations contributing to the pre-monsoon trend", "count", "", "derived", OBS)
        d(f"gwl_{m}_trend_max_years", "QUALITY", "most years any contributing station has (pre)", "count", "", "derived", OBS)
    lab = "CGWB GEC assessments (crosswalk + corrected labels), LGD identity"
    st = "OK_APPROVED_LABEL_DATE_LE_CUTOFF"
    d("prior_published_category", "FEATURE", "ADR-0020: category of the latest assessment A* < T of the same "
      "LGD-identified unit with availability <= C(T); MISSING otherwise", "category", "labels available <= C(T)", lab, st, True)
    d("prior_published_soe_pct", "FEATURE", "published stage of extraction of A*", "%", "", lab, st, True)
    d("prior_distance_to_boundary_pct", "FEATURE", "prior SoE minus the nearest GEC limit (70/90/100), signed", "%",
      "", lab, st, True)
    d("prior_soe_change_pct", "FEATURE", "SoE(A*) - SoE(A**), A** the next earlier available assessment", "%", "",
      lab, st, True)
    imd = "IMD 0.25-degree gridded daily rainfall (Level 7B block / nationwide block + district releases)"
    d("imd_monsoon_jjas_total_mm", "FEATURE", f"{imd}: JJAS T-2 total (all 122 days present)", "mm", "1 Jun-30 Sep T-2", imd, OBS, True)
    d("imd_water_year_total_mm", "FEATURE", f"{imd}: water-year total (all days present)", "mm", "1 Apr T-2 .. 31 Mar T-1", imd, OBS, True)
    d("imd_water_year_anomaly_pct", "FEATURE", f"{imd}: water year T-2 vs mean of full water years 2018..T-2", "%",
      "Apr 2018 .. 31 Mar T-1", imd, OBS, True)
    d("imd_monsoon_anomaly_pct", "FEATURE", f"{imd}: JJAS T-2 vs mean of full JJAS 2018..T-2", "%",
      "Jun 2018 .. Sep T-2", imd, OBS, True)
    d("imd_land_area_fraction", "QUALITY", "share of the unit covered by IMD land cells", "fraction", "", imd)
    d("worldcover_cropland_share", "FEATURE", "ESA WorldCover cropland share; latest map published <= C(T) "
      "(none for T=2022)", "fraction", "map year", "ESA WorldCover", "OK_VINTAGE_PUBLISHED_LE_CUTOFF", True)
    d("worldcover_vintage", "QUALITY", "WorldCover map year used (empty = none published by C(T))")
    d("worldpop_density_per_km2", "FEATURE", "WorldPop 2020 1 km UN-adjusted population / geodesic unit area",
      "persons/km2", "2020", "WorldPop", "OK_VINTAGE_PUBLISHED_LE_CUTOFF", True)
    d("aquifer_type", "FEATURE_PENDING_SOURCE", "principal aquifer type (categorical); no source on disk "
      "(data/raw/static_layers/aquifer_probe is empty); MISSING for every row", "category", "", "CGWB aquifer map (not acquired)",
      "PENDING_SOURCE_NOT_ACQUIRED")
    d("mi_wells_per_km2", "FEATURE_PENDING_SOURCE", "Minor Irrigation Census groundwater wells / unit area, only "
      "census vintages published <= C(T); no source on disk; MISSING for every row", "wells/km2", "",
      "Minor Irrigation Census (not acquired)", "PENDING_SOURCE_NOT_ACQUIRED")
    d("state_categorical", "FEATURE", "state as a categorical input (ADR-0019 D2)", "category", "", "LGD",
      "OK_STATIC_ADMINISTRATIVE", True)
    d("status_assembly", "STATUS", s4.RETROSPECTIVE)
    return rows


# ------------------------------------------------------------------------------------------------ transitions
def transitions(labels: list[dict], registry: dict) -> tuple[list[dict], dict]:
    by = defaultdict(lambda: defaultdict(list))
    for r in labels:
        if r["lgd_identity"]:
            k, how = r["lgd_identity"], "LGD_IDENTITY_VERIFIED"
        else:
            k = f"NAME:{r['state']}|{r['district_lgd_code'] or s4.norm_name(r['district_as_published'])}|" \
                f"{s4.norm_name(r['unit_name'])}"
            how = "NAME_MATCH_UNVERIFIED"
        by[(k, how)][r["assessment_year"]].append(r)
    with open(PRIOR_ONLY, encoding="utf-8", newline="") as f:      # 2017 rows (MP/OD/RJ): availability UNKNOWN
        for r in csv.DictReader(f):
            if r["assessment_year"] == "2017" and r["unit_identity"]:
                by[(f"{r['unit_identity_system']}:{r['unit_identity']}", "LGD_IDENTITY_VERIFIED")][2017].append(
                    {"record_id": r["source_record_id"], "state": r["state"], "assessment_year": 2017,
                     "district_lgd_code": r["district_lgd_code"], "unit_name": r["unit_name"],
                     "category": r["official_category"], "soe": None, "availability": None})
    out, stat = [], Counter()
    for (k, how), years in sorted(by.items()):
        ok = []
        for y in sorted(years):
            if len(years[y]) > 1:
                stat[f"unit_year_ambiguous_{how}"] += 1
                continue
            ok.append(years[y][0])
        for a, b in zip(ok, ok[1:]):
            reg = registry.get(b["record_id"], {})
            dr = rules.direction(a["category"], b["category"])
            out.append({"unit_key": k, "link_method": how, "state": b["state"], "district_lgd_code": b["district_lgd_code"],
                        "unit_name": b["unit_name"], "prior_year": a["assessment_year"], "next_year": b["assessment_year"],
                        "years_between": b["assessment_year"] - a["assessment_year"],
                        "prior_category": a["category"], "next_category": b["category"],
                        "prior_soe_pct": _fmt(a["soe"], 2), "next_soe_pct": _fmt(b["soe"], 2),
                        "changed": "yes" if a["category"] != b["category"] else "no",
                        "direction": "" if a["category"] == b["category"] else dr,
                        "prior_publication_date": a["availability"] or "UNKNOWN",
                        "next_publication_date": b["availability"] or "UNKNOWN",
                        "tier_next": reg.get("tier", ""),
                        "next_holdout_status": rules.holdout_status(b["state"], b["assessment_year"])
                        if b["assessment_year"] in rules.TARGET_YEARS else "DEVELOPMENT",
                        "prior_record_id": a["record_id"], "next_record_id": b["record_id"]})
    return out, dict(stat)


# ------------------------------------------------------------------------------------------------ build
def build(log=print) -> dict:
    if OUT.exists():
        raise RuntimeError(f"{OUT} exists; a release is never overwritten")
    tmp = OUT.with_name(OUT.name + ".__building__")
    if tmp.exists():
        shutil.rmtree(tmp)
    fd = dictionary()
    probs = rules.dictionary_problems_v3(fd)
    if probs:
        raise RuntimeError("dictionary v3 check failed: " + "; ".join(probs))
    zm = json.loads(ZONAL_MANIFEST.read_text(encoding="utf-8-sig"))
    if sha256(ZONAL) != zm["outputs"][ZONAL.name]:
        raise RuntimeError("zonal features do not match their manifest")
    with open(ZONAL, encoding="utf-8", newline="") as f:
        zonal = {r["poly_key"]: r for r in csv.DictReader(f)}

    log(f"[{_now()}] labels")
    labels = load_labels()
    canon = {r["state_lgd"]: r["state"] for r in labels}
    # one unit = one polygon: a certified polygon used by two label rows of one state-year is not certified per unit
    share = Counter((r["state"], r["assessment_year"], r["poly_key"]) for r in labels if r["poly_key"])

    log(f"[{_now()}] layers")
    states, state_srcs = state_layer(canon)
    layers, layer_files = unit_layers(zonal)
    log(f"[{_now()}] GWL streams")
    gw, wris_hashes = stream_wris(log)
    gn, nwdp_stat, nwdp_files = stream_nwdp(canon, log)
    for k in ("meta", "sign", "win", "vals"):
        if set(gw[k]) & set(gn[k]):
            raise RuntimeError(f"WRIS and NWDP station keys overlap in {k}")
        gw[k].update(gn[k])
    elig = s4.gwl_window_eligibility(gw)
    log(f"[{_now()}] station QA ({len(gw['meta'])} stations)")
    assign, qa = match_stations(gw, states, layers)
    gw_by, trends = unit_gwl(gw, elig, assign)
    src_by_unit = defaultdict(set)
    for (st, ag, md, sc), got in assign.items():
        for pk in got.values():
            src_by_unit[pk].add(gw["meta"][(st, ag, md, sc)]["source"])
    del gn
    gw_states = {zonal[pk]["state"] for (pk, _t, _m) in gw_by}
    log(f"[{_now()}] IMD")
    imd, imd_hashes = imd_units(zonal)

    # registry
    registry = {}
    for r in labels:
        prob = "CERTIFIED_WITHOUT_VERIFIED_LGD_IDENTITY"             if r["geometry_status"] == "GEOMETRY_CERTIFIED" and not r["poly_key"] else ""
        if r["poly_key"]:
            if r["poly_key"] not in zonal:
                prob = "POLYGON_LOOKUP_FAILED"
            elif share[(r["state"], r["assessment_year"], r["poly_key"])] > 1:
                prob = f"POLYGON_SHARED_BY_{share[(r['state'], r['assessment_year'], r['poly_key'])]}_LABEL_ROWS"
        tier, why = rules.unit_tier(r["state"], r["geometry_status"], prob, r["state"] in gw_states)
        z = zonal.get(r["poly_key"], {})
        registry[r["record_id"]] = {
            "record_id": r["record_id"], "state": r["state"], "assessment_year": r["assessment_year"],
            "official_unit_type": r["official_unit_type"], "unit_name": r["unit_name"],
            "lgd_code": r["lgd_identity"].split(":", 1)[1] if r["lgd_identity"] else "",
            "lgd_code_type": r["lgd_identity"].split(":", 1)[0] if r["lgd_identity"] else "",
            "identity_status": r["identity_status"], "district_lgd_code": r["district_lgd_code"],
            "poly_key": r["poly_key"] if not prob else "", "polygon_source": z.get("geojson_source", ""),
            "polygon_vintage": r["geometry_vintage"], "polygon_status": r["geometry_status"],
            "polygon_problem": prob, "tier": tier, "downgrade_reason": why, "category": r["category"],
            "label_availability": r["availability"] or "UNKNOWN"}

    # priors: LGD identity history (crosswalk labels; 2017 has no date and cannot be a prior)
    hist = defaultdict(list)
    for r in labels:
        if r["lgd_identity"]:
            hist[r["lgd_identity"]].append((r["assessment_year"], r["category"], r["soe"], r["availability"]))

    log(f"[{_now()}] rows")
    v1 = [f"gwl_{m}_{c}" for m in MODES for c in DEPTH]
    preds = [x["column"] for x in fd if x["allowed_as_predictor"]]
    rows = []
    for r in labels:
        t = r["assessment_year"]
        if t not in rules.TARGET_YEARS:
            continue
        g = registry[r["record_id"]]
        pk = g["poly_key"]
        row = {"row_id": r["record_id"], "state": r["state"], "target_year": t, "unit_key": r["lgd_identity"],
               "poly_key": pk, "official_unit_type": r["official_unit_type"], "unit_name": r["unit_name"],
               "district_lgd_code": r["district_lgd_code"], "official_category": r["category"],
               "is_saline": r["is_saline"], "tier": g["tier"], "downgrade_reason": g["downgrade_reason"],
               "holdout_status": rules.holdout_status(r["state"], t), "prediction_cutoff": rules.cutoff(t).isoformat(),
               "label_availability": g["label_availability"],
               "gwl_source": "|".join(sorted(src_by_unit.get(pk, ()))) or "NONE",
               "aquifer_type": "", "mi_wells_per_km2": "", "state_categorical": r["state"],
               "status_assembly": s4.RETROSPECTIVE}
        dates = []
        for md in ("Manual", "Telemetric"):
            fs = gw_by.get((pk, t, md), []) if pk else []
            m = md.lower()
            row[f"gwl_{m}_n_stations"] = len(fs)
            for col, key in (("pre_monsoon_depth_m", "pre"), ("post_monsoon_depth_m", "post"), ("fluctuation_m", "fluct"),
                             ("window_median_depth_m", "window"), ("march_recession_depth_m", "march")):
                row[f"gwl_{m}_{col}"] = _fmt(s4._median([f[key] for f in fs if f[key] is not None]))
            dates += [f["dmin"] for f in fs] + [f["dmax"] for f in fs]
            tr = trends.get((pk, t, m)) if pk else None
            row[f"gwl_{m}_pre_monsoon_trend_m_per_yr"] = _fmt(statistics.median(tr["pre_monsoon"])) if tr and tr["pre_monsoon"] else ""
            row[f"gwl_{m}_post_monsoon_trend_m_per_yr"] = _fmt(statistics.median(tr["post_monsoon"])) if tr and tr["post_monsoon"] else ""
            row[f"gwl_{m}_trend_n_stations"] = len(tr["pre_monsoon"]) if tr else 0
            row[f"gwl_{m}_trend_max_years"] = max(tr["years"]) if tr and tr["years"] else 0
            dates += tr["dmax"] if tr else []
        p = rules.prior_features(hist.get(r["lgd_identity"], []), t) if r["lgd_identity"] else \
            rules.prior_features([], t)
        row.update({"prior_published_category": p["prior_published_category"],
                    "prior_published_soe_pct": _fmt(p["prior_published_soe_pct"], 2),
                    "prior_distance_to_boundary_pct": _fmt(p["prior_distance_to_boundary_pct"], 2),
                    "prior_soe_change_pct": _fmt(p["prior_soe_change_pct"], 2),
                    "prior_assessment_year": p["prior_assessment_year"] or "",
                    "prior_availability": p["prior_availability"] or ""})
        if p["prior_availability"]:
            dates.append(date.fromisoformat(p["prior_availability"]))
        im = imd.get((pk, t)) if pk else None
        row.update(im or {c: "" for c in ("imd_monsoon_jjas_total_mm", "imd_water_year_total_mm",
                                          "imd_water_year_anomaly_pct", "imd_monsoon_anomaly_pct",
                                          "imd_land_area_fraction")})
        if im and im["imd_water_year_total_mm"]:
            dates.append(rules.cutoff(t))                      # last daily value used: 31 March T-1
        row.update(static_row(zonal.get(pk) if pk else None, t))
        if row["worldcover_vintage"]:
            dates.append(date.fromisoformat(dict(WORLDCOVER)[row["worldcover_vintage"]]))
        if row["worldpop_density_per_km2"]:
            dates.append(date.fromisoformat(WORLDPOP_PUB))
        assert_no_leakage(preds, dates, rules.cutoff(t))
        rows.append(row)

    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[(r["tier"], r["state"], r["target_year"])].append(i)
    for col in v1:
        for idx in groups.values():
            for i, z in zip(idx, checks.zscores([_f(rows[i][col]) for i in idx])):
                rows[i][f"{col}_state_year_z"] = _fmt(z)

    trans, trans_stat = transitions(labels, registry)
    chk = run_checks(fd, rows, registry)

    log(f"[{_now()}] write")
    cols = [x["column"] for x in fd]
    tmp.mkdir(parents=True)
    s4._write_csv(tmp / "h12_feature_dictionary_v3.csv", fd)
    outs = {}
    for tr_ in rules.TIERS:
        n, h = s4._write_csv_gz(tmp / f"TIER_{tr_}.csv.gz", cols, (r for r in rows if r["tier"] == tr_))
        outs[f"TIER_{tr_}.csv.gz"] = {"rows": n, "sha256": h}
    tcols = list(trans[0])
    n, h = s4._write_csv_gz(tmp / "TRANSITIONS.csv.gz", tcols, trans)
    outs["TRANSITIONS.csv.gz"] = {"rows": n, "sha256": h}
    qcols = sorted({k for q in qa for k in q})
    n, h = s4._write_csv_gz(tmp / "station_qa.csv.gz", qcols, qa)
    outs["station_qa.csv.gz"] = {"rows": n, "sha256": h}
    outs["h12_feature_dictionary_v3.csv"] = {"rows": len(fd), "sha256": sha256(tmp / "h12_feature_dictionary_v3.csv")}

    reg_rows = sorted(registry.values(), key=lambda x: (x["state"], x["assessment_year"], x["record_id"]))
    reg_tmp = REGISTRY.with_name(REGISTRY.name + ".part")
    s4._write_csv(reg_tmp, reg_rows, list(reg_rows[0]))
    if REGISTRY.exists() and sha256(REGISTRY) != sha256(reg_tmp):
        reg_tmp.unlink()
        raise RuntimeError(f"{REGISTRY} exists with different content; never overwritten")
    os.replace(reg_tmp, REGISTRY)

    station_status = Counter((q["filed_state"], q["gwl_source"], q["station_status"]) for q in qa)
    man = {"schema": "aquaviz.allindia.level2_dataset", "release": RELEASE, "generated_utc": _now(),
           "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "adr": "ADR-0020", "no_model_trained": True,
           "pooling": "FORBIDDEN: TIER_A, TIER_B, TIER_C are separate datasets; TRANSITIONS is label history, never a "
                      "feature table",
           "outputs": outs, "unit_registry": {"path": _rel(REGISTRY), "rows": len(reg_rows), "sha256": sha256(REGISTRY)},
           "predictors": preds,
           "pending_source_columns": [x["column"] for x in fd if x["role"] == "FEATURE_PENDING_SOURCE"],
           "inputs_sha256": {**{_rel(p): sha256(p) for p in (CROSSWALK, LABELS, PRIOR_ONLY, APPROVED, ZONAL,
                                                               ZONAL_MANIFEST, M7_DISTS)},
                             **{s: sha256(ROOT / s) for s in state_srcs}, **layer_files, **wris_hashes,
                             **nwdp_files, **imd_hashes},
           "code_sha256": {_rel(Path(m.__file__)): sha256(Path(m.__file__)) for m in (rules, checks, v3, s4)} |
                          {_rel(Path(__file__)): sha256(Path(__file__)),
                           "offline_preparation/features/leakage.py": sha256(ROOT / "offline_preparation/features/leakage.py")},
           "nwdp_row_stats": nwdp_stat, "transition_stats": trans_stat,
           "station_status_by_state": {f"{a}|{b}|{c}": n for (a, b, c), n in sorted(station_status.items())},
           "checks": chk}
    (tmp / "manifest.json").write_text(json.dumps(man, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, OUT)
    log(f"[{_now()}] done: {OUT}")
    return man


def run_checks(fd: list[dict], rows: list[dict], registry: dict) -> dict:
    """Release checks; any failure raises. Returns the counts recorded in the manifest."""
    names = {x["column"] for x in fd}
    extra = sorted({k for r in rows for k in r} - names)
    if extra:
        raise RuntimeError(f"columns outside the v3 dictionary: {extra}")
    bad = [c for x in fd if x["allowed_as_predictor"] for c in rules.name_problems_v3(x["column"])]
    if bad:
        raise RuntimeError(f"forbidden predictor names: {bad}")
    seen_poly, seen_unit = Counter(), Counter()
    for r in rows:
        if r["tier"] in ("A", "B"):
            if not r["poly_key"]:
                raise RuntimeError(f"{r['row_id']}: tier {r['tier']} row without a certified polygon")
            seen_poly[(r["state"], r["target_year"], r["poly_key"])] += 1
            seen_unit[(r["target_year"], r["unit_key"])] += 1
        if r["target_year"] == 2025 and r["state"] not in rules.SEEN_ONCE_2025 and r["holdout_status"] != "SEALED":
            raise RuntimeError(f"{r['row_id']}: 2025 row not SEALED")
    dup = [k for k, n in list(seen_poly.items()) + list(seen_unit.items()) if n > 1]
    if dup:
        raise RuntimeError(f"one unit = one polygon violated: {dup[:5]}")
    four = [r for r in rows if not r["is_saline"]]
    return {"dictionary_problems": [], "leakage": "assert_no_leakage passed on every row",
            "one_unit_one_polygon": "passed (tiers A/B)", "sealed_2025": sum(r["holdout_status"] == "SEALED" for r in rows),
            "class_state_year_tier": dict(sorted(Counter(f"{r['official_category']}|{r['state']}|{r['target_year']}|"
                                                         f"{r['tier']}" for r in rows).items())),
            "rows_by_tier_year": dict(sorted(Counter(f"{r['tier']}|{r['target_year']}" for r in rows).items())),
            "prior_category_change_by_tier_year": dict(sorted(Counter(
                f"{r['tier']}|{r['target_year']}|{'changed' if r['official_category'] != r['prior_published_category'] else 'same'}"
                for r in four if r["prior_published_category"] not in ("MISSING", "Saline")).items())),
            "near_boundary_by_tier_year": dict(sorted(Counter(
                f"{r['tier']}|{r['target_year']}" for r in rows
                if rules.near_boundary(_f(r["prior_published_soe_pct"]))).items())),
            "registry_tiers": dict(sorted(Counter(f"{g['tier']}|{g['downgrade_reason'].split(':')[0]}"
                                                  for g in registry.values()).items()))}


if __name__ == "__main__":
    m = build()
    print(json.dumps({k: m[k] for k in ("outputs", "checks")}, indent=1, default=str)[:6000])
