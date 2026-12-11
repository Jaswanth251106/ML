"""Step 4 (ADR-0017 H12 pilot): geographic station QA, quality-gated eligibility, BLOCK-level candidate and
abstention accounting, and the approval-gated H12 feature table.

Conditions implemented (docs/milestone_reports/AQUAVIZ_STEP3_V3_INDEPENDENT_VERIFICATION.md section H):
  C1  GWL and rainfall stations are assigned to BLOCK polygons by validated coordinates only. (0,0), lat = lon,
      out-of-range, swapped, coordinate-inconsistent, out-of-filed-state and evidence-conflicting stations are never
      matched. The partition (API query) state is never used as location evidence.
  C2  Rows with quality_flags CONFLICT_FLAGGED (or any other non-empty flag) are excluded for every date, not only
      inside the current H12 windows.
  C3  The v3 GWL contract is enforced through step3_v3_corrections.check_feature_codes() (GGZ/HGZ only; MS4, MSL and
      unknown codes refused; a derived code never next to its parent). The legacy M8 registry is not used.
  C4  Rainfall: Manual Tier A daily totals only, primary_eligible True, never zero-filled. Tier B is reported
      separately and never enters a primary count.
  C5  Inputs are pinned and hash-verified before use (PINS below).
  C6  EMPIRICAL / PROVISIONAL status labels, polygon_vintage = 2017 and the retrospective-assembly flag are carried
      on every candidate and feature row.
  C7  BLOCK-level abstention is reported by state, target year, acquisition mode and class.

Approval gate: the environmental eligibility counts produced by `qa` use the RECOMMENDED (not approved) options of
V3-D1/D3/D4/D5/D6 and S4-D2/D3 and are labelled `scenario_*`; they are a feasibility dry run, not a dataset. The
feature table (`build`) is refused unless config/step4_h12_operator_decisions.json records every mandatory decision
as APPROVED with the implemented option, approver and timestamp.

Level 2: `build` writes up to three separate datasets, each in its own folder with its own manifest and an
observation-date sidecar: PRIMARY (always), GWL_ONLY (only if S4-D4 = AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY) and
MANUAL_GE2 (only if V3-D4 = GE4_PRIMARY_PLUS_SEPARATE_GE2_MANUAL_VARIANT). They share the gates and feature dictionary
v1 and must never be pooled. Every row passes check_predictor_columns and
offline_preparation.features.leakage.assert_no_leakage with cutoff C(T).

Read only: every input. No SQLite file is opened, no collector is started, no network is used.

Usage:
  python -B -m offline_followup.step4_h12_dataset qa      [--out DIR]   # station QA, manifests, dry-run reports
  python -B -m offline_followup.step4_h12_dataset build   [--out DIR]   # refused until approvals are recorded
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import sys
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np

from offline_followup import step3_v3_corrections as v3

RELEASE = "step4_h12_20261210"
AUDIT_DIR = f"data/audit/{RELEASE}"
DATASET_DIR = f"data/processed/h12/{RELEASE}"
DECISIONS_FILE = "config/step4_h12_operator_decisions.json"
PILOT_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan")
TARGET_YEARS = v3.TARGET_YEARS
FOUR_CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
COVERAGE_FRACTIONS = (0.80, 0.90, 0.95)
NEAR_BOUNDARY_KM = 2.0                 # diagnostic only: a point outside every polygon is never block-matched
COORD_SPREAD_TOL_KM = 0.5              # a station whose reported coordinates spread further is quarantined
INDIA_LAT, INDIA_LON = (6.0, 38.0), (68.0, 98.0)
WET_DAY_MM = 2.5                       # IMD rainy-day definition
RETROSPECTIVE = "RETROSPECTIVE_ASSEMBLY_DEC2026_NOT_OPERATIONAL"
STATUS_LABELS = {
    "gwl_sign_convention": "SIGN_CONVENTION_EMPIRICAL",
    "rf_daily_total_semantics": "TIER_A_24H_PROVISIONAL",
    "rf_completeness_threshold": "GE90_PROVISIONAL",
    "polygon_vintage": "2017",
    "boundary_limitation": "BM_BLOCK_2017_POLYGON_APPLIED_TO_TARGET_YEAR_UNVERIFIED",
    "assembly": RETROSPECTIVE,
}

# --------------------------------------------------------------------------------------------- pinned inputs (C5)
GWL_EXPORT = "data/processed/groundwater/reconciled_five_state_v1_20261209_v1"
GWL_V3 = "data/processed/groundwater/step3_gwl_eligibility_v3_20261210"
MPS_V3 = "data/processed/rainfall/step3_mps_daily_v3_20261210"
STEP2_V2 = "data/processed/groundwater_labels/step2_v2_20261210/step2_v2_label_candidates.csv"
STEP2_V2_SUMMARY = "data/audit/step2_v2_publication_20261210/step2_v2_summary.json"
BLOCKS = "data/processed/geography/block_boundaries/bm_block_2017_4326.geojson"
STATES = "data/processed/geography/state_boundaries/bm_state_current_4326.geojson"
RAW_RAINFALL = "data/raw/rainfall/collection"
PINS = {   # sha256 verified by the independent Step 2 v2 / Step 3 v3 verifications (2026-12-10)
    f"{GWL_V3}/gwl_station_window_eligibility_v3.csv.gz":
        "18666561d27de736fdd5cf0e065d88ab40abeb3581ae6d72cecdf56baedf2007",
    f"{MPS_V3}/manifest.json": "0026265edd2d4d28ea55082a337f6239ea26b5c35b9b130c2659fbf4d77fce83",
    STEP2_V2: "c22ece698b7017306d4e96f4c06b6ebf696bf1918759d38ed3f1a86ab5221ef9",
}


@dataclass
class Inputs:
    root: Path
    gwl_export: str = GWL_EXPORT
    gwl_v3: str = GWL_V3
    mps_v3: str = MPS_V3
    labels: str = STEP2_V2
    blocks: str = BLOCKS
    states: str = STATES
    raw_rainfall: str = RAW_RAINFALL
    pins: dict = field(default_factory=lambda: dict(PINS))
    pilot_states: tuple = PILOT_STATES

    def p(self, rel: str) -> Path:
        return self.root / rel


def sha256_file(p: Path) -> str:
    return v3.sha256_file(p)


def _rel(root: Path, p: Path) -> str:
    return str(p.relative_to(root)).replace("\\", "/")


def gwl_partition_files(inp: Inputs) -> list[Path]:
    man = json.loads(inp.p(f"{inp.gwl_export}/export_manifest.json").read_text(encoding="utf-8"))
    keep = {s.lower().replace(" ", "_") for s in inp.pilot_states}
    out = []
    for f in man["partition_files"]:
        p = inp.root / f["path"]
        if p.parent.name in keep:
            out.append((p, f["sha256"]))
    return out


def verify_inputs(inp: Inputs) -> dict:
    """Hash every input that is read; refuse to run on any mismatch with its pin or its own manifest."""
    got, bad = {}, []
    for rel, want in inp.pins.items():
        h = sha256_file(inp.p(rel)); got[rel] = h
        if h != want:
            bad.append(f"{rel}: {h} != pinned {want}")
    for p, want in gwl_partition_files(inp):
        h = sha256_file(p); got[_rel(inp.root, p)] = h
        if h != want:
            bad.append(f"{p}: {h} != export manifest {want}")
    rman = json.loads(inp.p(f"{inp.mps_v3}/manifest.json").read_text(encoding="utf-8"))
    for rel, meta in rman["files"].items():
        if rel.split("/")[0].split("=", 1)[1].replace("_", " ") not in inp.pilot_states:
            continue
        p = inp.p(f"{inp.mps_v3}/{rel}"); h = sha256_file(p); got[_rel(inp.root, p)] = h
        if h != meta["sha256"]:
            bad.append(f"{p}: {h} != v3 manifest {meta['sha256']}")
    for rel in (inp.blocks, inp.states, f"{inp.gwl_export}/export_manifest.json",
                f"{inp.mps_v3}/rainfall_station_window_missing_day_manifest.csv", f"{inp.gwl_v3}/manifest.json"):
        if inp.p(rel).exists():
            got[rel] = sha256_file(inp.p(rel))
    if bad:
        raise RuntimeError("pinned input mismatch; refusing to run:\n  " + "\n  ".join(bad))
    return got


# --------------------------------------------------------------------------------------------- geometry (numpy)
_DEC = json.JSONDecoder()


def iter_features(path: Path):
    """Stream a GeoJSON FeatureCollection written one feature per line (bounded memory)."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip().lstrip(",").strip()
            if not s.startswith("{") or re.match(r'\{\s*"type"\s*:\s*"Feature"\s*,', s) is None:
                continue
            obj = _DEC.raw_decode(s)[0]
            if obj.get("type") == "Feature":
                yield obj


def _ring(coords) -> tuple:
    a = np.asarray(coords, dtype=np.float64)[:, :2]
    xs, ys = a[:, 0].copy(), a[:, 1].copy()
    return xs, ys, np.roll(xs, 1), np.roll(ys, 1)


def _ring_contains(r, x: float, y: float) -> bool:
    xs, ys, xj, yj = r
    cond = (ys > y) != (yj > y)
    if not cond.any():
        return False
    xs_c, ys_c, xj_c, yj_c = xs[cond], ys[cond], xj[cond], yj[cond]
    xint = (xj_c - xs_c) * (y - ys_c) / (yj_c - ys_c) + xs_c
    return bool(np.count_nonzero(x < xint) % 2)


def _ring_distance_km(r, x: float, y: float) -> float:
    xs, ys, xj, yj = r
    kx, ky = 111.320 * math.cos(math.radians(y)), 110.574
    ax, ay, bx, by = (xj - x) * kx, (yj - y) * ky, (xs - x) * kx, (ys - y) * ky
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(L > 0, -(ax * dx + ay * dy) / L, 0.0)
    t = np.clip(t, 0.0, 1.0)
    px, py = ax + t * dx, ay + t * dy
    return float(np.sqrt(px * px + py * py).min())


class PolygonLayer:
    """Polygons with an (outer, holes...) even-odd test and a 0.5-degree grid index. Points exactly on an edge have
    an implementation-defined result; such points are reported through the near-boundary distance."""
    CELL = 0.5

    def __init__(self):
        self.items = []                    # (key, props, bbox, parts[list[list[ring]]])
        self.grid = defaultdict(list)
        self.index = {}

    def add(self, key, props, geometry) -> None:
        polys = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        parts = [[_ring(r) for r in poly] for poly in polys]
        xs = [float(r[0].min()) for p in parts for r in p[:1]] + [float(r[0].max()) for p in parts for r in p[:1]]
        ys = [float(r[1].min()) for p in parts for r in p[:1]] + [float(r[1].max()) for p in parts for r in p[:1]]
        bbox = (min(xs), min(ys), max(xs), max(ys))
        i = len(self.items)
        if key in self.index:
            raise ValueError(f"duplicate polygon key {key!r}")
        self.index[key] = i
        self.items.append((key, props, bbox, parts))
        for cx in range(math.floor(bbox[0] / self.CELL), math.floor(bbox[2] / self.CELL) + 1):
            for cy in range(math.floor(bbox[1] / self.CELL), math.floor(bbox[3] / self.CELL) + 1):
                self.grid[(cx, cy)].append(i)

    def containing(self, lon: float, lat: float) -> list:
        out = []
        for i in self.grid.get((math.floor(lon / self.CELL), math.floor(lat / self.CELL)), ()):
            key, props, (x0, y0, x1, y1), parts = self.items[i]
            if not (x0 <= lon <= x1 and y0 <= lat <= y1):
                continue
            for poly in parts:
                if _ring_contains(poly[0], lon, lat) and not any(_ring_contains(h, lon, lat) for h in poly[1:]):
                    out.append(key)
                    break
        return out

    def distance_km(self, key, lon: float, lat: float) -> float:
        i = self.index.get(key)
        if i is None:
            return math.inf
        return min(_ring_distance_km(r, lon, lat) for poly in self.items[i][3] for r in poly)

    def props(self, key):
        i = self.index.get(key)
        return None if i is None else self.items[i][1]


def load_state_layer(path: Path, states) -> PolygonLayer:
    lay = PolygonLayer()
    for f in iter_features(path):
        st = f["properties"]["aquaviz_state"]
        if st in states:
            lay.add(st, {"state": st}, f["geometry"])
    missing = set(states) - set(lay.index)
    if missing:
        raise RuntimeError(f"state polygons missing for {sorted(missing)} in {path}")
    return lay


def load_block_layer(path: Path, states) -> PolygonLayer:
    lay = PolygonLayer()
    for f in iter_features(path):
        p = f["properties"]
        if p["aquaviz_state"] in states:
            lay.add(str(p["block_lgd"]), {"state": p["aquaviz_state"], "district": p.get("district") or "",
                                          "block_name": p.get("block_name") or "", "block_lgd": str(p["block_lgd"]),
                                          "dist_lgd": str(p.get("Dist_LGD") or "")}, f["geometry"])
    per_state = Counter(p["state"] for _, p, _, _ in lay.items)
    if any(per_state.get(s, 0) == 0 for s in states):
        raise RuntimeError(f"no BLOCK polygons loaded for some pilot state: {dict(per_state)} from {path}")
    return lay


# --------------------------------------------------------------------------------------------- location evidence (C1)
def coordinate_class(lat_s, lon_s) -> tuple[str, float | None, float | None]:
    try:
        lat, lon = float(lat_s), float(lon_s)
    except (TypeError, ValueError):
        return "INVALID_MISSING_OR_NONNUMERIC", None, None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return "INVALID_MISSING_OR_NONNUMERIC", None, None
    if lat == 0.0 and lon == 0.0:
        return "INVALID_ZERO_ZERO", lat, lon
    if lat == lon:
        return "INVALID_LAT_EQUALS_LON", lat, lon
    lat_ok, lon_ok = INDIA_LAT[0] <= lat <= INDIA_LAT[1], INDIA_LON[0] <= lon <= INDIA_LON[1]
    if lat_ok and lon_ok:
        return "IN_RANGE", lat, lon
    if INDIA_LAT[0] <= lon <= INDIA_LAT[1] and INDIA_LON[0] <= lat <= INDIA_LON[1]:
        return "SWAP_CANDIDATE", lat, lon
    return "INVALID_OUT_OF_RANGE", lat, lon


_AGENCY_STATE = re.compile(r"^(?P<state>[A-Za-z &]+?) (SW|GW)$")


def agency_state(agency: str) -> str | None:
    """A state agency's name ('Rajasthan SW', 'Odisha GW') names the state that operates the station. Central
    agencies (CWC, CGWB) give no state."""
    m = _AGENCY_STATE.match(agency or "")
    return m.group("state").strip() if m else None


def cgwb_code_location(code: str) -> tuple[float, float] | None:
    """CGWB well codes of 15 digits encode the location as DDMMSS latitude + DDDMMSS longitude + 2-digit serial."""
    if not re.fullmatch(r"\d{15}", code or ""):
        return None
    la = (int(code[0:2]), int(code[2:4]), int(code[4:6]))
    lo = (int(code[6:9]), int(code[9:11]), int(code[11:13]))
    if la[1] >= 60 or la[2] >= 60 or lo[1] >= 60 or lo[2] >= 60:
        return None
    lat, lon = la[0] + la[1] / 60 + la[2] / 3600, lo[0] + lo[1] / 60 + lo[2] / 3600
    if not (INDIA_LAT[0] <= lat <= INDIA_LAT[1] and INDIA_LON[0] <= lon <= INDIA_LON[1]):
        return None
    return lat, lon


_CODE_NAMESPACES = ((re.compile(r"^RJ[A-Z_]"), "Rajasthan"), (re.compile(r"^\d{3}MP\d"), "Madhya Pradesh"),
                    (re.compile(r"^MPNHP"), "Madhya Pradesh"))


def code_namespace_state(code: str) -> str | None:
    """State implied by a state agency's station-code namespace (RJ..., nnnMPnn..., MPNHP...). The namespace is
    assigned by the operating agency, so it corroborates the agency, not the coordinates."""
    for rx, st in _CODE_NAMESPACES:
        if rx.match(code or ""):
            return st
    return None


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").casefold())


def decide_location(filed_state: str, coord_cls: str, coord_state: str | None, agency_st: str | None,
                    code_state: str | None, swapped_state: str | None, swapped_district_match: bool,
                    near_filed_km: float | None, spread_km: float, namespace_st: str | None = None) -> dict:
    """Pure decision on location evidence. Returns status, whether the station may be matched to a BLOCK in the
    primary design, and any PROPOSED correction (never applied in the primary design; operator decision S4-D1).
    The filed (API query) state is never location evidence: India-WRIS echoes the queried state and district."""
    out = {"location_status": None, "located_state": None, "usable_for_block_matching": False,
           "proposed_correction": "", "proposed_state": "", "correction_confidence": "", "evidence": []}
    ev = out["evidence"]
    if agency_st:
        ev.append(f"agency_state={agency_st}")
    if namespace_st:
        ev.append(f"code_namespace_state={namespace_st}")
    if code_state:
        ev.append(f"cgwb_code_location_state={code_state}")
    if spread_km > COORD_SPREAD_TOL_KM:
        out["location_status"] = "QUARANTINED_COORDINATE_INCONSISTENT"
        ev.append(f"coordinate_spread_km={spread_km:.3f}")
        return out
    if coord_cls == "SWAP_CANDIDATE":
        if swapped_state == filed_state and (swapped_district_match or agency_st == filed_state):
            out.update(location_status="QUARANTINED_SWAP_CORRECTION_PROPOSED", proposed_correction="SWAP_LAT_LON",
                       proposed_state=filed_state,
                       correction_confidence="HIGH" if swapped_district_match and agency_st == filed_state
                       else "MEDIUM")
            ev.append(f"swapped_point_state={swapped_state}; swapped_point_district_matches_source="
                      f"{swapped_district_match}")
        else:
            out["location_status"] = "QUARANTINED_SWAP_UNSUPPORTED"
            ev.append(f"swapped_point_state={swapped_state}")
        return out
    if coord_cls != "IN_RANGE":
        out["location_status"] = coord_cls
        return out
    others = (agency_st, namespace_st, code_state)
    if coord_state == filed_state:
        if any(x and x != filed_state for x in others):
            out["location_status"] = "QUARANTINED_EVIDENCE_CONFLICT"
            return out
        out.update(location_status="LOCATED_IN_FILED_STATE", located_state=filed_state, usable_for_block_matching=True)
        return out
    if coord_state:                                         # inside another pilot state's polygon
        ev.append(f"coordinates_in={coord_state}")
        corroboration = [x for x in others if x == coord_state]
        contra = [x for x in others if x and x != coord_state]
        if corroboration and not contra:
            out.update(location_status="QUARANTINED_CROSS_STATE_RELOCATION_PROPOSED", located_state=coord_state,
                       proposed_correction="ASSIGN_TO_LOCATED_STATE", proposed_state=coord_state,
                       correction_confidence="HIGH" if len(corroboration) >= 2 else "MEDIUM")
        else:
            out.update(location_status="QUARANTINED_EVIDENCE_CONFLICT", located_state=coord_state)
        return out
    if near_filed_km is not None and near_filed_km <= NEAR_BOUNDARY_KM:
        ev.append(f"distance_to_filed_state_polygon_km={near_filed_km:.2f}")
        out["location_status"] = "OUTSIDE_FILED_STATE_POLYGON_NEAR_BOUNDARY"
        return out
    if near_filed_km is not None:
        ev.append(f"distance_to_filed_state_polygon_km={near_filed_km:.2f}")
    out["location_status"] = "OUTSIDE_PILOT_STATE_POLYGONS"
    return out


def assign_block(blocks: PolygonLayer, located_state: str, lon: float, lat: float) -> tuple[str, str]:
    """Strict containment in the 2017 BLOCK polygons (recommended S4-D2). Returns (status, block_lgd)."""
    hits = blocks.containing(lon, lat)
    same = [k for k in hits if blocks.props(k)["state"] == located_state]
    if len(hits) > len(same):
        return "QUARANTINED_STATE_AND_BLOCK_LAYER_DISAGREE", ""
    if len(same) == 1:
        return "ASSIGNED", same[0]
    if not same:
        return "NO_BLOCK_POLYGON_CONTAINS_POINT", ""
    return "QUARANTINED_MULTIPLE_BLOCK_POLYGONS", ""


def spread_km(coords) -> float:
    pts = []
    for la, lo in coords:
        try:
            pts.append((float(la), float(lo)))
        except (TypeError, ValueError):
            return math.inf
    if len(pts) <= 1:
        return 0.0
    best = 0.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dy = (pts[i][0] - pts[j][0]) * 110.574
            dx = (pts[i][1] - pts[j][1]) * 111.320 * math.cos(math.radians(pts[i][0]))
            best = max(best, math.hypot(dx, dy))
    return best


def station_location_qa(kind: str, filed_state: str, agency: str, code: str, coords: Counter, source_district: str,
                        states: PolygonLayer, blocks: PolygonLayer, pilot_states) -> dict:
    (lat_s, lon_s), _ = coords.most_common(1)[0]
    cls, lat, lon = coordinate_class(lat_s, lon_s)
    coord_state = swapped_state = None
    swapped_district_match = False
    near = None
    if cls == "IN_RANGE":
        hits = states.containing(lon, lat)
        coord_state = hits[0] if len(hits) == 1 else None
        if coord_state is None and filed_state in pilot_states:
            near = states.distance_km(filed_state, lon, lat)
    elif cls == "SWAP_CANDIDATE":
        hits = states.containing(lat, lon)                 # (x=lat, y=lon): the swapped point
        swapped_state = hits[0] if len(hits) == 1 else None
        bh = blocks.containing(lat, lon)
        if len(bh) == 1:
            swapped_district_match = bool(source_district) and \
                norm_name(blocks.props(bh[0])["district"]) == norm_name(source_district)
    code_loc = cgwb_code_location(code) if agency == "CGWB" else None
    code_state = None
    code_offset = ""
    if code_loc:
        h = states.containing(code_loc[1], code_loc[0])
        code_state = h[0] if len(h) == 1 else "OUTSIDE_PILOT_STATES"
        if lat is not None and cls == "IN_RANGE":
            code_offset = f"{spread_km([(lat, lon), code_loc]):.2f}"
    # a CGWB code location outside every pilot polygon still contradicts a filed pilot state
    d = decide_location(filed_state, cls, coord_state, agency_state(agency), code_state,
                        swapped_state, swapped_district_match, near, spread_km(list(coords)),
                        namespace_st=code_namespace_state(code))
    block_status, block = "", ""
    if d["usable_for_block_matching"]:
        block_status, block = assign_block(blocks, d["located_state"], lon, lat)
        if block_status != "ASSIGNED":
            d["usable_for_block_matching"] = False
    proposed = ""
    if d["proposed_correction"] == "SWAP_LAT_LON":
        proposed = (lon, lat)
    elif d["proposed_correction"] == "ASSIGN_TO_LOCATED_STATE":
        proposed = (lat, lon)
    proposed_block = ""
    if proposed:
        st, pb = assign_block(blocks, d["proposed_state"], proposed[1], proposed[0])
        proposed_block = pb if st == "ASSIGNED" else st
    return {"kind": kind, "filed_state": filed_state, "agency": agency, "station_code": code,
            "source_district": source_district, "latitude_original": lat_s, "longitude_original": lon_s,
            "distinct_coordinate_pairs": len(coords), "coordinate_class": cls,
            "coordinate_state": coord_state or "", "agency_state": agency_state(agency) or "",
            "cgwb_code_location": f"{code_loc[0]:.5f},{code_loc[1]:.5f}" if code_loc else "",
            "cgwb_code_offset_km": code_offset,
            "code_namespace_state": code_namespace_state(code) or "",
            "location_status": d["location_status"], "located_state": d["located_state"] or "",
            "block_assignment_status": block_status, "block_lgd": block,
            "usable_for_block_matching": d["usable_for_block_matching"],
            "proposed_correction": d["proposed_correction"],
            "latitude_proposed": f"{proposed[0]}" if proposed else "",
            "longitude_proposed": f"{proposed[1]}" if proposed else "",
            "proposed_state": d["proposed_state"], "proposed_block": proposed_block,
            "correction_confidence": d["correction_confidence"],
            "correction_applied_in_primary": False,
            "evidence": "; ".join(d["evidence"])}


# --------------------------------------------------------------------------------------------- GWL stream (C2, C3)
GWL_EXCLUDE_FLAG = "CONFLICT_FLAGGED"


def gwl_row_admissible(quality_flags: str, datatype_code: str) -> str:
    """'OK' or the exclusion reason for one partition row (before the depth/sign test)."""
    if (quality_flags or "").strip():
        return "EXCLUDED_CONFLICT_FLAGGED" if GWL_EXCLUDE_FLAG in quality_flags else "EXCLUDED_OTHER_QUALITY_FLAG"
    if datatype_code not in v3.PRIMARY_GWL_ALLOWLIST:
        return f"EXCLUDED_CODE_{v3.classify_gwl_code(datatype_code)}"
    return "OK"


def season_of(target_year: int, d: date) -> str:
    iv = v3.season_intervals(target_year)
    for k in ("pre_monsoon_AM", "post_monsoon_OND", "late_window_march_recession"):
        s, e = iv[k]
        if s <= d <= e:
            return k
    return ""


def stream_gwl(inp: Inputs, collect_values: bool = False) -> dict:
    """One pass over the pinned pilot partitions. With collect_values the depth values of every station-window are
    kept per season (feature build only)."""
    meta = {}                                   # (state, agency, mode, station) -> dict
    sign = defaultdict(lambda: [0, 0])
    win = {}                                    # (state, T, mode, agency, station) -> [n, mask, codes]
    vals = {} if collect_values else None
    rowstat = Counter()
    flagged = []
    for p, _ in gwl_partition_files(inp):
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            h = next(r)
            ix = {k: h.index(k) for k in h}
            for row in r:
                st, ag, sc, md, dt = (row[ix[k]] for k in ("state", "agency", "station_code", "acquisition_mode",
                                                           "data_time"))
                dc, qf = row[ix["datatype_code"]], row[ix["quality_flags"]]
                key = (st, ag, md, sc)
                m = meta.get(key)
                if m is None:
                    m = meta[key] = {"coords": Counter(), "districts": Counter(), "rows": 0, "flagged": 0,
                                     "flagged_in_window": 0, "codes": Counter()}
                m["rows"] += 1
                if len(m["coords"]) < 20 or (row[ix["latitude"]], row[ix["longitude"]]) in m["coords"]:
                    m["coords"][(row[ix["latitude"]], row[ix["longitude"]])] += 1
                if len(m["districts"]) < 5:
                    m["districts"][row[ix["district_source"]]] += 1
                m["codes"][dc] += 1
                adm = gwl_row_admissible(qf, dc)
                try:
                    d = date.fromisoformat(dt[:10])
                except ValueError:
                    rowstat[(st, "EXCLUDED_UNPARSEABLE_DATE")] += 1
                    continue
                if adm != "OK":
                    rowstat[(st, adm)] += 1
                    if adm.startswith("EXCLUDED_CONFLICT") or adm == "EXCLUDED_OTHER_QUALITY_FLAG":
                        m["flagged"] += 1
                        tw = v3.target_years_for(d)
                        m["flagged_in_window"] += bool(tw)
                        flagged.append({"state": st, "agency": ag, "acquisition_mode": md, "station_code": sc,
                                        "data_time": dt, "datatype_code": dc, "data_value": row[ix["data_value"]],
                                        "quality_flags": qf, "reconciliation_status": row[ix["reconciliation_status"]],
                                        "inside_h12_window_target_years": ";".join(map(str, tw)),
                                        "decision": adm})
                    continue
                try:
                    v = float(row[ix["data_value"]])
                except ValueError:
                    v = None
                s, depth = v3.depth_reading(v, dc)
                rowstat[(st, f"{dc}:{s}")] += 1
                if s in ("SIGN_CONVENTION_EMPIRICAL", "SIGN_AMBIGUOUS"):
                    sign[key][0 if s == "SIGN_CONVENTION_EMPIRICAL" else 1] += 1
                if depth is None:
                    continue
                for t in v3.target_years_for(d):
                    k = (st, t, md, ag, sc)
                    bit = 1 << v3.day_index(t, d)
                    w = win.get(k)
                    if w is None:
                        win[k] = [1, bit, {dc}]
                    else:
                        w[0] += 1; w[1] |= bit; w[2].add(dc)
                    if collect_values:
                        sv = vals.setdefault(k, {"all": array("d"), "pre_monsoon_AM": array("d"),
                                                 "post_monsoon_OND": array("d"),
                                                 "late_window_march_recession": array("d"), "dmin": d, "dmax": d})
                        sv["all"].append(depth)
                        if d < sv["dmin"]:
                            sv["dmin"] = d
                        if d > sv["dmax"]:
                            sv["dmax"] = d
                        sea = season_of(t, d)
                        if sea:
                            sv[sea].append(depth)
    return {"meta": meta, "sign": dict(sign), "win": win, "vals": vals, "rowstat": rowstat, "flagged": flagged}


def sign_class(e: int, o: int) -> str:
    n = e + o
    if n == 0:
        return "ZERO_ONLY"
    if o == 0:
        return "ALL_EXPECTED"
    if e == 0:
        return "ALL_REVERSED"
    return "MIXED_GE90" if e / n >= 0.9 else "MIXED_UNSTABLE"


def gwl_window_eligibility(gs: dict) -> dict:
    """(state, T, mode, agency, station) -> eligibility dict (v3 gate re-evaluated on the filtered stream)."""
    out = {}
    for k, (n, mask, codes) in gs["win"].items():
        st, t, md, ag, sc = k
        v3.check_feature_codes(codes)                       # C3: raises on MS4/MSL/unknown or derived+parent
        e = v3.evaluate_station_window(t, n, mask, md)
        cls = sign_class(*gs["sign"].get((st, ag, md, sc), (0, 0)))
        out[k] = {"datatype_codes": "+".join(sorted(codes)), "n_readings": n, "n_days": e["n_days"],
                  "has_pre_AM": e["has_pre_AM"], "has_post_OND": e["has_post_OND"],
                  "primary_ge4_same_cycle": e["primary_eligible_ge4_same_cycle"],
                  "experimental_manual_ge2_same_cycle": bool(e["experimental_manual_ge2_same_cycle"]),
                  "station_sign_class": cls,
                  "sign_restricted": cls in ("ALL_EXPECTED", "MIXED_GE90")}
    return out


def compare_with_v3(inp: Inputs, elig: dict) -> dict:
    """Row-level comparison of the filtered re-evaluation with the pinned v3 station-window file (pilot states)."""
    diffs = Counter()
    seen = 0
    examples = []
    with gzip.open(inp.p(f"{inp.gwl_v3}/gwl_station_window_eligibility_v3.csv.gz"), "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["state"] not in inp.pilot_states:
                continue
            seen += 1
            k = (r["state"], int(r["target_year"]), r["acquisition_mode"], r["agency"], r["station_code"])
            e = elig.get(k)
            if e is None:
                diffs["window_missing_after_filter"] += 1
                continue
            for a, b in (("n_readings", "n_readings"), ("primary_ge4_same_cycle", "primary_eligible_ge4_same_cycle"),
                         ("station_sign_class", "station_sign_class"),
                         ("datatype_codes", "datatype_codes")):
                if str(e[a]) != r[b]:
                    diffs[a] += 1
                    if len(examples) < 20:
                        examples.append({"key": list(map(str, k)), "field": a, "step4": str(e[a]), "v3": r[b]})
            restricted = e["primary_ge4_same_cycle"] and e["sign_restricted"]
            if str(restricted) != r["sign_class_restricted_primary"]:
                diffs["sign_class_restricted_primary"] += 1
    extra = sum(1 for k in elig if k[0] in inp.pilot_states) - (seen - diffs["window_missing_after_filter"])
    return {"v3_pilot_windows": seen, "step4_pilot_windows": sum(1 for k in elig if k[0] in inp.pilot_states),
            "windows_only_in_step4": extra, "field_differences": dict(diffs), "examples": examples}


# --------------------------------------------------------------------------------------------- rainfall stream (C4)
class RainfallDuplicateConflict(ValueError):
    """The v3 daily partitions hold more than one row for a (state, agency, station, rain_day)."""


def stream_rain(inp: Inputs, collect_values: bool = False) -> dict:
    """Tier A / Tier B accepted days per station and H12 window from the hash-verified v3 daily partitions.

    Duplicate station rain-days (Level 1 defect 2): v3 publishes one row per station rain-day; every conflicting
    sub-daily or dual-report day is excluded upstream with all of its values in
    rainfall_daily_exclusion_manifest.csv.gz. A second row for the same station rain-day therefore means the input
    is not the verified v3 release. Neither value is chosen: both rows (value, tier, file) are recorded and the run
    stops with RainfallDuplicateConflict, whether the two values agree or conflict."""
    windows = {t: v3.h12_window(t) for t in TARGET_YEARS}
    st = {}
    seen_days = set()
    duplicate_keys = set()
    checks = Counter()
    vals = {} if collect_values else None
    root = inp.p(inp.mps_v3)
    files = [p for sdir in sorted(root.glob("state=*"))
             if sdir.name.split("=", 1)[1].replace("_", " ") in inp.pilot_states
             for p in sorted(sdir.rglob("mps_daily_*.csv.gz"))]
    for p in files:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                key = (r["state"], r["agency"], r["station_code"])
                dk = key + (r["rain_day"],)
                if dk in seen_days:
                    checks["DUPLICATE_STATION_RAIN_DAY"] += 1
                    duplicate_keys.add(dk)
                    continue
                seen_days.add(dk)
                tier = r["aggregation_tier"]
                checks[f"rows_tier_{tier}"] += 1
                if r["acquisition_mode"] != "Manual":
                    checks["NON_MANUAL_ROW"] += 1
                    continue
                if (tier == "A") != (r["primary_eligible"] == "True"):
                    checks["TIER_PRIMARY_FLAG_INCONSISTENT"] += 1
                    continue
                if r["period_end_inclusive"] != f"{r['rain_day']}T08:30:00":
                    checks["RAIN_DAY_PERIOD_INCONSISTENT"] += 1
                    continue
                try:
                    mm = float(r["daily_mm"])
                except ValueError:
                    checks["NONNUMERIC_DAILY_MM"] += 1
                    continue
                if mm < 0 or not math.isfinite(mm):
                    checks["NEGATIVE_OR_NONFINITE_MM"] += 1
                    continue
                if (r["verified_zero"] == "True") != (tier == "A" and mm == 0.0):
                    checks["VERIFIED_ZERO_INCONSISTENT"] += 1
                if tier == "A" and mm == 0.0:
                    checks["explicit_verified_zero_tier_A_days"] += 1
                s = st.get(key)
                if s is None:
                    s = st[key] = {"coords": Counter(), "A": Counter(), "AB": Counter(), "first_ref": "",
                                   "query_district": ""}
                s["coords"][(r["latitude"], r["longitude"])] += 1
                if not s["first_ref"]:
                    s["first_ref"] = r["source_refs"].split(";")[0]
                    parts = s["first_ref"].split("/")
                    s["query_district"] = parts[2] if len(parts) > 2 else ""
                d = date.fromisoformat(r["rain_day"])
                for t, (ws, we) in windows.items():
                    if ws <= d <= we:
                        s["AB"][t] += 1
                        if tier == "A":
                            s["A"][t] += 1
                            if collect_values:
                                vals.setdefault(key + (t,), []).append((d, mm))
    if duplicate_keys:
        raise RainfallDuplicateConflict(rain_duplicate_report(files, duplicate_keys))
    return {"stations": st, "checks": checks, "vals": vals}


def rain_duplicate_report(files: list[Path], duplicate_keys: set) -> str:
    """Second pass, only when duplicates exist: every row of each duplicated station rain-day, with its file."""
    rows: dict[tuple, list[tuple[str, str, str]]] = {}
    for p in files:
        with gzip.open(p, "rt", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                dk = (r["state"], r["agency"], r["station_code"], r["rain_day"])
                if dk in duplicate_keys:
                    rows.setdefault(dk, []).append((r["daily_mm"], r["aggregation_tier"], p.name))
    conflicts = {k: v for k, v in rows.items() if len({x[0] for x in v}) > 1}
    detail = [{"key": k, "rows": v, "value_conflict": k in conflicts} for k, v in sorted(rows.items())[:20]]
    return (f"{len(rows)} station rain-day(s) occur more than once in the v3 daily partitions "
            f"({len(conflicts)} with conflicting values). Every row is listed; none is chosen or used: {detail}")


def compare_rain_with_missing_day_manifest(inp: Inputs, rs: dict) -> dict:
    diffs, n = Counter(), 0
    p = inp.p(f"{inp.mps_v3}/rainfall_station_window_missing_day_manifest.csv")
    with open(p, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["state"] not in inp.pilot_states:
                continue
            n += 1
            s = rs["stations"].get((r["state"], r["agency"], r["station_code"]))
            t = int(r["target_year"])
            a = s["A"][t] if s else 0
            ab = s["AB"][t] if s else 0
            diffs["tier_A_days"] += a != int(r["accepted_tier_A_days"])
            diffs["tier_A_or_B_days"] += ab != int(r["accepted_tier_A_or_B_days"])
    return {"manifest_station_windows": n, "differences": dict(diffs)}


def raw_station_metadata(inp: Inputs, first_ref: str, code: str) -> dict:
    """Source-reported station metadata from the first raw page referenced (read only)."""
    path, _, _ = first_ref.partition("#")
    p = inp.p(inp.raw_rainfall) / path
    if not p.exists():
        return {"raw_metadata_status": "RAW_FILE_NOT_FOUND"}
    with gzip.open(p, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    for o in doc.get("data") or []:
        if o.get("stationCode") == code:
            return {"raw_metadata_status": "OK", "source_state_field": o.get("state") or "",
                    "source_district_field": o.get("district") or "", "source_tehsil_field": o.get("tehsil") or "",
                    "source_station_name": o.get("stationName") or "", "source_agency_field": o.get("agencyName") or "",
                    "source_basin": o.get("majorBasin") or "", "raw_page": path}
    return {"raw_metadata_status": "STATION_NOT_ON_PAGE"}


def coverage_days(expected_days: int, fraction: float) -> int:
    return v3.coverage_threshold_days(expected_days, fraction)


def window_days(t: int) -> int:
    s, e = v3.h12_window(t)
    return (e - s).days + 1


# --------------------------------------------------------------------------------------------- operator approvals
IMPLEMENTED_OPTIONS = {
    "V3-D1": "GGZ_NEGATIVE_AS_DEPTH_SIGN_CLASS_RESTRICTED",
    "V3-D3": "PRE_APR_MAY_T2_POST_OCT_DEC_T2_PRE_BEFORE_POST",
    "V3-D5": "TIER_A_GE90_PRIMARY_80_95_SENSITIVITY_NEVER_ZERO_FILL",
    "V3-D6": "TIER_A_PRIMARY_TIER_B_SENSITIVITY_ONLY",
    "V3-D7": "PIN_RECONCILED_FIVE_STATE_V1_20261209_V1_NO_RUN_477_RESUME",
    "S4-D2": "STRICT_POINT_IN_2017_BLOCK_POLYGON",
    "S4-D3": "PER_MODE_STATION_MEDIAN_FEATURES_V1",
}
MANDATORY_FOR_BUILD = tuple(IMPLEMENTED_OPTIONS)
# Optional sensitivity datasets (Level 2). Each is built only when its decision is APPROVED with exactly this option;
# otherwise it is recorded as NOT_AUTHORIZED in the build manifest and no file is written. Never pooled with PRIMARY.
VARIANT_OPTIONS = {
    "MANUAL_GE2": ("V3-D4", "GE4_PRIMARY_PLUS_SEPARATE_GE2_MANUAL_VARIANT"),
    "GWL_ONLY": ("S4-D4", "AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY"),
}


class ApprovalMissing(RuntimeError):
    pass


def _record_problems(k: str, rec: dict | None, option: str) -> list[str]:
    if not rec:
        return [f"{k}: no decision record"]
    if rec.get("status") != "APPROVED":
        return [f"{k}: status {rec.get('status')!r}, not APPROVED"]
    problems = []
    if rec.get("approved_option") != option:
        problems.append(f"{k}: approved option {rec.get('approved_option')!r} is not the implemented option "
                        f"{option!r}")
    if not (rec.get("approved_by") or "").strip():
        problems.append(f"{k}: approved_by missing")
    try:
        datetime.fromisoformat(str(rec.get("approved_on")))
    except ValueError:
        problems.append(f"{k}: approved_on is not an ISO-8601 timestamp")
    return problems


def check_approvals(decisions: dict) -> list[str]:
    """Problems that block the feature build; empty when every mandatory decision is approved as implemented."""
    d = (decisions or {}).get("decisions") or {}
    return [p for k in MANDATORY_FOR_BUILD for p in _record_problems(k, d.get(k), IMPLEMENTED_OPTIONS[k])]


def authorized_variants(decisions: dict) -> dict[str, list[str]]:
    """variant name -> problems (empty list = authorized)."""
    d = (decisions or {}).get("decisions") or {}
    return {name: _record_problems(k, d.get(k), opt) for name, (k, opt) in VARIANT_OPTIONS.items()}


def require_approvals(path: Path) -> dict:
    if not path.exists():
        raise ApprovalMissing(f"decision file {path} not found; the feature build needs recorded approvals")
    dec = json.loads(path.read_text(encoding="utf-8"))
    problems = check_approvals(dec)
    if problems:
        raise ApprovalMissing("REFUSED: the H12 feature build needs operator approvals:\n  " + "\n  ".join(problems))
    return dec


# --------------------------------------------------------------------------------------------- labels and candidates
def load_label_candidates(inp: Inputs) -> list[dict]:
    with open(inp.p(inp.labels), encoding="utf-8", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["state"] in inp.pilot_states and r["unit_type"] == "BLOCK"
                and r["assessment_year"].isdigit() and int(r["assessment_year"]) in TARGET_YEARS]
    return rows


def cutoff(t: int) -> date:
    return v3.h12_window(t)[1]


def label_available_by(row: dict, when: date) -> bool:
    s = row.get("earliest_verified_availability") or ""
    try:
        return date.fromisoformat(s) <= when
    except ValueError:
        return False                                    # an unknown date is never treated as available


def persistence_prior(eligible_rows: list[dict], unit: str, t: int) -> tuple[str, str]:
    """Most recent earlier official category of the same unit whose availability is <= C(T) (BASELINE_ONLY)."""
    best = None
    for r in eligible_rows:
        if r["unit_identity"] != unit or int(r["assessment_year"]) >= t:
            continue
        if not label_available_by(r, cutoff(t)):
            continue
        if best is None or int(r["assessment_year"]) > int(best["assessment_year"]):
            best = r
    return (best["official_category"], best["assessment_year"]) if best else ("", "")


# --------------------------------------------------------------------------------------------- QA run
def _fresh_dir(d: Path) -> Path:
    if d.exists() and any(d.iterdir()):
        raise RuntimeError(f"{d} already exists; Step 4 never overwrites a published release")
    b = d.with_name(d.name + ".__building__")
    if b.exists():
        shutil.rmtree(b)
    b.mkdir(parents=True)
    return b


def _publish(b: Path, final: Path) -> None:
    if final.exists():
        final.rmdir()
    os.replace(b, final)


def _write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    v3._write_csv(path, rows, fields)


def _write_csv_gz(path: Path, fields: list[str], rows) -> tuple[int, str]:
    """Deterministic gzip CSV: header mtime 0 and no embedded file name, so equal content gives an equal SHA-256
    (gzip.open would stamp the current time). Written to .part, read back to the end, then renamed."""
    import io
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    n = 0
    with open(tmp, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            io.TextIOWrapper(gz, encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r); n += 1
    with gzip.open(tmp, "rb") as f:
        while f.read(1 << 20):
            pass
    os.replace(tmp, path)
    return n, sha256_file(path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run_station_qa(inp: Inputs, gs: dict, rs: dict, states: PolygonLayer, blocks: PolygonLayer):
    gw_qa = {}
    for (st, ag, md, sc), m in sorted(gs["meta"].items()):
        dist = m["districts"].most_common(1)[0][0] if m["districts"] else ""
        q = station_location_qa("GWL", st, ag, sc, m["coords"], dist, states, blocks, inp.pilot_states)
        q.update({"acquisition_mode": md, "rows_total": m["rows"], "rows_conflict_or_flagged": m["flagged"],
                  "datatype_rows": json.dumps(dict(m["codes"]), sort_keys=True)})
        gw_qa[(st, ag, md, sc)] = q
    rf_qa = {}
    for (st, ag, sc), s in sorted(rs["stations"].items()):
        q = station_location_qa("RAINFALL", st, ag, sc, s["coords"], "", states, blocks, inp.pilot_states)
        q.update({"acquisition_mode": "Manual", "query_district": s["query_district"]})
        if q["location_status"] != "LOCATED_IN_FILED_STATE" or q["block_assignment_status"] != "ASSIGNED":
            q.update(raw_station_metadata(inp, s["first_ref"], sc))
        rf_qa[(st, ag, sc)] = q
    return gw_qa, rf_qa


def block_index(gw_qa: dict, gw_elig: dict, rf_qa: dict, rs: dict):
    """block_lgd -> {T -> GWL windows by mode, rainfall station-window coverage}."""
    gwb = defaultdict(lambda: defaultdict(list))         # block -> T -> [(mode, elig)]
    for (st, t, md, ag, sc), e in gw_elig.items():
        q = gw_qa.get((st, ag, md, sc))
        if q and q["usable_for_block_matching"]:
            gwb[q["block_lgd"]][t].append((md, e))
    rfb = defaultdict(lambda: defaultdict(list))         # block -> T -> [(tierA_days, tierAB_days)]
    for key, s in rs["stations"].items():
        q = rf_qa.get(key)
        if q and q["usable_for_block_matching"]:
            for t in TARGET_YEARS:
                if s["AB"][t] or s["A"][t]:
                    rfb[q["block_lgd"]][t].append((s["A"][t], s["AB"][t], key))
    return gwb, rfb


def scenario_gwl(windows: list) -> dict:
    out = {}
    for md in ("Manual", "Telemetric"):
        w = [e for m, e in windows if m == md]
        out[f"gwl_{md.lower()}_stations_located"] = len(w)
        out[f"gwl_{md.lower()}_stations_primary_gate"] = sum(e["primary_ge4_same_cycle"] for e in w)
        out[f"gwl_{md.lower()}_stations_primary_gate_sign_restricted"] = sum(
            e["primary_ge4_same_cycle"] and e["sign_restricted"] for e in w)
        out[f"gwl_{md.lower()}_stations_ge2_variant_sign_restricted"] = sum(
            e["experimental_manual_ge2_same_cycle"] and e["sign_restricted"] for e in w) if md == "Manual" else 0
    return out


def scenario_rain(stations: list, t: int) -> dict:
    n = window_days(t)
    out = {"rf_stations_located_with_any_accepted_day": len(stations),
           "rf_stations_with_tier_A_day": sum(1 for a, ab, _ in stations if a)}
    for fr in COVERAGE_FRACTIONS:
        need = coverage_days(n, fr)
        out[f"rf_tier_A_ge{int(fr * 100)}"] = sum(1 for a, ab, _ in stations if a >= need)
        out[f"rf_tier_AB_ge{int(fr * 100)}_SENSITIVITY_ONLY"] = sum(1 for a, ab, _ in stations if ab >= need)
    return out


LABEL_REASON_TOKENS = ("LABEL_NOT_VERIFIED_FOUR_CLASS", "CONFLICT_OR_BLOCKED", "URBAN_UNIT_EXCLUDED_FROM_BLOCK_PILOT")
GEOGRAPHY_REASON_TOKENS = ("BOUNDARY_NOT_VINTAGE_VERIFIED",)


def split_step2_reasons(exclusion_reason: str) -> tuple[list[str], list[str], list[str]]:
    """Step 2 v2 combines label and geography reasons in one field; Step 4 reports them as separate stages.
    Unknown tokens are returned separately and make the row ineligible."""
    lab, geo, unk = [], [], []
    for tok in filter(None, (exclusion_reason or "").split(";")):
        head = tok.split("(", 1)[0]
        (lab if head in LABEL_REASON_TOKENS else geo if head in GEOGRAPHY_REASON_TOKENS else unk).append(tok)
    return lab, geo, unk


CANDIDATE_FIELDS = [
    "candidate_id", "state", "target_year", "district", "district_lgd_code", "unit_name", "block_lgd",
    "unit_identity_system", "polygon_block_name", "polygon_district", "source_record_id", "official_report",
    "source_page", "source_document_sha256", "official_category", "label_publication_date",
    "earliest_verified_availability", "accepted_witness_record_ids", "prediction_cutoff",
    "feature_window", "step2_training_eligibility", "label_eligible", "label_exclusion_reason", "geography_eligible",
    "geography_reason", "label_polygon_vintage",
    "label_available_at_cutoff_of_own_year", "fit_eligible_when_heldout_2023", "fit_eligible_when_heldout_2024",
    "fit_eligible_when_heldout_2025",
    "baseline_persistence_prior_category", "baseline_persistence_prior_year",
    "gwl_manual_stations_located", "gwl_manual_stations_primary_gate",
    "gwl_manual_stations_primary_gate_sign_restricted", "gwl_manual_stations_ge2_variant_sign_restricted",
    "gwl_telemetric_stations_located", "gwl_telemetric_stations_primary_gate",
    "gwl_telemetric_stations_primary_gate_sign_restricted", "gwl_telemetric_stations_ge2_variant_sign_restricted",
    "rf_stations_located_with_any_accepted_day", "rf_stations_with_tier_A_day",
    "rf_tier_A_ge80", "rf_tier_A_ge90", "rf_tier_A_ge95",
    "rf_tier_AB_ge80_SENSITIVITY_ONLY", "rf_tier_AB_ge90_SENSITIVITY_ONLY", "rf_tier_AB_ge95_SENSITIVITY_ONLY",
    "district_gwl_stations_coordinate_invalid_or_quarantined",
    "scenario_gwl_eligible", "scenario_gwl_modes", "scenario_rf_eligible", "scenario_joint_gwl_rf_eligible",
    "scenario_primary_abstention_reason", "scenario_all_abstention_reasons",
    "sensitivity_joint_rf80", "sensitivity_joint_rf95", "sensitivity_joint_tierAB90",
    "sensitivity_joint_manual_ge2_variant", "sensitivity_gwl_only_eligible_NOT_AUTHORIZED",
    "scenario_status", *STATUS_LABELS.keys(),
]


def build_candidates(inp: Inputs, labels: list[dict], blocks: PolygonLayer, gwb, rfb, gw_qa) -> list[dict]:
    eligible = [r for r in labels if r["training_eligibility"] == "YES"]
    bad_by_district = Counter()
    for q in gw_qa.values():
        if not q["usable_for_block_matching"]:
            bad_by_district[(q["filed_state"], norm_name(q["source_district"]))] += 1
    out = []
    for r in sorted(labels, key=lambda x: (x["state"], int(x["assessment_year"]), x["district"], x["unit_name"],
                                           x["source_record_id"])):
        t = int(r["assessment_year"])
        unit = r["unit_identity"] or ""
        lab_r, geo_r, unk_r = split_step2_reasons(r["exclusion_reason"])
        label_ok = r["official_category"] in FOUR_CLASSES and not lab_r and not unk_r
        has_poly = bool(unit) and blocks.props(unit) is not None
        geo_ok = (label_ok and not geo_r and r["unit_identity_system"] == "LGD_BLOCK" and has_poly
                  and r["polygon_vintage"] == "2017")
        geo_reason = "" if geo_ok else ("NOT_EVALUATED_LABEL_INELIGIBLE" if not label_ok else
                                        ";".join(geo_r) if geo_r else
                                        "NO_LGD_BLOCK_IDENTITY" if r["unit_identity_system"] != "LGD_BLOCK" else
                                        "NO_2017_BLOCK_POLYGON" if not has_poly else "POLYGON_VINTAGE_NOT_2017")
        if geo_ok != (r["training_eligibility"] == "YES"):
            raise RuntimeError(f"Step 4 label+geography split disagrees with Step 2 v2 training_eligibility for "
                               f"{r['source_record_id']}")
        props = blocks.props(unit) if has_poly else {}
        ws, we = v3.h12_window(t)
        row = {**STATUS_LABELS,
               "candidate_id": f"{unit or 'NO_UNIT_IDENTITY'}|{t}|{r['source_record_id']}", "state": r["state"],
               "target_year": t,
               "district": r["district"], "district_lgd_code": r["district_lgd_code"], "unit_name": r["unit_name"],
               "block_lgd": unit, "unit_identity_system": r["unit_identity_system"],
               "polygon_block_name": props.get("block_name", ""), "polygon_district": props.get("district", ""),
               "source_record_id": r["source_record_id"], "official_report": r["official_report"],
               "source_page": r["source_page"], "source_document_sha256": r["source_document_sha256"],
               "official_category": r["official_category"], "label_publication_date": r["label_publication_date"],
               "earliest_verified_availability": r["earliest_verified_availability"],
               "accepted_witness_record_ids": r["accepted_witness_record_ids"], "prediction_cutoff": we.isoformat(),
               "feature_window": f"{ws}..{we}", "step2_training_eligibility": r["training_eligibility"],
               "label_eligible": label_ok, "label_exclusion_reason": ";".join(lab_r + unk_r) or (
                   "" if r["official_category"] in FOUR_CLASSES else f"NOT_FOUR_CLASS({r['official_category']})"),
               "geography_eligible": geo_ok, "geography_reason": geo_reason,
               "label_polygon_vintage": r["polygon_vintage"],
               "label_available_at_cutoff_of_own_year": label_available_by(r, cutoff(t)),
               **{f"fit_eligible_when_heldout_{h}": (geo_ok and t < h and label_available_by(r, cutoff(h)))
                  for h in (2023, 2024, 2025)},
               "scenario_status": "DRY_RUN_RECOMMENDED_POLICY_NOT_APPROVED"}
        row["polygon_vintage"] = "2017" if has_poly and r["polygon_vintage"] == "2017" else "NO_CERTIFIED_POLYGON"
        row["baseline_persistence_prior_category"], row["baseline_persistence_prior_year"] = \
            persistence_prior(eligible, unit, t) if unit else ("", "")
        g = scenario_gwl(gwb.get(unit, {}).get(t, []) if geo_ok else [])
        rf = scenario_rain(rfb.get(unit, {}).get(t, []) if geo_ok else [], t)
        row.update(g); row.update(rf)
        row["district_gwl_stations_coordinate_invalid_or_quarantined"] = bad_by_district.get(
            (r["state"], norm_name(r["district"])), 0)
        gwl_modes = [m for m in ("manual", "telemetric") if g[f"gwl_{m}_stations_primary_gate_sign_restricted"] > 0]
        gwl_ok = bool(gwl_modes)
        rf_ok = rf["rf_tier_A_ge90"] > 0
        reasons = []
        if not label_ok:
            reasons.append("LABEL_NOT_ELIGIBLE")
        elif not geo_ok:
            reasons.append("GEOGRAPHY_NOT_ELIGIBLE:" + geo_reason)
        else:
            if g["gwl_manual_stations_located"] + g["gwl_telemetric_stations_located"] == 0:
                reasons.append("GWL_NO_VALID_STATION_IN_BLOCK_WINDOW")
            elif g["gwl_manual_stations_primary_gate"] + g["gwl_telemetric_stations_primary_gate"] == 0:
                reasons.append("GWL_STATIONS_FAIL_FOUR_READING_SEASONAL_GATE")
            elif not gwl_ok:
                reasons.append("GWL_STATIONS_FAIL_SIGN_RESTRICTION")
            if rf["rf_stations_located_with_any_accepted_day"] == 0:
                reasons.append("RF_NO_VALID_MANUAL_STATION_IN_BLOCK_WINDOW")
            elif rf["rf_stations_with_tier_A_day"] == 0:
                reasons.append("RF_NO_TIER_A_DAYS_TIER_B_ONLY")
            elif not rf_ok:
                reasons.append("RF_TIER_A_COVERAGE_BELOW_90")
        row.update({"scenario_gwl_eligible": gwl_ok and geo_ok, "scenario_gwl_modes": "+".join(gwl_modes),
                    "scenario_rf_eligible": rf_ok and geo_ok,
                    "scenario_joint_gwl_rf_eligible": gwl_ok and rf_ok and geo_ok,
                    "scenario_primary_abstention_reason": reasons[0] if reasons else "",
                    "scenario_all_abstention_reasons": ";".join(reasons)})
        man_ge2 = g["gwl_manual_stations_ge2_variant_sign_restricted"] > 0
        row.update({"sensitivity_joint_rf80": geo_ok and gwl_ok and rf["rf_tier_A_ge80"] > 0,
                    "sensitivity_joint_rf95": geo_ok and gwl_ok and rf["rf_tier_A_ge95"] > 0,
                    "sensitivity_joint_tierAB90": geo_ok and gwl_ok and
                    rf["rf_tier_AB_ge90_SENSITIVITY_ONLY"] > 0,
                    "sensitivity_joint_manual_ge2_variant": geo_ok and (gwl_ok or man_ge2) and rf_ok,
                    "sensitivity_gwl_only_eligible_NOT_AUTHORIZED": geo_ok and gwl_ok})
        out.append(row)
    ids = Counter(r["candidate_id"] for r in out)
    if any(v > 1 for v in ids.values()):
        raise RuntimeError(f"duplicate candidate ids: {[k for k, v in ids.items() if v > 1][:5]}")
    eligible_unit_years = Counter((r["block_lgd"], r["target_year"]) for r in out if r["geography_eligible"])
    if any(v > 1 for v in eligible_unit_years.values()):
        raise RuntimeError("more than one eligible label for one (BLOCK, target year): "
                           f"{[k for k, v in eligible_unit_years.items() if v > 1][:5]}")
    return out


STAGES = (("original_block_candidates", lambda r: True),
          ("valid_label", lambda r: r["label_eligible"]),
          ("valid_geography", lambda r: r["geography_eligible"]),
          ("gwl_eligible", lambda r: r["scenario_gwl_eligible"]),
          ("rf_eligible", lambda r: r["scenario_rf_eligible"]),
          ("joint_gwl_rf_eligible", lambda r: r["scenario_joint_gwl_rf_eligible"]))


def class_support(cands: list[dict]) -> tuple[list[dict], list[dict], dict]:
    attr, cls_rows = [], []
    for st in PILOT_STATES:
        for t in TARGET_YEARS:
            rows = [r for r in cands if r["state"] == st and r["target_year"] == t]
            a = {"state": st, "target_year": t}
            for name, fn in STAGES:
                sel = [r for r in rows if fn(r)]
                a[name] = len(sel)
                a[f"{name}_distinct_blocks"] = len({r["block_lgd"] for r in sel if r["block_lgd"]})
                a[f"{name}_distinct_districts"] = len({r["district_lgd_code"] for r in sel if r["district_lgd_code"]})
            a["abstentions_after_geography"] = a["valid_geography"] - a["joint_gwl_rf_eligible"]
            a["gwl_eligible_manual_mode"] = sum(1 for r in rows if r["scenario_gwl_eligible"] and
                                                "manual" in r["scenario_gwl_modes"])
            a["gwl_eligible_telemetric_mode"] = sum(1 for r in rows if r["scenario_gwl_eligible"] and
                                                    "telemetric" in r["scenario_gwl_modes"])
            for k in ("sensitivity_joint_rf80", "sensitivity_joint_rf95", "sensitivity_joint_tierAB90",
                      "sensitivity_joint_manual_ge2_variant", "sensitivity_gwl_only_eligible_NOT_AUTHORIZED"):
                a[k] = sum(1 for r in rows if r[k])
            reasons = Counter(r["scenario_primary_abstention_reason"] for r in rows
                              if r["geography_eligible"] and not r["scenario_joint_gwl_rf_eligible"])
            a["abstention_reasons_after_geography"] = json.dumps(dict(sorted(reasons.items())))
            every = Counter(x for r in rows if r["geography_eligible"] and not r["scenario_joint_gwl_rf_eligible"]
                            for x in r["scenario_all_abstention_reasons"].split(";") if x)
            a["abstention_all_reasons_after_geography"] = json.dumps(dict(sorted(every.items())))
            a["label_reasons"] = json.dumps(dict(sorted(Counter(
                x.split("(", 1)[0] for r in rows if not r["label_eligible"]
                for x in (r["label_exclusion_reason"] or "UNSPECIFIED").split(";")).items())))
            a["geography_reasons"] = json.dumps(dict(sorted(Counter(
                r["geography_reason"].split("(", 1)[0] for r in rows
                if r["label_eligible"] and not r["geography_eligible"]).items())))
            attr.append(a)
            for stage in ("valid_geography", "gwl_eligible", "joint_gwl_rf_eligible"):
                fn = dict(STAGES)[stage]
                c = Counter(r["official_category"] for r in rows if fn(r))
                cls_rows.append({"state": st, "target_year": t, "stage": stage,
                                 **{k: c.get(k, 0) for k in FOUR_CLASSES}, "total": sum(c.values())})
            for modes in ("manual", "telemetric", "manual+telemetric"):
                c = Counter(r["official_category"] for r in rows
                            if r["scenario_joint_gwl_rf_eligible"] and r["scenario_gwl_modes"] == modes)
                cls_rows.append({"state": st, "target_year": t, "stage": f"joint_gwl_rf_eligible|gwl_modes={modes}",
                                 **{k: c.get(k, 0) for k in FOUR_CLASSES}, "total": sum(c.values())})
    # chronological H12 populations for held-out target year 2025 (and 2023/2024)
    chrono = {}
    for h in (2023, 2024, 2025):
        test = [r for r in cands if r["target_year"] == h and r["scenario_joint_gwl_rf_eligible"]]
        fit = [r for r in cands if r[f"fit_eligible_when_heldout_{h}"] and r["scenario_joint_gwl_rf_eligible"]]
        chrono[str(h)] = {
            "heldout_cutoff": cutoff(h).isoformat(),
            "test_rows": len(test), "test_classes": dict(Counter(r["official_category"] for r in test)),
            "test_by_state": dict(Counter(r["state"] for r in test)),
            "test_distinct_blocks": len({r["block_lgd"] for r in test}),
            "test_distinct_districts": len({r["district_lgd_code"] for r in test}),
            "fit_rows": len(fit), "fit_classes": dict(Counter(r["official_category"] for r in fit)),
            "fit_by_state_year": dict(Counter(f"{r['state']}|{r['target_year']}" for r in fit)),
            "fit_distinct_blocks": len({r["block_lgd"] for r in fit}),
            "fit_distinct_districts": len({r["district_lgd_code"] for r in fit}),
            "fit_rows_before_environmental_matching": sum(1 for r in cands if r[f"fit_eligible_when_heldout_{h}"]
                                                          and r["geography_eligible"]),
            "classes_with_fewer_than_10_fit_rows": [c for c in FOUR_CLASSES if
                                                    Counter(r["official_category"] for r in fit).get(c, 0) < 10],
            "classes_with_fewer_than_10_test_rows": [c for c in FOUR_CLASSES if
                                                     Counter(r["official_category"] for r in test).get(c, 0) < 10],
        }
    return attr, cls_rows, chrono


def rainfall_coverage_audit(rs: dict, rf_qa: dict) -> list[dict]:
    rows = []
    for st in PILOT_STATES:
        for t in TARGET_YEARS:
            n = window_days(t)
            base = {"state": st, "target_year": t, "window": "%s..%s" % v3.h12_window(t), "expected_days": n}
            for fr in COVERAGE_FRACTIONS:
                base[f"min_days_{int(fr * 100)}"] = coverage_days(n, fr)
            groups = {
                "filed_under_state_v3_basis": lambda k, q: k[0] == st,
                "located_in_state_by_coordinates": lambda k, q: q["location_status"] == "LOCATED_IN_FILED_STATE"
                and k[0] == st,
                "located_and_block_assigned_PRIMARY_BASIS": lambda k, q: q["usable_for_block_matching"] and k[0] == st,
                "with_proposed_relocations_SENSITIVITY_NOT_APPLIED": lambda k, q: (
                    (q["usable_for_block_matching"] and k[0] == st) or
                    (q["proposed_state"] == st and q["proposed_block"] and not q["proposed_block"].startswith(
                        ("NO_", "QUARANTINED")))),
            }
            for gname, fn in groups.items():
                r = dict(base, basis=gname)
                sel = [(k, s) for k, s in rs["stations"].items() if fn(k, rf_qa[k])]
                r["stations_any_accepted_day"] = sum(1 for k, s in sel if s["AB"][t])
                for fr in COVERAGE_FRACTIONS:
                    need = coverage_days(n, fr)
                    r[f"tier_A_ge{int(fr * 100)}"] = sum(1 for k, s in sel if s["A"][t] >= need)
                    r[f"tier_AB_ge{int(fr * 100)}_SENSITIVITY_ONLY"] = sum(1 for k, s in sel if s["AB"][t] >= need)
                rows.append(r)
    return rows


def run_qa(inp: Inputs, out_dir: Path, log=print) -> dict:
    t0 = datetime.now(timezone.utc)
    log(f"[{_now()}] verifying pinned inputs")
    hashes_before = verify_inputs(inp)
    build = _fresh_dir(out_dir)
    log(f"[{_now()}] loading polygons")
    states = load_state_layer(inp.p(inp.states), inp.pilot_states)
    blocks = load_block_layer(inp.p(inp.blocks), inp.pilot_states)
    log(f"[{_now()}] streaming GWL partitions (pilot states, all dates)")
    gs = stream_gwl(inp)
    gw_elig = gwl_window_eligibility(gs)
    v3cmp = compare_with_v3(inp, gw_elig)
    log(f"[{_now()}] streaming rainfall daily partitions")
    rs = stream_rain(inp)
    rcmp = compare_rain_with_missing_day_manifest(inp, rs)
    log(f"[{_now()}] station location QA")
    gw_qa, rf_qa = run_station_qa(inp, gs, rs, states, blocks)

    qa_fields = ["kind", "filed_state", "agency", "acquisition_mode", "station_code", "source_district",
                 "query_district", "latitude_original", "longitude_original", "distinct_coordinate_pairs",
                 "coordinate_class", "coordinate_state", "agency_state", "code_namespace_state", "cgwb_code_location",
                 "cgwb_code_offset_km",
                 "location_status", "located_state", "block_assignment_status", "block_lgd",
                 "usable_for_block_matching", "proposed_correction", "latitude_proposed", "longitude_proposed",
                 "proposed_state", "proposed_block", "correction_confidence", "correction_applied_in_primary",
                 "evidence", "rows_total", "rows_conflict_or_flagged", "datatype_rows", "raw_metadata_status",
                 "source_state_field", "source_district_field", "source_tehsil_field", "source_station_name",
                 "source_agency_field", "source_basin", "raw_page"]
    all_qa = list(gw_qa.values()) + list(rf_qa.values())
    _write_csv(build / "geographic_station_qa_manifest.csv", [{k: q.get(k, "") for k in qa_fields} for q in all_qa],
               qa_fields)
    excl = [q for q in all_qa if not q["usable_for_block_matching"]]
    _write_csv(build / "geographic_exclusion_manifest.csv", [{k: q.get(k, "") for k in qa_fields} for q in excl],
               qa_fields)
    xw = [q for q in all_qa if q["proposed_correction"] or q["location_status"].startswith("QUARANTINED")]
    _write_csv(build / "coordinate_correction_crosswalk_and_quarantine.csv",
               [{k: q.get(k, "") for k in qa_fields} for q in xw], qa_fields)
    _write_csv(build / "rainfall_state_assignment_corrections.csv",
               [{k: q.get(k, "") for k in qa_fields} for q in rf_qa.values()
                if q["location_status"] != "LOCATED_IN_FILED_STATE"], qa_fields)

    # GWL quality eligibility manifest (per pilot station-window, filtered stream)
    gfields = ["state", "target_year", "acquisition_mode", "agency", "station_code", "datatype_codes", "n_readings",
               "n_days", "has_pre_AM", "has_post_OND", "primary_ge4_same_cycle", "experimental_manual_ge2_same_cycle",
               "station_sign_class", "sign_restricted", "location_status", "block_assignment_status", "block_lgd",
               "usable_for_block_matching", "scenario_primary_window_eligible", "exclusion_reason"]
    grow = []
    for k, e in sorted(gw_elig.items()):
        st, t, md, ag, sc = k
        q = gw_qa[(st, ag, md, sc)]
        reason = ("" if (e["primary_ge4_same_cycle"] and e["sign_restricted"] and q["usable_for_block_matching"])
                  else "LOCATION:" + (q["location_status"] if q["location_status"] != "LOCATED_IN_FILED_STATE"
                                      else q["block_assignment_status"])
                  if not q["usable_for_block_matching"] else
                  "FOUR_READING_SEASONAL_GATE" if not e["primary_ge4_same_cycle"] else "SIGN_RESTRICTION")
        grow.append({"state": st, "target_year": t, "acquisition_mode": md, "agency": ag, "station_code": sc, **e,
                     "location_status": q["location_status"], "block_assignment_status": q["block_assignment_status"],
                     "block_lgd": q["block_lgd"], "usable_for_block_matching": q["usable_for_block_matching"],
                     "scenario_primary_window_eligible": not reason, "exclusion_reason": reason})
    _write_csv_gz(build / "gwl_quality_eligibility_manifest.csv.gz", gfields, grow)
    _write_csv(build / "gwl_conflict_flagged_exclusions.csv", gs["flagged"],
               ["state", "agency", "acquisition_mode", "station_code", "data_time", "datatype_code", "data_value",
                "quality_flags", "reconciliation_status", "inside_h12_window_target_years", "decision"])

    cov = rainfall_coverage_audit(rs, rf_qa)
    _write_csv(build / "rainfall_temporal_coverage_audit.csv", cov)

    labels = load_label_candidates(inp)
    gwb, rfb = block_index(gw_qa, gw_elig, rf_qa, rs)
    cands = build_candidates(inp, labels, blocks, gwb, rfb, gw_qa)
    _write_csv(build / "h12_candidate_abstention_manifest_DRY_RUN.csv", cands, CANDIDATE_FIELDS)
    attr, cls_rows, chrono = class_support(cands)
    _write_csv(build / "h12_block_attrition_by_state_year_DRY_RUN.csv", attr)
    _write_csv(build / "h12_class_distribution_by_state_year_DRY_RUN.csv", cls_rows)
    write_feature_dictionary(build)

    # summary
    gstat = Counter(q["location_status"] for q in gw_qa.values())
    rstat = Counter(q["location_status"] for q in rf_qa.values())
    gblock = Counter(q["block_assignment_status"] for q in gw_qa.values() if q["block_assignment_status"])
    rblock = Counter(q["block_assignment_status"] for q in rf_qa.values() if q["block_assignment_status"])
    pilot_gwl_windows = {k: e for k, e in gw_elig.items() if k[0] in inp.pilot_states}
    prim = Counter((k[0], k[1], k[2]) for k, e in pilot_gwl_windows.items()
                   if e["primary_ge4_same_cycle"] and e["sign_restricted"])
    prim_usable = Counter((k[0], k[1], k[2]) for k, e in pilot_gwl_windows.items()
                          if e["primary_ge4_same_cycle"] and e["sign_restricted"]
                          and gw_qa[(k[0], k[3], k[2], k[4])]["usable_for_block_matching"])
    zero = [q for q in gw_qa.values() if q["coordinate_class"] == "INVALID_ZERO_ZERO"]
    with_win = {(k[0], k[3], k[2], k[4]) for k in pilot_gwl_windows}
    zero_win = [k for k in pilot_gwl_windows if gw_qa[(k[0], k[3], k[2], k[4])]["coordinate_class"]
                == "INVALID_ZERO_ZERO"]
    lost = Counter(gw_qa[(k[0], k[3], k[2], k[4])]["location_status"] for k, e in pilot_gwl_windows.items()
                   if e["primary_ge4_same_cycle"] and e["sign_restricted"]
                   and not gw_qa[(k[0], k[3], k[2], k[4])]["usable_for_block_matching"])
    reconciliation = {
        "stations_with_any_h12_window": len(with_win),
        "location_status_of_stations_with_h12_windows": dict(Counter(gw_qa[k]["location_status"] for k in with_win)),
        "zero_zero_stations_with_h12_windows": sum(1 for k in with_win if gw_qa[k]["coordinate_class"]
                                                   == "INVALID_ZERO_ZERO"),
        "zero_zero_windows_by_mode": dict(Counter(k[2] for k in zero_win)),
        "zero_zero_rajasthan_manual_ge2_windows": sum(1 for k in zero_win if k[0] == "Rajasthan" and
                                                      pilot_gwl_windows[k]["experimental_manual_ge2_same_cycle"]),
        "swapped_stations_with_h12_windows": sum(1 for k in with_win if gw_qa[k]["coordinate_class"]
                                                 == "SWAP_CANDIDATE"),
        "primary_sign_restricted_windows_lost_to_location_qa": dict(lost),
        "primary_sign_restricted_windows_lost_total": sum(lost.values()),
    }
    summary = {
        "schema": "aquaviz.step4.h12_qa", "release": RELEASE, "generated_utc": _now(),
        "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION",
        "approval_state": "MANDATORY DECISIONS NOT APPROVED: environmental eligibility is a recommended-policy dry "
                          "run (scenario_*); no feature table was built",
        "inputs_sha256": hashes_before,
        "gwl_rows_by_state_and_status": {f"{a}|{b}": c for (a, b), c in sorted(gs["rowstat"].items())},
        "gwl_conflict_flagged_rows": len([x for x in gs["flagged"] if x["decision"] == "EXCLUDED_CONFLICT_FLAGGED"]),
        "gwl_conflict_flagged_rows_inside_2022_2025_windows": sum(
            1 for x in gs["flagged"] if x["inside_h12_window_target_years"]),
        "gwl_other_flag_rows": len([x for x in gs["flagged"] if x["decision"] == "EXCLUDED_OTHER_QUALITY_FLAG"]),
        "gwl_v3_comparison": v3cmp,
        "gwl_stations": len(gw_qa), "gwl_location_status": dict(gstat), "gwl_block_assignment": dict(gblock),
        "gwl_zero_zero_stations": len(zero),
        "gwl_zero_zero_by_state_agency_mode": {"|".join(k): v for k, v in sorted(Counter(
            (q["filed_state"], q["agency"], q["acquisition_mode"]) for q in zero).items())},
        "gwl_swap_candidates": sum(1 for q in gw_qa.values() if q["coordinate_class"] == "SWAP_CANDIDATE"),
        "gwl_reconciliation_with_v3_verification": reconciliation,
        "gwl_primary_sign_restricted_windows_by_state_year_mode": {"|".join(map(str, k)): v for k, v in
                                                                    sorted(prim.items())},
        "gwl_primary_sign_restricted_windows_usable_for_block_matching": {"|".join(map(str, k)): v for k, v in
                                                                          sorted(prim_usable.items())},
        "rain_checks": dict(rs["checks"]), "rain_vs_missing_day_manifest": rcmp,
        "rain_stations": len(rf_qa), "rain_location_status": dict(rstat), "rain_block_assignment": dict(rblock),
        "chronological_populations_DRY_RUN": chrono,
        "label_candidates": len(labels),
    }
    hashes_after = verify_inputs(inp)
    summary["inputs_unchanged"] = hashes_after == hashes_before
    (build / "step4_qa_summary.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    files = {p.name: {"sha256": sha256_file(p), "bytes": p.stat().st_size} for p in sorted(build.iterdir())}
    (build / "provenance_manifest.json").write_text(json.dumps(
        {"schema": "aquaviz.step4.provenance", "release": RELEASE, "generated_utc": _now(),
         "started_utc": t0.isoformat(timespec="seconds"), "code": "offline_followup/step4_h12_dataset.py",
         "code_sha256": sha256_file(Path(__file__)), "inputs_sha256": hashes_before,
         "inputs_unchanged": summary["inputs_unchanged"], "outputs": files,
         "never": ["open a SQLite checkpoint", "start a collector", "use the network", "write raw data",
                   "build feature values without recorded approvals"]}, indent=1), encoding="utf-8")
    if not summary["inputs_unchanged"]:
        raise RuntimeError("inputs changed during the run")
    _publish(build, out_dir)
    return summary


# --------------------------------------------------------------------------------------------- feature dictionary
FORBIDDEN_PREDICTOR_PATTERNS = ("official_", "stage", "extraction", "resource", "recharge", "category", "label",
                                "future_", "publication", "posted", "witness", "baseline_", "source_", "scenario_",
                                "sensitivity_", "fit_eligible", "abstention")


def feature_dictionary() -> list[dict]:
    rows = [
        ("candidate_id", "ID", "block_lgd|target_year", "", "", ""),
        ("state", "ID", "Step 2 v2 label row state", "", "", ""),
        ("target_year", "ID", "official assessment year T (target date 31 March T)", "", "", ""),
        ("block_lgd", "ID", "LGD block code (Step 2 v2 unit_identity, LGD_BLOCK)", "", "", ""),
        ("district_lgd_code", "GROUP", "LGD district code: grouping key for district-held-out evaluation", "", "",
         ""),
        ("official_category", "TARGET", "four-class GEC category of the cited official document", "", "", ""),
        ("label_publication_date", "AUDIT_ONLY", "posting date of the cited document (Step 2 v2)", "", "", ""),
        ("earliest_verified_availability", "AUDIT_ONLY", "earliest verified posting incl. accepted witnesses; used "
         "only for chronological fit eligibility", "", "", ""),
        ("prediction_cutoff", "AUDIT_ONLY", "C(T) = 31 March T-1", "", "", ""),
        ("polygon_vintage", "STATUS", "2017 (BM_BLOCK_2017) for every row", "", "", ""),
        ("baseline_persistence_prior_category", "BASELINE_ONLY", "latest earlier official category of the same "
         "unit with availability <= C(T); never a predictor of the environmental model", "", "", ""),
    ]
    for md in ("manual", "telemetric"):
        src = f"GWL {md.title()} GGZ/HGZ strict depth (m below ground), sign-restricted stations, primary gate"
        rows += [
            (f"gwl_{md}_n_stations", "FEATURE", f"{src}: stations inside the BLOCK polygon passing the gate", "count",
             "1 Apr T-2 .. 31 Mar T-1", "V3-D1,V3-D3,S4-D2,S4-D3"),
            (f"gwl_{md}_pre_monsoon_depth_m", "FEATURE", f"{src}: median over stations of the station median depth "
             "in 1 Apr-31 May T-2", "m", "1 Apr-31 May T-2", "V3-D1,V3-D3,S4-D3"),
            (f"gwl_{md}_post_monsoon_depth_m", "FEATURE", f"{src}: median over stations of the station median depth "
             "in 1 Oct-31 Dec T-2", "m", "1 Oct-31 Dec T-2", "V3-D1,V3-D3,S4-D3"),
            (f"gwl_{md}_fluctuation_m", "FEATURE", f"{src}: median over stations of (pre median - post median); "
             "positive = shallower after the monsoon", "m", "T-2 cycle", "V3-D1,V3-D3,S4-D3"),
            (f"gwl_{md}_window_median_depth_m", "FEATURE", f"{src}: median over stations of the station median "
             "depth over the whole window", "m", "1 Apr T-2 .. 31 Mar T-1", "V3-D1,S4-D3"),
            (f"gwl_{md}_march_recession_depth_m", "FEATURE", f"{src}: median over stations with a March T-1 reading "
             "of their March median (late-window recession; never a pre-monsoon value); missing if none", "m",
             "1-31 Mar T-1", "V3-D3,S4-D3"),
        ]
    rf = "Manual Tier A daily totals (24 h ending 08:30 IST, PROVISIONAL), stations inside the BLOCK polygon with " \
         ">= 90% accepted days; missing days never zero"
    rows += [
        ("rf_n_stations", "FEATURE", f"{rf}: count", "count", "1 Apr T-2 .. 31 Mar T-1", "V3-D5,V3-D6,S4-D2"),
        ("rf_mean_daily_mm", "FEATURE", f"{rf}: mean over stations of (sum mm / accepted days)", "mm/day",
         "1 Apr T-2 .. 31 Mar T-1", "V3-D5,V3-D6,S4-D3"),
        ("rf_monsoon_jjas_mean_daily_mm", "FEATURE", f"{rf}: mean over stations whose Jun-Sep T-2 accepted days "
         "also reach 90% of that season, of (season sum / season accepted days); missing if none", "mm/day",
         "1 Jun-30 Sep T-2", "V3-D5,V3-D6,S4-D3"),
        ("rf_wet_day_fraction", "FEATURE", f"{rf}: mean over stations of (days >= 2.5 mm / accepted days)",
         "fraction", "1 Apr T-2 .. 31 Mar T-1", "V3-D5,V3-D6,S4-D3"),
        ("rf_min_station_completeness", "AUDIT_ONLY", f"{rf}: lowest station completeness", "fraction", "", ""),
    ]
    for k, v in STATUS_LABELS.items():
        rows.append((k, "STATUS", v, "", "", ""))
    return [{"column": c, "role": r, "definition": d, "unit": u, "time_span": w, "approval_dependency": a,
             "allowed_as_predictor": r == "FEATURE"} for c, r, d, u, w, a in rows]


def check_predictor_columns(cols, dictionary=None) -> None:
    """Refuse any predictor that is not a dictionary FEATURE or that matches an ADR-0017 forbidden pattern."""
    roles = {r["column"]: r["role"] for r in (dictionary or feature_dictionary())}
    bad = []
    for c in cols:
        lc = c.lower()
        if any(lc.startswith(p) or p in lc for p in FORBIDDEN_PREDICTOR_PATTERNS):
            bad.append(f"{c}: forbidden name pattern")
        elif roles.get(c) != "FEATURE":
            bad.append(f"{c}: role {roles.get(c)!r} is not FEATURE")
        elif "ms4" in lc or "msl" in lc:
            bad.append(f"{c}: restricted GWL datatype")
    if bad:
        raise ValueError("leakage/contract guard refused predictors: " + "; ".join(bad))


def write_feature_dictionary(d: Path) -> None:
    fd = feature_dictionary()
    check_predictor_columns([r["column"] for r in fd if r["role"] == "FEATURE"], fd)
    _write_csv(d / "h12_feature_dictionary.csv", fd)


# --------------------------------------------------------------------------------------------- feature values
def _median(xs):
    return statistics.median(xs) if xs else None


def gwl_station_features(sv: dict) -> dict:
    pre, post = _median(sv["pre_monsoon_AM"]), _median(sv["post_monsoon_OND"])
    return {"pre": pre, "post": post, "fluct": (pre - post) if pre is not None and post is not None else None,
            "window": _median(sv["all"]), "march": _median(sv["late_window_march_recession"]),
            "dmin": sv.get("dmin"), "dmax": sv.get("dmax")}


def rain_station_features(days: list, t: int, fraction: float = 0.90) -> dict | None:
    """days: [(date, mm)] accepted Tier A days in the window. None if below the completeness threshold."""
    n = window_days(t)
    if len(days) < coverage_days(n, fraction):
        return None
    ys = t - 2
    js, je = date(ys, 6, 1), date(ys, 9, 30)
    jj = [mm for d, mm in days if js <= d <= je]
    jneed = coverage_days((je - js).days + 1, fraction)
    return {"mean": sum(mm for _, mm in days) / len(days),
            "jjas": (sum(jj) / len(jj)) if len(jj) >= jneed else None,
            "wet": sum(1 for _, mm in days if mm >= WET_DAY_MM) / len(days),
            "completeness": len(days) / n,
            "dmin": min(d for d, _ in days), "dmax": max(d for d, _ in days)}


def _fmt(x):
    return "" if x is None else f"{x:.4f}"


# Level 2 datasets. Each is a separate file with its own manifest; they are never pooled.
#   selector     candidate flag (from build_candidates) that admits a row
#   manual_gate  "primary" = >= 4 same-cycle readings; "ge2" = V3-D4 two-reading same-cycle Manual variant
#   needs_rf     the row must have >= 1 rainfall station with >= 90 % Tier A days (rainfall features always come
#                only from such stations; in GWL_ONLY they are missing when none exists, never zero-filled)
DATASETS = {
    "PRIMARY": {"file": "h12_feature_table_gwl_rf_primary.csv.gz", "selector": "scenario_joint_gwl_rf_eligible",
                "manual_gate": "primary", "needs_rf": True, "decision": None,
                "design": "GWL (>= 4 same-cycle, sign-restricted, Manual and Telemetric) + Manual Tier A rainfall "
                          ">= 90 %"},
    "GWL_ONLY": {"file": "h12_feature_table_gwl_only_sensitivity.csv.gz",
                 "selector": "sensitivity_gwl_only_eligible_NOT_AUTHORIZED", "manual_gate": "primary",
                 "needs_rf": False, "decision": "S4-D4",
                 "design": "S4-D4 sensitivity: GWL-eligible BLOCK-years without the rainfall requirement. The 12 GWL "
                           "columns are the design predictors; rainfall columns are present only where a >= 90 % "
                           "Tier A station exists and are otherwise missing."},
    "MANUAL_GE2": {"file": "h12_feature_table_manual_ge2_variant.csv.gz",
                   "selector": "sensitivity_joint_manual_ge2_variant", "manual_gate": "ge2", "needs_rf": True,
                   "decision": "V3-D4",
                   "design": "V3-D4 sensitivity: as PRIMARY, but the Manual GWL group uses stations with >= 2 "
                             "same-cycle readings (pre Apr-May T-2 before post Oct-Dec T-2); Telemetric keeps the "
                             ">= 4 gate."},
}
DATASET_RECOMMENDED_PREDICTORS = {"GWL_ONLY": "gwl_"}            # prefix of the design predictors, if restricted
OBS_DATE_FIELDS = ["candidate_id", "target_year", "feature_window_start", "prediction_cutoff", "gwl_obs_first_date",
                   "gwl_obs_last_date", "rf_obs_first_date", "rf_obs_last_date"]


def _feature_row(c: dict, id_cols, gw_by_block, rf_by_block, manual_gate: str, needs_rf: bool, feat_cols):
    """One feature row and its observation-date audit row. Raises if the row has no admissible source or any
    contributing observation lies outside 1 Apr T-2 .. C(T)."""
    from offline_preparation.features.leakage import assert_no_leakage
    b, t = c["block_lgd"], c["target_year"]
    r = {k: c[k] for k in id_cols}
    gdates = []
    for md in ("Manual", "Telemetric"):
        gate = manual_gate if md == "Manual" else "primary"
        fs = gw_by_block[gate].get((b, t, md), [])
        m = md.lower()
        r[f"gwl_{m}_n_stations"] = len(fs)
        for col, key in (("pre_monsoon_depth_m", "pre"), ("post_monsoon_depth_m", "post"),
                         ("fluctuation_m", "fluct"), ("window_median_depth_m", "window"),
                         ("march_recession_depth_m", "march")):
            r[f"gwl_{m}_{col}"] = _fmt(_median([f[key] for f in fs if f[key] is not None]))
        gdates += [f["dmin"] for f in fs] + [f["dmax"] for f in fs]
    rf = rf_by_block.get((b, t), [])
    r["rf_n_stations"] = len(rf)
    r["rf_mean_daily_mm"] = _fmt(statistics.fmean(f["mean"] for f in rf)) if rf else ""
    jj = [f["jjas"] for f in rf if f["jjas"] is not None]
    r["rf_monsoon_jjas_mean_daily_mm"] = _fmt(statistics.fmean(jj)) if jj else ""
    r["rf_wet_day_fraction"] = _fmt(statistics.fmean(f["wet"] for f in rf)) if rf else ""
    r["rf_min_station_completeness"] = _fmt(min(f["completeness"] for f in rf)) if rf else ""
    r.update(STATUS_LABELS)
    if r["gwl_manual_n_stations"] + r["gwl_telemetric_n_stations"] == 0 or (needs_rf and not rf):
        raise RuntimeError(f"eligible row {c['candidate_id']} has no feature source; refusing")
    rdates = [f["dmin"] for f in rf] + [f["dmax"] for f in rf]
    ws, we = v3.h12_window(t)
    alld = [d for d in gdates + rdates if d is not None]
    if len(alld) != len(gdates) + len(rdates):
        raise RuntimeError(f"{c['candidate_id']}: a contributing station has no observation dates")
    assert_no_leakage(feat_cols, alld, cutoff(t))                    # nothing after C(T) = 31 March T-1
    early = [d for d in alld if d < ws]
    if early:
        raise RuntimeError(f"{c['candidate_id']}: {len(early)} observations before the window start {ws}")
    g = [d for d in gdates if d is not None]
    obs = {"candidate_id": c["candidate_id"], "target_year": t, "feature_window_start": ws.isoformat(),
           "prediction_cutoff": we.isoformat(),
           "gwl_obs_first_date": min(g).isoformat() if g else "", "gwl_obs_last_date": max(g).isoformat() if g else "",
           "rf_obs_first_date": min(rdates).isoformat() if rdates else "",
           "rf_obs_last_date": max(rdates).isoformat() if rdates else ""}
    return r, obs


def build_feature_table(inp: Inputs, out_dir: Path, decisions_path: Path, log=print) -> dict:
    dec = require_approvals(decisions_path)              # refuses before any data is read
    variants = authorized_variants(dec)
    hashes_before = verify_inputs(inp)
    build = _fresh_dir(out_dir)
    states = load_state_layer(inp.p(inp.states), inp.pilot_states)
    blocks = load_block_layer(inp.p(inp.blocks), inp.pilot_states)
    log(f"[{_now()}] streaming GWL with values")
    gs = stream_gwl(inp, collect_values=True)
    gw_elig = gwl_window_eligibility(gs)
    rs = stream_rain(inp, collect_values=True)
    gw_qa, rf_qa = run_station_qa(inp, gs, rs, states, blocks)
    gwb, rfb = block_index(gw_qa, gw_elig, rf_qa, rs)
    cands = build_candidates(inp, load_label_candidates(inp), blocks, gwb, rfb, gw_qa)
    # per block-year station lists, by gate
    gw_by_block = {"primary": defaultdict(list), "ge2": defaultdict(list)}
    for k, e in gw_elig.items():
        st, t, md, ag, sc = k
        q = gw_qa[(st, ag, md, sc)]
        if not (q["usable_for_block_matching"] and e["sign_restricted"]):
            continue
        f = None
        if e["primary_ge4_same_cycle"]:
            f = gwl_station_features(gs["vals"][k])
            gw_by_block["primary"][(q["block_lgd"], t, md)].append(f)
        if md == "Manual" and (e["primary_ge4_same_cycle"] or e["experimental_manual_ge2_same_cycle"]):
            gw_by_block["ge2"][(q["block_lgd"], t, md)].append(f or gwl_station_features(gs["vals"][k]))
    rf_by_block = defaultdict(list)
    for key, s in rs["stations"].items():
        q = rf_qa[key]
        if not q["usable_for_block_matching"]:
            continue
        for t in TARGET_YEARS:
            f = rain_station_features(rs["vals"].get(key + (t,), []), t)
            if f:
                rf_by_block[(q["block_lgd"], t)].append(f)
    fd = feature_dictionary()
    feat_cols = [r["column"] for r in fd if r["role"] == "FEATURE"]
    check_predictor_columns(feat_cols, fd)
    id_cols = ["candidate_id", "state", "target_year", "block_lgd", "district_lgd_code", "official_category",
               "label_publication_date", "earliest_verified_availability", "prediction_cutoff",
               "fit_eligible_when_heldout_2023", "fit_eligible_when_heldout_2024", "fit_eligible_when_heldout_2025",
               "baseline_persistence_prior_category", "baseline_persistence_prior_year", "source_record_id",
               "source_document_sha256"]
    fields = id_cols + feat_cols + ["rf_min_station_completeness"] + list(STATUS_LABELS)
    _write_csv(build / "h12_feature_dictionary.csv", fd)
    built = {}
    for name, spec in DATASETS.items():
        if name in variants and variants[name]:
            built[name] = {"status": "NOT_AUTHORIZED", "decision": spec["decision"], "problems": variants[name]}
            continue
        rows, obs = [], []
        for c in cands:
            if c[spec["selector"]] is True:
                r, o = _feature_row(c, id_cols, gw_by_block, rf_by_block, spec["manual_gate"], spec["needs_rf"],
                                    feat_cols)
                rows.append(r); obs.append(o)
        d = build / name
        n, sha = _write_csv_gz(d / spec["file"], fields, rows)
        _write_csv(d / "feature_observation_dates.csv", obs, OBS_DATE_FIELDS)
        pref = DATASET_RECOMMENDED_PREDICTORS.get(name)
        dm = {"schema": "aquaviz.step4.h12_feature_table", "release": RELEASE, "dataset": name,
              "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "design": spec["design"],
              "authorizing_decision": spec["decision"] or "mandatory set " + ",".join(MANDATORY_FOR_BUILD),
              "never_pool_with": [k for k in DATASETS if k != name],
              "file": spec["file"], "rows": n, "sha256": sha,
              "feature_observation_dates_sha256": sha256_file(d / "feature_observation_dates.csv"),
              "target_column": "official_category", "group_column": "district_lgd_code",
              "baseline_only_columns": ["baseline_persistence_prior_category", "baseline_persistence_prior_year"],
              "feature_columns": feat_cols,
              "design_predictors": [c for c in feat_cols if c.startswith(pref)] if pref else feat_cols,
              "class_counts": dict(sorted(Counter(r["official_category"] for r in rows).items())),
              "rows_by_target_year": dict(sorted(Counter(str(r["target_year"]) for r in rows).items())),
              "distinct_blocks": len({r["block_lgd"] for r in rows}),
              "distinct_districts": len({r["district_lgd_code"] for r in rows}),
              "leakage_checks": "check_predictor_columns + offline_preparation.features.leakage.assert_no_leakage "
                                "(cutoff C(T) = 31 March T-1) on every row; no observation before 1 April T-2"}
        (d / "manifest.json").write_text(json.dumps(dm, indent=1), encoding="utf-8")
        built[name] = {k: dm[k] for k in ("status", "file", "rows", "sha256", "class_counts")}
        log(f"[{_now()}] {name}: {n} rows")
    hashes_after = verify_inputs(inp)
    man = {"schema": "aquaviz.step4.h12_feature_build", "release": RELEASE, "generated_utc": _now(),
           "status": "BUILT_PENDING_INDEPENDENT_VERIFICATION", "datasets": built,
           "pooling": "FORBIDDEN: each dataset is a separate design; never concatenate them",
           "code_sha256": sha256_file(Path(__file__)), "decisions_sha256": sha256_file(decisions_path),
           "inputs_sha256": hashes_before, "inputs_unchanged": hashes_after == hashes_before,
           "training_blocked_until": "independent verification and acceptance of the Step 4 class-support report"}
    (build / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    if not man["inputs_unchanged"]:
        raise RuntimeError("inputs changed during the build")
    _publish(build, out_dir)
    return man


# --------------------------------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("qa", "build"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--decisions", default=DECISIONS_FILE)
    a = ap.parse_args(argv)
    root = Path(".").resolve()
    inp = Inputs(root=root)
    if a.command == "qa":
        s = run_qa(inp, Path(a.out) if a.out else root / AUDIT_DIR)
        print(json.dumps({k: v for k, v in s.items() if k not in ("inputs_sha256", "gwl_rows_by_state_and_status")},
                         indent=1, default=str))
        return 0
    try:
        m = build_feature_table(inp, Path(a.out) if a.out else root / DATASET_DIR, root / a.decisions)
    except ApprovalMissing as exc:
        print(str(exc))
        return 2
    print(json.dumps({k: v for k, v in m.items() if k != "inputs_sha256"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
