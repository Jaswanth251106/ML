"""Nationwide assessment-unit identity and geometry registry (offline; reads stored official responses only).

Per primary label record (recent 2020-2025 and historical 2017):
  state     LGD state code (from the label database; LGD stateList)
  district  M7 rule-ordered match (geographic_matcher.Reference) against the LGD districts of the state, with official
            alternate spellings from Bharat Maps (district layer dtname/New_Name/d_pan_name, 2017 block layer district)
            attached to the same LGD code. Similarity only ever gives a CANDIDATE.
  unit type the National Compilation's own statement for that state and year (official_unit_types.csv)
  unit      the LGD entity of that type: BLOCK -> LGD blocks of the district; TALUK/MANDAL/TEHSIL -> LGD sub-districts;
            DISTRICT/UT -> LGD districts. Same M7 rules. A name found only in another district of the state is a
            CANDIDATE (district reorganisation is not assumed). VALLEY/ISLAND/FIRKA/REGION units have no LGD entity.
            Two published units of one state-year and series that reach the same LGD id are both left UNRESOLVED.
  geometry  BLOCK: Bharat Maps 2017 block polygon carrying the same LGD block code; certified (2017 vintage) only when
            the unit type is BLOCK by the official statement, the polygon is valid (or validly repaired), the block is
            still in the same LGD district, and the district has no LGD block missing from the 2017 layer (no evidence of
            later re-division). DISTRICT/UT: current Bharat Maps district polygon with the same LGD district code;
            certified only when every LGD district of the state is matched by exactly one unit that year.
            Sub-district units: no public official polygon. District polygons are reported separately as a declared
            district-level approximation and never as unit geometry.
Four M7 states: M7's decisions are taken as they are (assessment_unit_mapping_readiness.csv, read only). One upgrade
is applied and flagged: M7 left units in HISTORICAL_GEOMETRY_REVIEW only because the block type was not printed in
the list; the National Compilation states the unit type of MP/Odisha/Rajasthan as Blocks for 2020-2025, so where M7's
temporal risk is LOW those records become geometry-certified here (M7's files are unchanged).
"""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import re
from pathlib import Path

from level4_geography.src.boundary_loader import esri_polygon_to_geojson, vertex_count
from level4_geography.src.geographic_matcher import Reference, loose, norm
from level4_labels.verification.checks import RamGuard

# Same thresholds as the label re-verification: refuse to start below 1300 MiB available, abort below 1150 MiB,
# so the live collectors (which stop themselves below 1024 MiB) keep their margin.
GUARD = RamGuard(start_mib=1300, abort_mib=1150)

UNIT_REF = {"BLOCK": "LGD_BLOCK", "TALUK": "LGD_SUBDISTRICT", "MANDAL": "LGD_SUBDISTRICT",
            "TEHSIL": "LGD_SUBDISTRICT", "DISTRICT": "LGD_DISTRICT", "UT": "LGD_DISTRICT"}
NO_LGD = {"VALLEY": "valley (hydrological unit)", "ISLAND": "island", "FIRKA": "firka (revenue sub-unit)",
          "REGION": "region (assessed with Tamil Nadu)"}
URBAN = re.compile(r"(?i)\b(urban|city|municipal|corporation|nagar\s*nigam)\b|_urban")
NAT = "data/processed/groundwater_labels/nationwide"
ELIG = "data/audit/labels_nationwide/independent_verification/verified_label_eligibility.csv"
M7_KEEP = ("label_record_id", "identity_status", "official_district_id_lgd", "official_district_name_lgd",
           "verified_parent_status", "official_unit_id", "official_unit_id_type", "unit_level_evidence",
           "exact_unresolved_reason", "overall_status", "historical_compatibility", "geometry_identity",
           "geometry_source_year")
KEEP = ("record_id", "assessment_year", "cohort", "state_name", "state_lgd_code", "district_name",
        "assessment_unit_name_original", "assessment_unit_type", "assessment_series", "source_family",
        "category_normalized", "source_document_id", "source_page", "primary_record")


def tag(name: str) -> str:
    return re.sub(r"[^A-Za-z]+", "_", name).strip("_")


def rd(path: Path, keep=None):
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            yield {k: r.get(k, "") for k in keep} if keep else r


def wr(path: Path, rows: list[dict], cols=None) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = cols or list(dict.fromkeys(k for r in rows for k in r)) or ["empty"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return len(rows)


# --------------------------------------------------------------------------- LGD
def load_lgd(root: Path, cfg: dict) -> dict:
    m7 = root / cfg["m7_inputs"]["raw_dir"] / "administrative_references" / "lgd"
    new = root / cfg["storage"]["raw_dir"] / "lgd"
    nwd = root / cfg["m7_inputs"]["nationwide_lgd_districts_dir"]
    sp = new / "states.json" if (new / "states.json").is_file() else m7 / "states.json"
    out = {"states": json.loads(sp.read_text(encoding="utf-8")), "districts": {}, "blocks": {}, "subdistricts": {},
           "source": {}}
    for d in (m7 / "districts", nwd, new / "districts"):
        for p in sorted(d.glob("state_*.json")) if d.is_dir() else []:
            if p.name.endswith(".meta.json"):
                continue
            code = int(p.stem.split("_")[1])
            if code not in out["districts"]:
                out["districts"][code] = json.loads(p.read_text(encoding="utf-8"))
                out["source"][("districts", code)] = p.as_posix()
    for kind in ("blocks", "subdistricts"):
        for d in (m7 / kind, new / kind):
            for p in sorted(d.glob("district_*.json")) if d.is_dir() else []:
                if p.name.endswith(".meta.json"):
                    continue
                code = int(p.stem.split("_")[1])
                if code not in out[kind]:
                    out[kind][code] = json.loads(p.read_text(encoding="utf-8"))
                    out["source"][(kind, code)] = p.as_posix()
    return out


# --------------------------------------------------------------------------- Bharat Maps
def layer_dirs(root: Path, cfg: dict, lid: str) -> list[Path]:
    dirs = []
    for base in (root / cfg["m7_inputs"]["raw_dir"] / "official_boundaries" / "bharatmaps" / lid,
                 root / cfg["storage"]["raw_dir"] / "bharatmaps" / lid):
        if base.is_dir():
            dirs += [p for p in sorted(base.iterdir()) if p.is_dir()]
    return dirs


def index_layer(root: Path, cfg: dict, lid: str, code_field: str, convert_states: set, log) -> dict:
    """code -> attributes (+ processed geometry file for converted states). Pages are read one state at a time; the
    converted EPSG:4326 GeoJSON of a non-M7 state is written once under processed/nationwide/boundaries/<layer>/."""
    out_dir = root / cfg["storage"]["processed_dir"] / "boundaries" / lid
    idx = {}
    for d in layer_dirs(root, cfg, lid):
        state_tag = d.name
        target = out_dir / f"{state_tag}.geojson"
        listed = state_tag in convert_states
        # a state's GeoJSON is written once; later builds only re-index attributes (keeps memory low)
        convert = listed and not target.is_file()
        feats_out = []
        for p in sorted(x for x in d.glob("features_*.json") if not x.name.endswith(".meta.json")):
            body = p.read_bytes()
            j = json.loads(body)
            sha = hashlib.sha256(body).hexdigest()
            sr = j.get("spatialReference") or {}
            wkid = sr.get("latestWkid") or sr.get("wkid")
            for f in j.get("features", []):
                a = f.get("attributes", {})
                code = a.get(code_field)
                rec = {"attributes": a, "source_page": p.as_posix(), "page_sha256": sha, "state_dir": state_tag,
                       "geojson_file": target.as_posix() if listed else ""}
                if convert:
                    g, flags = esri_polygon_to_geojson(f.get("geometry"), wkid)
                    rec["conversion_flags"] = ";".join(flags)
                    rec["vertices"] = vertex_count(g)
                    if g:
                        feats_out.append({"type": "Feature", "properties": {**a, "_source_page": p.as_posix(),
                                                                            "_page_sha256": sha}, "geometry": g})
                if code is not None:
                    idx.setdefault(code, []).append(rec)
            del j
        if convert and feats_out and not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8") as fh:
                fh.write('{"type":"FeatureCollection","name":' + json.dumps(f"{lid}_{state_tag}_4326") +
                         ',"aquaviz_metadata":' + json.dumps({"layer_id": lid, "crs": "EPSG:4326 (exact inverse "
                         "spherical Mercator of the stored EPSG:3857 pages; no repair or simplification)"}) +
                         ',"features":[\n')
                for i, ft in enumerate(feats_out):
                    fh.write(("," if i else "") + json.dumps(ft, ensure_ascii=False) + "\n")
                fh.write("]}\n")
            log(f"{lid} {state_tag}: {len(feats_out)} features -> {target.name}")
        del feats_out
    return idx


def load_validity(root: Path, cfg: dict) -> dict:
    p = root / cfg["storage"]["audit_dir"] / "geometry_validity.csv"
    if not p.is_file():
        return {}
    return {(r["layer_id"], r["code"]): r for r in rd(p)}


# --------------------------------------------------------------------------- references
def district_refs(lgd: dict, bm_dist: dict, bm_block: dict) -> dict:
    refs = {}
    for sc, ds in lgd["districts"].items():
        R = Reference()
        for d in ds:
            R.add(d["districtCode"], d["districtNameEnglish"].strip(), parent=sc)
        refs[sc] = R
    for code, recs in bm_dist.items():
        for r in recs:
            a = r["attributes"]
            sc = a.get("state_lgd")
            if sc in refs:
                for fld in ("dtname", "New_Name", "d_pan_name"):
                    if a.get(fld) and str(a[fld]).strip():
                        refs[sc].add_alt(code, str(a[fld]).strip(), f"Bharat Maps BM_DISTRICT_CURRENT.{fld}")
    for code, recs in bm_block.items():
        for r in recs:
            a = r["attributes"]
            dl = a.get("Dist_LGD")
            for sc, R in refs.items():
                if dl in R.entities and a.get("district"):
                    R.add_alt(dl, str(a["district"]).strip(), "Bharat Maps BM_BLOCK_2017.district")
    return refs


def unit_ref(lgd: dict, kind: str, district_codes: list, bm_block: dict | None = None,
             bm_sub: dict | None = None) -> Reference:
    R = Reference()
    for dc in district_codes:
        for e in lgd[kind].get(dc) or []:
            if kind == "blocks":
                R.add(e["blockCode"], e["blockNameEnglish"].strip(), parent=dc)
            else:
                R.add(e["subdistrictCode"], e["subdistrictNameEnglish"].strip(), parent=dc)
    if kind == "blocks" and bm_block:
        for code, recs in bm_block.items():
            for r in recs:
                if code in R.entities and r["attributes"].get("block_name"):
                    R.add_alt(code, str(r["attributes"]["block_name"]).strip(), "Bharat Maps BM_BLOCK_2017.block_name")
    if kind == "subdistricts" and bm_sub:
        for code, recs in bm_sub.items():
            for r in recs:
                if code in R.entities and r["attributes"].get("sdtname"):
                    R.add_alt(code, str(r["attributes"]["sdtname"]).strip(),
                              "Bharat Maps BM_SUBDISTRICT_KARNATAKA.sdtname")
    return R


# --------------------------------------------------------------------------- main
def run(root: Path, cfg: dict, unit_types: dict, log) -> dict:
    pdir, adir = root / cfg["storage"]["processed_dir"], root / cfg["storage"]["audit_dir"]
    m7_states = set(cfg["m7_states"])
    GUARD.check("build start", start=True)
    lgd = load_lgd(root, cfg)
    st_code = {s["stateNameEnglish"].strip(): int(s["stateCode"]) for s in lgd["states"]}
    convert = {tag(s) for s in st_code if s not in m7_states}
    bm_block = index_layer(root, cfg, "BM_BLOCK_2017", "block_lgd", convert, log)
    bm_dist = index_layer(root, cfg, "BM_DISTRICT_CURRENT", "dist_lgd", convert, log)
    bm_sub = index_layer(root, cfg, "BM_SUBDISTRICT_KARNATAKA", "Subdt_LGD", convert, log)
    validity = load_validity(root, cfg)
    GUARD.check("after boundary index")
    log(f"LGD: {len(lgd['districts'])} states' district lists, {len(lgd['blocks'])} block lists, "
        f"{len(lgd['subdistricts'])} sub-district lists; BM 2017 blocks {len(bm_block)}, "
        f"BM districts {len(bm_dist)}, BM KA subdistricts {len(bm_sub)}")
    drefs = district_refs(lgd, bm_dist, bm_block)
    dist_of_state = {sc: [d["districtCode"] for d in ds] for sc, ds in lgd["districts"].items()}
    block_ref = {sc: unit_ref(lgd, "blocks", dl, bm_block) for sc, dl in dist_of_state.items()}
    sub_ref = {sc: unit_ref(lgd, "subdistricts", dl, bm_sub=bm_sub) for sc, dl in dist_of_state.items()}
    block_district = {e["blockCode"]: dc for dc, es in lgd["blocks"].items() for e in (es or [])}
    new_blocks_in_district = collections.defaultdict(list)
    for dc, es in lgd["blocks"].items():
        for e in es or []:
            if e["blockCode"] not in bm_block:
                new_blocks_in_district[dc].append(e["blockNameEnglish"].strip())

    elig = {r["record_id"]: r["verified_eligibility"] for r in rd(root / ELIG, ("record_id", "verified_eligibility"))} \
        if (root / ELIG).is_file() else {}
    m7 = {r["label_record_id"]: r for r in rd(root / cfg["m7_inputs"]["mapping_readiness"], M7_KEEP)}
    # streamed: the label file is read once and only primary records are kept as output rows
    recs = (r for r in rd(root / NAT / "corrected_labels.csv", KEEP) if r["primary_record"] == "YES")
    log(f"M7 readiness rows {len(m7)}")
    GUARD.check("after label load")

    rows = []
    for i, r in enumerate(recs):
        if i % 5000 == 0:
            GUARD.check(f"record {i}")
        yr, st = int(r["assessment_year"]), r["state_name"]
        sc = int(r["state_lgd_code"]) if r["state_lgd_code"] else st_code.get(st)
        # The National Compilation's statement describes the National-Compilation unit system. A record whose own
        # source prints a unit type (e.g. the TN state reports print FIRKA while the compilation lists TN taluks)
        # keeps its printed type: the two systems must never be merged.
        printed = (r["assessment_unit_type"] or "").strip().upper()
        stated = unit_types.get(yr, {}).get(st)
        if printed and printed != "NOT_STATED_IN_SOURCE":
            utype, basis = printed, "PRINTED_IN_RECORD_SOURCE"
        elif stated:
            utype, basis = stated, "NATIONAL_COMPILATION_STATEMENT"
        else:
            utype, basis = ("NOT_STATED" if yr != 2017 else "NOT_STATED_2017"), "NONE"
        o = {"record_id": r["record_id"], "assessment_year": yr, "cohort": r["cohort"], "state": st,
             "state_lgd_code": sc or "", "district_as_published": r["district_name"],
             "unit_name_as_published": r["assessment_unit_name_original"], "assessment_series": r["assessment_series"],
             "source_family": r["source_family"], "category": r["category_normalized"],
             "source_reference": f"{r['source_document_id']} PDF page {r['source_page']}",
             "official_unit_type": utype, "unit_type_basis": basis, "unit_type_published": r["assessment_unit_type"],
             "verified_eligibility": elig.get(r["record_id"], "HISTORICAL_NOT_ASSESSED" if yr == 2017 else "")}
        if st in m7_states and r["record_id"] in m7:
            o.update(from_m7(m7[r["record_id"]], utype))
        else:
            o.update(match_record(r, sc, utype, drefs, block_ref, sub_ref, lgd))
        rows.append(o)

    # collisions: two published units of one state-year-series on one official id
    seen = collections.defaultdict(list)
    for o in rows:
        if o["identity_status"] == "IDENTITY_VERIFIED" and o["official_unit_id"]:
            seen[(o["state"], o["assessment_year"], o["assessment_series"], o["official_unit_id_type"],
                  o["official_unit_id"])].append(o)
    n_coll = 0
    for k, os_ in seen.items():
        if len(os_) > 1:
            for o in os_:
                n_coll += 1
                o["identity_status"] = "UNRESOLVED_COLLISION"
                o["review_reason"] = (f"{len(os_)} published units of this state-year and series match LGD "
                                      f"{k[3]} {k[4]}: " + " | ".join(x["unit_name_as_published"] for x in os_))
    # district-unit certification needs a one-to-one cover of the state's LGD districts in that year
    dist_units = collections.defaultdict(set)
    for o in rows:
        if o["official_unit_id_type"] == "LGD_DISTRICT" and o["identity_status"] == "IDENTITY_VERIFIED":
            dist_units[(o["state"], o["assessment_year"], o["assessment_series"])].add(o["official_unit_id"])
    for o in rows:
        geometry(o, bm_block, bm_dist, validity, block_district, new_blocks_in_district, dist_units, dist_of_state, bm_sub=bm_sub)
        linkage(o, m7_states)
    GUARD.check("before writing")
    wr(pdir / "label_geography_crosswalk.csv", rows, COLS)
    registry(rows, pdir)
    coverage(rows, pdir, adir)
    lgd_tables(lgd, bm_block, bm_dist, pdir)
    S = {"records": len(rows), "collisions": n_coll,
         "identity": dict(collections.Counter(o["identity_status"] for o in rows)),
         "geometry": dict(collections.Counter(o["geometry_status"] for o in rows))}
    (adir / "build_summary.json").write_text(json.dumps(S, indent=1), encoding="utf-8")
    return S


COLS = ["record_id", "assessment_year", "cohort", "state", "state_lgd_code", "district_as_published",
        "district_lgd_code", "district_lgd_name", "district_identity_status", "district_match_rule",
        "district_match_evidence", "unit_name_as_published", "official_unit_type", "unit_type_basis", "unit_type_published",
        "assessment_series", "source_family", "category", "verified_eligibility", "official_unit_id",
        "official_unit_id_type", "official_unit_name", "unit_match_method", "unit_match_evidence", "identity_status",
        "reference_validity", "geographic_granularity", "geometry_status", "geometry_source", "geometry_source_vintage",
        "geometry_reference", "geometry_temporal_risk", "district_polygon_for_approximation", "review_reason",
        "identity_origin", "gwl_station_linkage", "rainfall_aggregation", "et_aggregation",
        "environmental_data_collected_for_state", "source_reference"]


def from_m7(m: dict, utype: str) -> dict:
    ident = {"UNIT_ID_CERTIFIED": "IDENTITY_VERIFIED", "PARENT_CERTIFIED_UNIT_AS_PUBLISHED": "UNIT_AS_PUBLISHED_PARENT_VERIFIED",
             "CANDIDATE": "CANDIDATE"}.get(m["identity_status"], "UNRESOLVED")
    o = {"district_lgd_code": m["official_district_id_lgd"], "district_lgd_name": m["official_district_name_lgd"],
         "district_identity_status": "IDENTITY_VERIFIED" if m["verified_parent_status"] == "VERIFIED" else "UNRESOLVED",
         "district_match_rule": "M7", "district_match_evidence": "M7 assessment_unit_mapping_readiness.csv",
         "official_unit_id": m["official_unit_id"], "official_unit_id_type": m["official_unit_id_type"],
         "official_unit_name": "", "unit_match_method": f"M7 ({m['identity_status']})",
         "unit_match_evidence": m["unit_level_evidence"], "identity_status": ident,
         "reference_validity": "M7: current LGD lists (retrieved 2026-12-03); historical validity per M7 notes",
         "identity_origin": "M7", "review_reason": m["exact_unresolved_reason"], "_m7": m}
    return o


def match_record(r, sc, utype, drefs, block_ref, sub_ref, lgd) -> dict:
    o = {"identity_origin": "NATIONWIDE", "review_reason": "", "official_unit_id": "", "official_unit_id_type": "",
         "official_unit_name": "", "unit_match_method": "", "unit_match_evidence": "",
         "reference_validity": "LGD lists as retrieved (current); identity of a name in an earlier year assumes "
                               "continuity of the same name in the same district"}
    dref = drefs.get(sc)
    dm = dref.match(r["district_name"], parent=sc) if dref else {"status": "UNRESOLVED", "rule": None, "ids": [],
                                                                 "evidence": "no LGD district list for the state"}
    dcode = dm["ids"][0] if dm["status"] == "MATCHED" else None
    o.update({"district_lgd_code": dcode or "", "district_lgd_name": dref.entities[dcode]["name"] if dcode else "",
              "district_identity_status": {"MATCHED": "IDENTITY_VERIFIED", "CANDIDATE": "IDENTITY_CANDIDATE",
                                           "AMBIGUOUS": "AMBIGUOUS"}.get(dm["status"], "UNRESOLVED"),
              "district_match_rule": dm["rule"] or "", "district_match_evidence": dm["evidence"]})
    name = r["assessment_unit_name_original"]
    kind = UNIT_REF.get(utype)
    if kind is None:
        o["identity_status"] = "UNIT_AS_PUBLISHED_PARENT_VERIFIED" if dcode else "UNRESOLVED"
        o["unit_match_method"] = "NO_LGD_ENTITY_FOR_UNIT_TYPE"
        o["review_reason"] = (f"official unit type {utype}: {NO_LGD.get(utype, 'not stated')}; no LGD identifier exists"
                              if utype in NO_LGD else f"official unit type {utype}")
        return o
    if kind == "LGD_DISTRICT":
        m = dref.match(name, parent=sc) if dref else {"status": "UNRESOLVED", "rule": None, "ids": [], "evidence": ""}
        return _apply(o, m, "LGD_DISTRICT", lambda k: dref.entities[k]["name"], scope="state")
    R = (block_ref if kind == "LGD_BLOCK" else sub_ref).get(sc)
    if R is None or not R.entities:
        o["identity_status"] = "UNRESOLVED"
        o["review_reason"] = f"no LGD {kind} list stored for the state"
        return o
    if dcode is None:
        m = R.match(name)                               # state-wide; never certified without a verified district
        if m["status"] == "MATCHED":
            m = dict(m, status="CANDIDATE", evidence=m["evidence"] + "; district not verified, so not certified")
        return _apply(o, m, kind, lambda k: R.entities[k]["name"], scope="state")
    m = R.match(name, parent=dcode)
    if m["status"] in ("UNRESOLVED", "CANDIDATE"):
        s = R.match(name)                               # exact name in another district of the state
        if s["status"] == "MATCHED":
            other = R.entities[s["ids"][0]]["parent"]
            m = {"status": "CANDIDATE", "rule": "EXACT_NAME_OTHER_DISTRICT", "ids": s["ids"],
                 "evidence": f"{s['evidence']} but listed under LGD district {other}, not {dcode} "
                             "(district reorganisation not assumed)"}
    o2 = _apply(o, m, kind, lambda k: R.entities[k]["name"], scope="district")
    if o2["identity_status"] in ("UNRESOLVED", "CANDIDATE") and URBAN.search(name):
        o2["review_reason"] = (o2["review_reason"] + "; " if o2["review_reason"] else "") + \
            "urban assessment unit: no LGD block/sub-district of that name"
    return o2


def _apply(o, m, kind, name_of, scope) -> dict:
    st = m["status"]
    o["unit_match_method"] = m["rule"] or ("NONE" if st == "UNRESOLVED" else st)
    o["unit_match_evidence"] = m["evidence"]
    if st == "MATCHED":
        k = m["ids"][0]
        o.update({"identity_status": "IDENTITY_VERIFIED", "official_unit_id": k, "official_unit_id_type": kind,
                  "official_unit_name": name_of(k)})
    elif st == "AMBIGUOUS":
        o.update({"identity_status": "AMBIGUOUS", "review_reason": f"several LGD {kind} ids: {m['ids']}"})
    elif st == "CANDIDATE":
        o.update({"identity_status": "CANDIDATE", "review_reason": f"candidate(s) {m['ids']}: {m['evidence']}"})
    else:
        o.update({"identity_status": "UNRESOLVED", "review_reason": f"no LGD {kind} of this name in the {scope}"})
    return o


def geometry(o, bm_block, bm_dist, validity, block_district, new_blocks, dist_units, dist_of_state,
             bm_sub=None) -> None:
    dc = o["district_lgd_code"]
    try:
        dci = int(dc)
    except (TypeError, ValueError):
        dci = None
    dpoly = bm_dist.get(dci) if dci is not None else None
    o["district_polygon_for_approximation"] = ("BM_DISTRICT_CURRENT dist_lgd=%s" % dci) if dpoly else (
        "M7 district layers" if o.get("identity_origin") == "M7" and dci else "")
    m = o.pop("_m7", None)
    o.update({"geometry_status": "", "geometry_source": "", "geometry_source_vintage": "", "geometry_reference": "",
              "geometry_temporal_risk": "", "geographic_granularity": o["official_unit_type"]})
    if m is not None:                                                     # M7 decisions
        ov = m["overall_status"]
        only_type = (ov == "HISTORICAL_GEOMETRY_REVIEW" and m["historical_compatibility"] == "LOW"
                     and m["exact_unresolved_reason"].startswith("block equivalence of the assessment unit only probable")
                     and o["official_unit_type"] == "BLOCK")
        if ov == "CERTIFIED_IDENTITY_AND_GEOMETRY":
            g = "GEOMETRY_CERTIFIED"
        elif only_type:
            g = "GEOMETRY_CERTIFIED"
            o["review_reason"] = ("UPGRADED_FROM_M7_HISTORICAL_GEOMETRY_REVIEW: unit type Blocks stated by "
                                  f"the National Compilation for {o['state']} {o['assessment_year']}; M7 temporal risk LOW")
        elif ov == "HISTORICAL_GEOMETRY_REVIEW":
            g = "GEOMETRY_REVIEW"
        else:
            g = "GEOMETRY_UNAVAILABLE"
        o.update({"geometry_status": g, "geometry_source": "BM_BLOCK_2017" if m["geometry_identity"] else "",
                  "geometry_source_vintage": m["geometry_source_year"], "geometry_reference": m["geometry_identity"],
                  "geometry_temporal_risk": m["historical_compatibility"]})
        return
    t, uid = o["official_unit_id_type"], o["official_unit_id"]
    if o["identity_status"] != "IDENTITY_VERIFIED":
        o["geometry_status"] = "GEOMETRY_UNAVAILABLE_IDENTITY_NOT_VERIFIED"
        return
    if t == "LGD_BLOCK":
        f = bm_block.get(uid)
        if not f:
            o["geometry_status"] = "GEOMETRY_UNAVAILABLE_BLOCK_NOT_IN_2017_LAYER"
            o["review_reason"] = (o["review_reason"] + "; " if o["review_reason"] else "") + \
                "LGD block has no Bharat Maps 2017 polygon (created or recoded after 2017?)"
            return
        a = f[0]["attributes"]
        v = validity.get(("BM_BLOCK_2017", str(uid)))
        risks = []
        if len(f) > 1:
            risks.append(f"{len(f)} polygons carry this LGD code")
        if a.get("Dist_LGD") != dci:
            risks.append(f"2017 polygon district LGD {a.get('Dist_LGD')} differs from current district {dci}")
        if new_blocks.get(dci):
            nb = new_blocks[dci]
            risks.append(f"current district has {len(nb)} LGD block(s) without a 2017 polygon "
                         f"({', '.join(nb[:4])}{'...' if len(nb) > 4 else ''})")
        if v is None:
            risks.append("polygon validity not checked")
        elif v["valid"] != "YES":
            risks.append(f"polygon invalid in source ({v['reason']})")
        if v and v.get("share_inside_district_pct") not in (None, "") and float(v["share_inside_district_pct"]) < 98:
            risks.append(f"only {v['share_inside_district_pct']}% of the 2017 polygon inside its district polygon")
        o.update({"geometry_source": "BM_BLOCK_2017", "geometry_source_vintage": "2017 (LGD 2017 block boundaries)",
                  "geometry_reference": f"{f[0]['geojson_file']} block_lgd={uid}",
                  "geometry_temporal_risk": "LOW" if not risks else "MEDIUM",
                  "geometry_status": "GEOMETRY_CERTIFIED" if not risks else "GEOMETRY_REVIEW"})
        if risks:
            o["review_reason"] = (o["review_reason"] + "; " if o["review_reason"] else "") + "; ".join(risks)
        return
    if t == "LGD_DISTRICT":
        f = bm_dist.get(uid)
        if not f:
            o["geometry_status"] = "GEOMETRY_UNAVAILABLE_NO_DISTRICT_POLYGON"
            return
        all_d = set(dist_of_state.get(int(o["state_lgd_code"]), [])) if o["state_lgd_code"] else set()
        covered = dist_units.get((o["state"], o["assessment_year"], o["assessment_series"]), set())
        ok = all_d and covered == all_d
        v = validity.get(("BM_DISTRICT_CURRENT", str(uid)))
        o.update({"geometry_source": "BM_DISTRICT_CURRENT",
                  "geometry_source_vintage": f"current (year_stat {f[0]['attributes'].get('year_stat')})",
                  "geometry_reference": f"{f[0]['geojson_file']} dist_lgd={uid}",
                  "geometry_temporal_risk": "LOW" if ok else "MEDIUM",
                  "geometry_status": "GEOMETRY_CERTIFIED" if ok and (v is None or v["valid"] == "YES") else "GEOMETRY_REVIEW"})
        if not ok:
            o["review_reason"] = (o["review_reason"] + "; " if o["review_reason"] else "") + \
                f"{len(covered)} district units vs {len(all_d)} current LGD districts: boundaries may have changed"
        return
    if t == "LGD_SUBDISTRICT" and bm_sub:
        f = bm_sub.get(uid)
        if f:
            a = f[0]["attributes"]
            v = validity.get(("BM_SUBDISTRICT_KARNATAKA", str(uid)))
            risks = []
            if len(f) > 1:
                risks.append(f"{len(f)} polygons carry this LGD code")
            if a.get("Dist_LGD") != dci:
                risks.append(f"polygon district LGD {a.get('Dist_LGD')} differs from current district {dci}")
            if v is None:
                risks.append("polygon validity not checked")
            elif v["valid"] != "YES":
                risks.append(f"polygon invalid in source ({v['reason']})")
            if v and v.get("share_inside_district_pct") not in (None, "") and float(v["share_inside_district_pct"]) < 98:
                risks.append(f"only {v['share_inside_district_pct']}% of the polygon inside its district polygon")
            o.update({"geometry_source": "BM_SUBDISTRICT_KARNATAKA",
                      "geometry_source_vintage": "BharatMaps Karnataka SubDistrict (with Subdt_LGD)",
                      "geometry_reference": f"{f[0]['geojson_file']} Subdt_LGD={uid}",
                      "geometry_temporal_risk": "LOW" if not risks else "MEDIUM",
                      "geometry_status": "GEOMETRY_CERTIFIED" if not risks else "GEOMETRY_REVIEW"})
            if risks:
                o["review_reason"] = (o["review_reason"] + "; " if o["review_reason"] else "") + "; ".join(risks)
            return
    o["geometry_status"] = "GEOMETRY_UNAVAILABLE_NO_OFFICIAL_SUBDISTRICT_POLYGON"


def linkage(o, m7_states) -> None:
    env = o["state"] in m7_states
    unit_poly = o["geometry_status"] == "GEOMETRY_CERTIFIED"
    dist_ok = o["district_identity_status"] == "IDENTITY_VERIFIED"
    if unit_poly:
        g = "UNIT_POLYGON_POINT_IN_POLYGON"
        a = "UNIT_POLYGON_AREAL_AGGREGATION"
    elif dist_ok:
        g = "DISTRICT_LEVEL_ONLY_DECLARED_APPROXIMATION"
        a = "DISTRICT_LEVEL_ONLY_DECLARED_APPROXIMATION"
    else:
        g = a = "NOT_POSSIBLE_NO_VERIFIED_GEOGRAPHY"
    o["gwl_station_linkage"] = g
    o["rainfall_aggregation"] = a
    o["et_aggregation"] = a
    o["environmental_data_collected_for_state"] = ("YES_COLLECTION_IN_PROGRESS (GWL, RF, ET four-state queues)"
                                                   if env else "NO (outside the authorized four-state collections)")


def registry(rows, pdir: Path) -> None:
    units, aliases = {}, []
    for o in rows:
        k = (o["state"], o["assessment_series"], o["official_unit_type"], norm(o["district_as_published"]),
             loose(o["unit_name_as_published"]))
        uid = "NU-" + hashlib.sha1("|".join(map(str, k)).encode()).hexdigest()[:12].upper()
        o["_unit_ref"] = uid
        u = units.setdefault(uid, {"unit_ref_id": uid, "state": o["state"], "assessment_series": o["assessment_series"],
                                   "official_unit_type": o["official_unit_type"], "district_key": k[3],
                                   "unit_key": k[4], "names_as_published": set(), "districts_as_published": set(),
                                   "assessment_years": set(), "official_ids": set(), "identity_statuses": set(),
                                   "geometry_statuses": set(), "methods": set()})
        u["names_as_published"].add(o["unit_name_as_published"])
        u["districts_as_published"].add(o["district_as_published"])
        u["assessment_years"].add(str(o["assessment_year"]))
        if o["official_unit_id"]:
            u["official_ids"].add(f"{o['official_unit_id_type']}:{o['official_unit_id']}")
        u["identity_statuses"].add(o["identity_status"])
        u["geometry_statuses"].add(o["geometry_status"])
        u["methods"].add(o["unit_match_method"])
        aliases.append({"unit_ref_id": uid, "record_id": o["record_id"], "assessment_year": o["assessment_year"],
                        "name_as_published": o["unit_name_as_published"],
                        "district_as_published": o["district_as_published"], "source_reference": o["source_reference"],
                        "official_unit_name": o["official_unit_name"]})
    out = []
    for u in units.values():
        r = {k: (" | ".join(sorted(v)) if isinstance(v, set) else v) for k, v in u.items()}
        r["identity_status"] = ("IDENTITY_VERIFIED" if u["identity_statuses"] == {"IDENTITY_VERIFIED"}
                                and len(u["official_ids"]) == 1 else
                                "INCONSISTENT_ACROSS_YEARS" if len(u["official_ids"]) > 1 else
                                sorted(u["identity_statuses"])[0])
        out.append(r)
    wr(pdir / "assessment_unit_identity_registry.csv", sorted(out, key=lambda r: (r["state"], r["unit_ref_id"])))
    wr(pdir / "assessment_unit_aliases.csv", aliases)
    for o in rows:
        o.pop("_unit_ref", None)


def coverage(rows, pdir: Path, adir: Path) -> None:
    by = collections.defaultdict(list)
    for o in rows:
        by[(o["state"], o["assessment_year"])].append(o)
    cov = []
    for (st, yr), os_ in sorted(by.items(), key=lambda x: (x[0][0], x[0][1])):
        n = len(os_)
        c = collections.Counter(o["identity_status"] for o in os_)
        g = collections.Counter(o["geometry_status"] for o in os_)
        cov.append({"state": st, "assessment_year": yr, "official_unit_type": os_[0]["official_unit_type"],
                    "primary_labels": n,
                    "verified_four_class": sum(o["verified_eligibility"] == "VERIFIED_FOUR_CLASS" for o in os_),
                    "state_identity": n,
                    "district_identity_verified": sum(o["district_identity_status"] == "IDENTITY_VERIFIED" for o in os_),
                    "unit_identity_verified": c["IDENTITY_VERIFIED"],
                    "unit_as_published_parent_verified": c["UNIT_AS_PUBLISHED_PARENT_VERIFIED"],
                    "official_identifier": sum(bool(o["official_unit_id"]) and o["identity_status"] == "IDENTITY_VERIFIED" for o in os_),
                    "candidates": c["CANDIDATE"] + c["AMBIGUOUS"], "unresolved": c["UNRESOLVED"] + c["UNRESOLVED_COLLISION"],
                    "geometry_certified": g["GEOMETRY_CERTIFIED"], "geometry_review": g["GEOMETRY_REVIEW"],
                    "geometry_unavailable": n - g["GEOMETRY_CERTIFIED"] - g["GEOMETRY_REVIEW"],
                    "certified_four_class_with_geometry": sum(o["verified_eligibility"] == "VERIFIED_FOUR_CLASS"
                                                              and o["geometry_status"] == "GEOMETRY_CERTIFIED" for o in os_),
                    "pct_unit_identity_verified": round(100 * c["IDENTITY_VERIFIED"] / n, 1),
                    "pct_geometry_certified": round(100 * g["GEOMETRY_CERTIFIED"] / n, 1)})
    wr(pdir / "state_year_mapping_coverage.csv", cov)
    wr(pdir / "mapping_candidates_for_review.csv",
       [o for o in rows if o["identity_status"] in ("CANDIDATE", "AMBIGUOUS", "UNRESOLVED_COLLISION")
        or o["district_identity_status"] in ("IDENTITY_CANDIDATE", "AMBIGUOUS")], COLS)
    wr(pdir / "missing_official_geometry.csv",
       [{k: o[k] for k in ("record_id", "state", "assessment_year", "official_unit_type", "district_as_published",
                           "unit_name_as_published", "identity_status", "official_unit_id", "geometry_status",
                           "district_polygon_for_approximation", "review_reason")}
        for o in rows if o["geometry_status"] != "GEOMETRY_CERTIFIED"])
    wr(pdir / "label_environmental_linkage_readiness.csv",
       [{k: o[k] for k in ("record_id", "state", "assessment_year", "cohort", "category", "verified_eligibility",
                           "official_unit_type", "identity_status", "geometry_status", "district_lgd_code",
                           "gwl_station_linkage", "rainfall_aggregation", "et_aggregation",
                           "environmental_data_collected_for_state")} for o in rows])


def lgd_tables(lgd, bm_block, bm_dist, pdir: Path) -> None:
    names = {int(s["stateCode"]): s["stateNameEnglish"].strip() for s in lgd["states"]}
    d_rows, b_rows, s_rows = [], [], []
    dname = {}
    for sc, ds in sorted(lgd["districts"].items()):
        for d in ds:
            dname[d["districtCode"]] = (sc, d["districtNameEnglish"].strip())
            d_rows.append({"state": names.get(sc, sc), "lgd_state_code": sc, "lgd_district_code": d["districtCode"],
                           "district_name": d["districtNameEnglish"].strip(), "census2011_code": d.get("census2011Code", ""),
                           "polygon_bm_district_current": "YES" if d["districtCode"] in bm_dist else "NO",
                           "source": lgd["source"].get(("districts", sc), "")})
    for kind, rows, idf, nf in (("blocks", b_rows, "blockCode", "blockNameEnglish"),
                                ("subdistricts", s_rows, "subdistrictCode", "subdistrictNameEnglish")):
        for dc, es in sorted(lgd[kind].items()):
            sc, dn = dname.get(dc, ("", ""))
            for e in es or []:
                r = {"state": names.get(sc, sc), "lgd_district_code": dc, "district_name": dn,
                     f"lgd_{kind[:-1]}_code": e[idf], f"{kind[:-1]}_name": e[nf].strip(),
                     "source": lgd["source"].get((kind, dc), "")}
                if kind == "blocks":
                    r["polygon_bm_block_2017"] = "YES" if e[idf] in bm_block else "NO"
                rows.append(r)
    wr(pdir / "lgd_districts.csv", d_rows)
    wr(pdir / "lgd_blocks.csv", b_rows)
    wr(pdir / "lgd_subdistricts.csv", s_rows)
