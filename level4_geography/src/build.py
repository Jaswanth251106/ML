"""Offline build of all M7 outputs from the stored raw responses, the M6 labels and the India-WRIS archives."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import assessment_unit_reference as aur
from . import boundary_loader as bl
from . import district_crosswalk as dx
from . import geographic_coverage as cov
from .georef_registry import utcnow
from .official_boundary_sources import load_lgd

ID_FIELDS = {"BM_STATE_CURRENT": ("State_LGD", "STNAME"), "BM_DISTRICT_CURRENT": ("dist_lgd", "dtname"),
             "BM_DISTRICT_2017": ("Dist_LGD", "dtname"), "BM_BLOCK_2017": ("block_lgd", "block_name")}
OUT_DIR = {"STATE": "state_boundaries", "DISTRICT": "district_boundaries", "BLOCK": "block_boundaries"}


def write_csv(path: Path, rows: list[dict], cols: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = cols or (list(rows[0].keys()) if rows else ["empty"])
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def process_layers(cfg, root, raw, proc, log):
    """GeoJSON (EPSG:4326) analysis copies + geometry checks + per-layer inventory."""
    tags = {re.sub(r"[^A-Za-z]+", "_", s["name"]).strip("_"): s["name"] for s in cfg["states"]}
    layer_feats, layer_ids, block_polys, checks, inventory = {}, {}, defaultdict(dict), [], []
    coded, layer_share = Counter(), {}
    for layer in cfg["boundary_layers"]:
        lid = layer["layer_id"]
        ldir = raw / "official_boundaries" / "bharatmaps" / lid
        meta = json.loads((ldir / "layer_metadata.json").read_text(encoding="utf-8")) if (ldir / "layer_metadata.json").is_file() else {}
        smeta = json.loads((ldir / "service_metadata.json").read_text(encoding="utf-8")) if (ldir / "service_metadata.json").is_file() else {}
        feats, pages = bl.load_layer_features(ldir)
        idf, namef = ID_FIELDS[lid]
        out_feats, seen_ids, seen_geo = [], Counter(), Counter()
        layer_feats[lid], layer_ids[lid] = defaultdict(list), defaultdict(dict)
        for f in feats:
            seen_ids[(f["source_page"].parent.name, f["attributes"].get(idf))] += 1
            seen_geo[bl.geometry_hash(f["geometry"])] += 1
        per_state = Counter()
        flag_counts = Counter()
        for f in feats:
            state = tags.get(f["source_page"].parent.name, f["source_page"].parent.name)
            a = f["attributes"]
            g, flags = bl.esri_polygon_to_geojson(f["geometry"], f["wkid"])
            code = a.get(idf)
            if code in (None, "", 0):
                flags.append("SOURCE_IDENTIFIER_MISSING")
            elif seen_ids[(f["source_page"].parent.name, code)] > 1:
                flags.append("DUPLICATE_IDENTIFIER_IN_LAYER")
            display = a.get(namef) or a.get("D_Pan_Name") or ""
            coded[(lid, state)] += code not in (None, "", 0)
            gh = bl.geometry_hash(f["geometry"])
            if gh and seen_geo[gh] > 1:
                flags.append("DUPLICATE_GEOMETRY_IN_LAYER")
            flag_counts.update(flags or ["OK"])
            per_state[state] += 1
            layer_feats[lid][state].append(f)
            if code not in (None, "", 0):
                layer_ids[lid][state].setdefault(code, {"name": display, **{k: a.get(k) for k in a if not k.upper().startswith("SHAPE")}})
            if lid == "BM_BLOCK_2017" and code not in (None, "", 0):
                block_polys[state][code] = {"block_lgd": code, "block_name": a.get("block_name"), "dist_lgd": a.get("Dist_LGD"),
                                            "geometry": g}
            checks.append({"layer_id": lid, "state": state, "source_identifier_field": idf, "source_identifier": code,
                           "name": display, "objectid": a.get("OBJECTID"), "geometry_type": g["type"] if g else "",
                           "parts": (1 if g and g["type"] == "Polygon" else len(g["coordinates"]) if g else 0),
                           "vertices": bl.vertex_count(g), "geometry_sha16": gh,
                           "flags": ";".join(sorted(set(flags))) or "OK",
                           "source_page": f["source_page"].relative_to(root).as_posix()})
            if g is not None:
                props = {k: v for k, v in a.items() if not k.upper().startswith("SHAPE")}
                props.update({"aquaviz_layer_id": lid, "aquaviz_state": state, "aquaviz_source_crs": "EPSG:3857",
                              "aquaviz_geometry_flags": ";".join(sorted(set(flags))),
                              "aquaviz_source_page": f["source_page"].relative_to(root).as_posix()})
                out_feats.append({"type": "Feature", "properties": props, "geometry": g, "bbox": bl.bbox(g)})
        analysis = proc / OUT_DIR[layer["level"]] / f"{lid.lower()}_4326.geojson"
        bl.write_geojson(analysis, out_feats, {
            "layer_id": lid, "crs": "EPSG:4326 (converted from EPSG:3857 by exact inverse spherical Mercator; "
            "vertices unchanged otherwise, no repair or simplification)", "source_service": layer["service"],
            "source_layer": layer["layer"], "version_note": layer["version_note"],
            "layer_description": meta.get("description", ""), "service_description": smeta.get("serviceDescription", ""),
            "copyright_text": meta.get("copyrightText", "") or smeta.get("copyrightText", ""),
            "attribution": "Boundaries: NIC Bharat Maps (mapservice.gov.in); per the layer description derived from "
                           "Survey of India administrative boundaries and LGD codes. Use and redistribution terms are "
                           "not stated in the service metadata.",
            "generated_utc": utcnow()})
        log(f"layer {lid}: {len(feats)} features, {len(out_feats)} written, flags {dict(flag_counts)}")
        ids_files = {p.parent.name: json.loads(p.read_text(encoding="utf-8")).get("objectIds") or []
                     for p in ldir.glob("*/object_ids.json")}
        for tag, state in tags.items():
            ps = [p for p in pages if p["file"].parent.name == tag]
            layer_share[(lid, state)] = coded[(lid, state)] / per_state[state] if per_state[state] else 0.0
            inventory.append({
                "layer_id": lid, "level": layer["level"], "state": state, "service": layer["service"],
                "layer": layer["layer"], "where": layer["where"], "version_note": layer["version_note"],
                "layer_description": (meta.get("description") or "")[:300],
                "native_crs": "/".join(sorted({str(p["wkid"]) for p in ps})) or "", "geometry_type": "/".join(sorted({str(p["geometryType"]) for p in ps})),
                "features_listed_by_service": len(ids_files.get(tag, [])), "features_stored": per_state[state],
                "features_without_source_identifier": per_state[state] - coded[(lid, state)],
                "complete": "YES" if ps and len(ids_files.get(tag, [])) == per_state[state] else "NO",
                "raw_pages": len(ps), "raw_bytes": sum(p["file"].stat().st_size for p in ps),
                "raw_pages_sha256_of_hashes": hashlib.sha256("".join(p["sha256"] for p in ps).encode()).hexdigest(),
                "raw_dir": (ldir / tag).relative_to(root).as_posix(),
                "analysis_file": analysis.relative_to(root).as_posix(),
                "geometry_check": "ring closure, >=4 points, non-zero area, finite, India extent, orphan holes, duplicate ids/geometries; "
                                  "self-intersection and overlap NOT checked (no geometry library)",
                "terms": "not stated in service metadata; attribution recorded"})
    return layer_feats, layer_ids, block_polys, checks, inventory, layer_share


def build_all(cfg: dict, root: Path, reg, log) -> dict:
    st = cfg["storage"]
    raw, proc, audit = root / st["raw_dir"], root / st["processed_dir"], root / st["audit_dir"]
    lgd = load_lgd(raw)
    lgd_meta = json.loads((raw / "administrative_references/lgd/states.json.meta.json").read_text(encoding="utf-8"))
    state_codes = {s["name"]: next(x["stateCode"] for x in lgd["states"] if x["stateNameEnglish"].strip().upper() == s["name"].upper())
                   for s in cfg["states"]}

    layer_feats, layer_ids, block_polys, checks, inventory, layer_share = process_layers(cfg, root, raw, proc, log)

    # cross-layer consistency: block (2017) representative point inside the current polygon of its 2017 district code
    districts_now = {}
    for state, feats in layer_feats["BM_DISTRICT_CURRENT"].items():
        for f in feats:
            g, _ = bl.esri_polygon_to_geojson(f["geometry"], f["wkid"])
            if g and f["attributes"].get("dist_lgd"):
                districts_now[f["attributes"]["dist_lgd"]] = g
    consistency = []
    for state, polys in block_polys.items():
        for code, bp in sorted(polys.items()):
            g = bp["geometry"]
            pt = bl.representative_point(g) if g else None
            d = districts_now.get(bp["dist_lgd"])
            res = ("NO_INTERIOR_POINT" if pt is None else "NO_CURRENT_DISTRICT_POLYGON" if d is None
                   else "INSIDE" if bl.contains(d, pt) else "OUTSIDE_DISTRICT_REORGANISED_OR_MISMATCH")
            consistency.append({"state": state, "lgd_block_code": code, "block_name_2017": bp["block_name"],
                                "district_lgd_2017": bp["dist_lgd"], "test_point_lon": round(pt[0], 6) if pt else "",
                                "test_point_lat": round(pt[1], 6) if pt else "", "result": res})
    write_csv(audit / "block_in_district_consistency.csv", consistency)

    # official reference tables (LGD)
    refs = dx.build_district_reference(cfg, lgd, layer_feats)
    lgd_rows, sub_rows, blk_rows = [], [], []
    for s in cfg["states"]:
        ref = refs[s["name"]]
        for code, e in sorted(ref.entities.items()):
            lgd_rows.append({"state": s["name"], "lgd_state_code": state_codes[s["name"]], "lgd_district_code": code,
                             "district_name": e["name"], "district_name_local": e["extra"]["local_name"],
                             "census2011_code": e["extra"]["census2011"], "census2001_code": e["extra"]["census2001"],
                             "alternate_official_names": dx.alt_names(ref, code),
                             "polygon_bm_current": "YES" if code in layer_ids["BM_DISTRICT_CURRENT"].get(s["name"], {}) else "NO",
                             "polygon_bm_2017": "YES" if code in layer_ids["BM_DISTRICT_2017"].get(s["name"], {}) else "NO",
                             "bm_current_year_stat": (layer_ids["BM_DISTRICT_CURRENT"].get(s["name"], {}).get(code) or {}).get("year_stat", ""),
                             "lgd_retrieved_utc": lgd_meta["retrieved_utc"]})
            for x in lgd["subdistricts"].get(code) or []:
                sub_rows.append({"state": s["name"], "lgd_district_code": code, "district_name": e["name"],
                                 "lgd_subdistrict_code": x["subdistrictCode"], "subdistrict_name": x["subdistrictNameEnglish"].strip(),
                                 "census2011_code": (x.get("census2011Code") or "").strip(), "polygon": "NOT AVAILABLE"})
            for x in lgd["blocks"].get(code) or []:
                p = block_polys.get(s["name"], {}).get(x["blockCode"])
                blk_rows.append({"state": s["name"], "lgd_district_code": code, "district_name": e["name"],
                                 "lgd_block_code": x["blockCode"], "block_name": x["blockNameEnglish"].strip(),
                                 "polygon_bm_block_2017": "YES" if p else "NO",
                                 "bm_2017_block_name": p["block_name"] if p else "",
                                 "bm_2017_district_lgd": p["dist_lgd"] if p else ""})

    # India-WRIS crosswalk
    wris = dx.read_india_wris_districts(cfg, root)
    wris_xw = dx.build_wris_crosswalk(cfg, refs, wris, dx.read_request_aliases(root), lgd_meta["retrieved_utc"])
    certified_wris = defaultdict(list)
    for w in wris_xw:
        if w.get("review_status") == "ACCEPTED_BY_RULE":
            certified_wris[(w["state"], w["lgd_district_code"])].append(w["india_wris_district_id"])

    # assessment units
    labels = aur.read_labels(root / cfg["inputs"]["m6_labels"])
    with (root / cfg["inputs"]["m6_unit_reference"]).open(encoding="utf-8", newline="") as fh:
        m6_refs = list(csv.DictReader(fh))
    m6_keys = {f"{r['state']}|{r['district_key']}|{r['unit_key']}" for r in m6_refs}
    doc_ids = sorted({r["source_doc_id"] for r in labels})
    evidence = aur.unit_type_evidence(root / "data/interim/official_groundwater_assessments/text", doc_ids)
    defining = aur.stated_types(evidence)
    units, versions = aur.build_units(labels, m6_keys, refs, lgd, state_codes, block_polys, defining)
    covered = {u["m6_reference_key"] for u in units if u["m6_reference_key"]}
    m6_missing = sorted(m6_keys - covered)

    unit_district = []
    for u in units:
        code = u["lgd_district_code"]
        e = refs[u["state"]].entities.get(code) if code != "" else None
        unit_district.append({
            "unit_ref_id": u["unit_ref_id"], "state": u["state"], "unit_series": u["unit_series"],
            "unit_name_as_published": u["unit_name_as_published"], "district_as_published": u["district_as_published"],
            "assessment_years": u["assessment_years"], "lgd_district_code": code, "lgd_district_name": e["name"] if e else "",
            "census2011_district_code": e["extra"]["census2011"] if e else "",
            "parent_district_status": u["parent_district_status"], "match_rule": u["parent_district_rule"],
            "match_evidence": u["parent_district_evidence"],
            "india_wris_district_ids_certified": " ".join(certified_wris.get((u["state"], code), [])) if e else "",
            "evidence_source": "district printed in the official GWRA document (" + u["source_doc_ids"] + "); LGD districtList",
            "temporal_note": "printed district is as of the assessment year; LGD code is the current district of that "
                             "name, whose extent may differ after reorganisation"})

    series = aur.series_of(labels)
    changes = cov.administrative_changes(cfg, lgd, state_codes, refs, layer_ids, units, labels, series, layer_share)
    unresolved = cov.unresolved_rows(units, wris_xw, cfg["sources_checked_without_usable_download"])
    coverage = cov.coverage_rows(cfg, refs, wris_xw, units, changes, layer_ids)

    # assessment-unit linked block polygons (one feature per block, listing the linked unit references)
    links = defaultdict(list)
    for u in units:
        if u["boundary_availability"].startswith("AVAILABLE"):
            links[(u["state"], u["official_unit_id"])].append(u)
    feats = []
    for (state, code), us in sorted(links.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        p = block_polys[state][code]
        feats.append({"type": "Feature", "geometry": p["geometry"], "properties": {
            "state": state, "lgd_block_code": code, "bm_2017_block_name": p["block_name"], "bm_2017_district_lgd": p["dist_lgd"],
            "unit_ref_ids": [u["unit_ref_id"] for u in us], "unit_series": [u["unit_series"] for u in us],
            "unit_names_as_published": [u["unit_name_as_published"] for u in us],
            "equivalence": sorted({u["unit_equivalence"] for u in us}), "boundary_version": "LGD 2017 block polygon",
            "temporal_note": "2017 boundary applied to assessments 2020-2025; post-2017 changes not reflected"}})
    bl.write_geojson(proc / "assessment_unit_boundaries" / "assessment_unit_block_polygons_4326.geojson", feats,
                     {"crs": "EPSG:4326", "note": "Administrative block polygons linked to assessment-unit references by "
                      "LGD block code. Only units whose unit name equals an LGD block of the same district are linked; "
                      "see unit_equivalence. Firka, taluk and urban units have no polygon here.", "generated_utc": utcnow()})

    # source inventory: every stored response + read-only inputs
    src_inv = []
    for r in reg.resources():
        fp = Path(r["file_path"]) if r["file_path"] else None
        src_inv.append({"resource_id": r["resource_id"], "publisher": publisher_of(r["url"]), "url": r["url"],
                        "form_parameters": r["params"], "status": r["status"],
                        "file": fp.relative_to(root).as_posix() if fp and fp.is_absolute() and root in fp.parents else (r["file_path"] or ""),
                        "sha256": r["sha256"] or "", "retrieved_utc": r["retrieved_utc"], "role": "downloaded by M7"})
    tls = raw / "tls" / "root-yr-by-x1.pem"
    if tls.is_file():
        src_inv.append({"resource_id": "TLS:root-yr-by-x1", "publisher": "Let's Encrypt (ISRG)",
                        "url": cfg["network"]["tls_chain_completion"]["url"], "status": "STORED",
                        "file": tls.relative_to(root).as_posix(), "sha256": sha_file(tls),
                        "role": "TLS chain completion for mapservice.gov.in (not geographic data)"})
    for inp in (cfg["inputs"]["m6_labels"], cfg["inputs"]["m6_unit_reference"]):
        src_inv.append({"resource_id": "INPUT:" + Path(inp).name, "publisher": "AquaViz M6 (CGWB documents)", "url": "",
                        "status": "READ_ONLY_INPUT", "file": inp, "sha256": sha_file(root / inp), "role": "input, not modified"})
    for f in sorted({w["source_file"] for w in wris if not w.get("missing")}):
        src_inv.append({"resource_id": "INPUT:india_wris_master_districts", "publisher": "India-WRIS (archived by the groundwater collector)",
                        "url": "https://indiawris.gov.in/masterDistrict/getDistrictbyState", "status": "READ_ONLY_INPUT",
                        "file": f, "sha256": sha_file(root / f), "role": "input, not modified"})

    xw = proc / "crosswalks"
    write_csv(xw / "india_wris_district_crosswalk.csv", wris_xw)
    write_csv(xw / "official_assessment_units.csv", units)
    write_csv(xw / "assessment_unit_versions.csv", versions)
    write_csv(xw / "assessment_unit_district_crosswalk.csv", unit_district)
    write_csv(xw / "lgd_districts.csv", lgd_rows)
    write_csv(xw / "lgd_subdistricts.csv", sub_rows)
    write_csv(xw / "lgd_blocks.csv", blk_rows)
    write_csv(audit / "official_boundary_inventory.csv", inventory)
    write_csv(audit / "geographic_source_inventory.csv", src_inv,
              ["resource_id", "publisher", "url", "form_parameters", "status", "file", "sha256", "retrieved_utc", "role"])
    write_csv(audit / "geometry_checks.csv", checks)
    write_csv(audit / "administrative_changes.csv", changes)
    write_csv(audit / "unresolved_geography.csv", unresolved)
    write_csv(audit / "geographic_coverage.csv", coverage)
    write_csv(audit / "assessment_unit_type_evidence.csv", evidence)
    write_csv(audit / "sources_checked_without_usable_download.csv", cfg["sources_checked_without_usable_download"])

    totals = {
        "lgd_districts": len(lgd_rows), "lgd_subdistricts": len(sub_rows), "lgd_blocks": len(blk_rows),
        "boundary_features": len(checks), "boundary_features_flagged": sum(c["flags"] != "OK" for c in checks),
        "india_wris_district_ids": len(wris_xw),
        "india_wris_certified": sum(w.get("review_status") == "ACCEPTED_BY_RULE" for w in wris_xw),
        "india_wris_candidate": sum(w.get("review_status") == "MANUAL_REVIEW_REQUIRED" for w in wris_xw),
        "india_wris_unresolved": sum(w.get("review_status") == "UNRESOLVED" for w in wris_xw),
        "assessment_unit_references": len(units), "m6_reference_keys": len(m6_keys),
        "m6_reference_keys_not_covered": len(m6_missing),
        "unit_match_status": dict(Counter(u["match_status"] for u in units)),
        "units_with_geometry": sum(u["boundary_availability"].startswith("AVAILABLE") for u in units),
        "administrative_changes": len(changes), "unresolved_rows": len(unresolved),
        "linked_block_polygons": len(feats),
        "block_in_district_consistency": dict(Counter(c["result"] for c in consistency))}
    summary = {"generated_utc": utcnow(), "totals": totals, "m6_keys_not_covered": m6_missing[:50],
               "coverage": coverage}
    audit.mkdir(parents=True, exist_ok=True)
    (audit / "m7_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return summary


def publisher_of(url: str | None) -> str:
    if not url:
        return ""
    if "lgdirectory" in url:
        return "Local Government Directory (MoPR / NIC)"
    if "mapservice.gov.in" in url:
        return "NIC Bharat Maps"
    if "letsencrypt" in url:
        return "Let's Encrypt (ISRG)"
    return ""
