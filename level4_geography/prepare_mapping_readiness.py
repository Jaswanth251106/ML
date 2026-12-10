"""M6/M7 correction tasks B-D: corrected India-WRIS crosswalk, unit-series compatibility, historical geometry review,
mapping confidence, assessment-unit mapping readiness, geometry candidates, M8 feature schema (schema only).

Offline and read-only on every input; nothing is downloaded, no environmental observation is read or mapped, no
feature is calculated. Run after level4_labels/correct_labels.py, the M7 build on the corrected labels, and
level4_geography/validate_geometry.py (in .venv_geo):

  .venv\\Scripts\\python.exe -B level4_geography\\prepare_mapping_readiness.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from level4_geography.src.geographic_matcher import norm  # noqa: E402
from level4_geography.src.wris_crosswalk_review import review  # noqa: E402
from level4_labels.src.label_normalizer import normalize_name  # noqa: E402

CAT = ("CERTIFIED_IDENTITY_AND_GEOMETRY", "CERTIFIED_IDENTITY_NO_GEOMETRY", "HISTORICAL_GEOMETRY_REVIEW",
       "CANDIDATE_ONLY", "UNRESOLVED")


def rd(p: Path) -> list[dict]:
    with p.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def wr(p: Path, rows: list[dict], cols: list[str] | None = None) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    cols = cols or (list(rows[0].keys()) if rows else ["none"])
    with p.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def series_level(units: list[dict]) -> tuple[str, str]:
    eq = Counter(u["unit_equivalence"] for u in units)
    types = Counter(u["unit_type_as_published"] for u in units)
    if types.get("FIRKA"):
        return "FIRKA", f"unit type FIRKA printed on {types['FIRKA']} of {len(units)} rows"
    if any(k.startswith("SUB_TALUK") for k in eq):
        return "SUB_TALUK", "unit count about 4x the LGD taluk count of the districts (type not printed)"
    if any(k.startswith("TALUK") for k in eq):
        return "TALUK", "unit count equals the LGD taluk count in most districts; names equal LGD taluks (type not printed)"
    if any(k.startswith("BLOCK_VERIFIED") for k in eq) or types.get("BLOCK"):
        return "BLOCK", "the source defines its units as blocks / prints type BLOCK"
    if any(k.startswith("BLOCK_PROBABLE") for k in eq):
        return "BLOCK_PROBABLE", "units share district and name with block units of the state report (type not printed)"
    return "UNKNOWN", "no level evidence"


def series_compatibility(units: list[dict]) -> tuple[list[dict], list[dict]]:
    by = defaultdict(list)
    for u in units:
        by[(u["state"], u["unit_series"])].append(u)
    pairs, links = [], []
    for state in sorted({s for s, _ in by}):
        ss = sorted(k for k in by if k[0] == state)
        for i, a in enumerate(ss):
            for b in ss[i + 1:]:
                ua, ub = by[a], by[b]
                ka = {(u["district_key"], u["unit_key"]): u for u in ua}
                kb = {(u["district_key"], u["unit_key"]): u for u in ub}
                shared = set(ka) & set(kb)
                jac = len(shared) / max(1, len(set(ka) | set(kb)))
                la, ea = series_level(ua)
                lb, eb = series_level(ub)
                same_level = la == lb or {la, lb} == {"BLOCK", "BLOCK_PROBABLE"}
                if same_level and jac >= 0.8:
                    comp = "COMPATIBLE_SAME_UNIT_SYSTEM"
                elif same_level and jac >= 0.5:
                    comp = "PARTIALLY_COMPATIBLE_EXACT_KEY_UNITS_ONLY"
                else:
                    comp = "INCOMPATIBLE_DIFFERENT_UNIT_SYSTEM"
                pairs.append({"state": state, "series_a": a[1], "series_b": b[1], "unit_level_a": la,
                              "unit_level_evidence_a": ea, "unit_level_b": lb, "unit_level_evidence_b": eb,
                              "units_a": len(ka), "units_b": len(kb), "shared_district_and_unit_keys": len(shared),
                              "jaccard": round(jac, 4), "compatibility": comp,
                              "label_transfer": "NOT_ALLOWED: labels stay with the series and year that published them",
                              "allowed_use": ("cross-check of the same unit (exact district and unit key) between "
                                              "sources" if comp != "INCOMPATIBLE_DIFFERENT_UNIT_SYSTEM" else
                                              "none: units are different areas even where names coincide")})
                for k in sorted(shared):
                    links.append({"state": state, "unit_ref_id_a": ka[k]["unit_ref_id"], "series_a": a[1],
                                  "unit_ref_id_b": kb[k]["unit_ref_id"], "series_b": b[1], "district_key": k[0],
                                  "unit_key": k[1],
                                  "relation": ("SAME_UNIT_EXACT_KEY_COMPATIBLE_SERIES" if comp !=
                                               "INCOMPATIBLE_DIFFERENT_UNIT_SYSTEM" else
                                               "SAME_NAME_DIFFERENT_UNIT_SYSTEM_NOT_THE_SAME_AREA"),
                                  "label_transfer": "NOT_ALLOWED"})
    return pairs, links


def main() -> int:
    cfg = json.loads((ROOT / "config/geography_four_state_config.json").read_text(encoding="utf-8"))
    geo = ROOT / cfg["storage"]["processed_dir"]
    cross = geo / "crosswalks"
    audit = ROOT / "data/audit/m7"
    labels_dir = ROOT / "data/processed/groundwater_labels"
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # --- B: India-WRIS crosswalk
    wris, wris_summary = review(ROOT, cfg)
    wris_by_lgd = defaultdict(list)
    for r in wris:
        if r["corrected_match_status"] == "CERTIFIED":
            wris_by_lgd[r["corrected_lgd_district_code"]].append(r["india_wris_district_id"])

    # --- A: unit-series compatibility
    units = rd(cross / "official_assessment_units.csv")
    uby = {u["unit_ref_id"]: u for u in units}
    pairs, links = series_compatibility(units)
    wr(labels_dir / "unit_series_compatibility.csv", pairs)
    wr(labels_dir / "unit_series_links.csv", links)

    # --- C: geometry validity, historical review, confidence
    gv = {r["lgd_code"]: r for r in rd(audit / "geometry_validity_report.csv") if r["layer_id"] == "BM_BLOCK_2017"}
    contain = {r["child_lgd"]: r for r in rd(audit / "geometry_containment.csv") if r["child_layer"] == "BM_BLOCK_2017"}
    lgd_blocks = rd(cross / "lgd_blocks.csv")
    blk = {b["lgd_block_code"]: b for b in lgd_blocks}
    no_poly_by_district = defaultdict(list)
    for b in lgd_blocks:
        if b["polygon_bm_block_2017"] != "YES":
            no_poly_by_district[b["lgd_district_code"]].append(b["block_name"])

    def temporal(code: str) -> tuple[str, list[str]]:
        b = blk.get(code)
        if not b or b["polygon_bm_block_2017"] != "YES":
            return "NO_GEOMETRY", ["no 2017 polygon for this LGD block"]
        notes = ["geometry vintage LGD 2017; assessments 2020-2025; no official boundary for the assessment year"]
        risk = "LOW"
        if normalize_name(b["bm_2017_block_name"]) != normalize_name(b["block_name"]) and \
                norm(b["bm_2017_block_name"]).replace(" ", "") != norm(b["block_name"]).replace(" ", ""):
            risk = "MEDIUM"
            notes.append(f"renamed after 2017 under the same LGD block code ({b['bm_2017_block_name']!r} -> "
                         f"{b['block_name']!r}); a rename does not show a boundary change, but none is verified")
        if b["bm_2017_district_lgd"] and b["bm_2017_district_lgd"] != b["lgd_district_code"]:
            risk = "MEDIUM" if risk == "LOW" else risk
            notes.append(f"parent district changed after 2017 (2017 district {b['bm_2017_district_lgd']} -> current "
                         f"{b['lgd_district_code']})")
        new = no_poly_by_district.get(b["lgd_district_code"])
        if new:
            risk = "MEDIUM" if risk == "LOW" else risk
            notes.append(f"current district has {len(new)} LGD block(s) without a 2017 polygon ({', '.join(new[:5])}"
                         f"{'...' if len(new) > 5 else ''}): blocks created after 2017 may have been carved from this one")
        c = contain.get(code)
        if c and c["result"] not in ("WITHIN",):
            risk = "MEDIUM" if risk == "LOW" else risk
            notes.append(f"2017 block polygon {c['result']} the current polygon of its 2017 district ({c['share_inside_pct']} % inside)")
        return risk, notes

    # distinct published units that share one normalized key (TN-2024 'TRICHY NORTH' serial 919 and 'TRICHY-NORTH'
    # serial 921): M7 keys units by the normalized name, so such a reference conflates two official units
    versions_rows = rd(cross / "assessment_unit_versions.csv")
    per_doc = Counter((v["unit_ref_id"], v["source_doc_id"], v["assessment_year"]) for v in versions_rows)
    conflated = defaultdict(set)
    for v in versions_rows:
        if per_doc[(v["unit_ref_id"], v["source_doc_id"], v["assessment_year"])] > 1:
            conflated[v["unit_ref_id"]].add(f"{v['unit_name_as_published']!r} ({v['label_record_id']})")
    lab_dup = {r["record_id"]: r["duplicate_status"] for r in rd(labels_dir / "official_labels_corrected.csv")}
    for uid in list(conflated):                       # same-document duplicate rows are not distinct units
        if sum(1 for x in conflated[uid] if "DUPLICATE_OF" not in lab_dup.get(x.split("(")[-1].rstrip(")"), "")) < 2:
            del conflated[uid]
    hist, conf, cands = [], [], []
    for u in units:
        code = u["official_unit_id"] if u["official_unit_id_type"] == "LGD_BLOCK" else ""
        has_geom = u["boundary_source"] == "BM_BLOCK_2017" and code in gv
        if u["match_status"] == "EXACT":
            identity = "UNIT_ID_CERTIFIED"
        elif u["match_status"] == "PARENT_VERIFIED_NO_UNIT_ID":
            identity = "PARENT_CERTIFIED_UNIT_AS_PUBLISHED"
        elif u["match_status"] == "PROBABLE_CANDIDATE":
            identity = "CANDIDATE"
        else:
            identity = "UNRESOLVED"
        if u["unit_ref_id"] in conflated:
            identity = "UNRESOLVED_CONFLATED"
        risk, notes = temporal(code) if has_geom else ("NO_GEOMETRY", [])
        validity = ""
        if has_geom:
            g = gv[code]
            validity = ("VALID" if g["is_valid"] == "YES" else f"INVALID_IN_SOURCE_REPAIRED_COPY({g['validity_reason']})")
            equivalence_verified = u["unit_equivalence"].startswith("BLOCK_VERIFIED")
            geom_cert = ("GEOMETRY_CERTIFIED_NO_CHANGE_EVIDENCE_2017_VINTAGE" if equivalence_verified and risk == "LOW"
                         else "GEOMETRY_NEEDS_REVIEW")
            hist.append({"unit_ref_id": u["unit_ref_id"], "state": u["state"], "unit_series": u["unit_series"],
                         "assessment_years": u["assessment_years"], "district_as_published": u["district_as_published"],
                         "unit_name_as_published": u["unit_name_as_published"], "lgd_block_code": code,
                         "lgd_block_name_current": blk[code]["block_name"] if code in blk else "",
                         "geometry_source": "BM_BLOCK_2017", "geometry_source_year": "2017",
                         "unit_equivalence": u["unit_equivalence"], "geometry_validity": validity,
                         "temporal_risk": risk, "risk_evidence": " | ".join(notes),
                         "use_rule": ("may be used for spatial alignment with the 2017-vintage caveat" if risk == "LOW"
                                      else "do not use as current geometry without review")})
        else:
            geom_cert = "NO_GEOMETRY"
        if identity == "UNIT_ID_CERTIFIED" and has_geom:
            category = ("CERTIFIED_IDENTITY_AND_GEOMETRY" if geom_cert.startswith("GEOMETRY_CERTIFIED")
                        else "HISTORICAL_GEOMETRY_REVIEW")
        elif identity in ("UNIT_ID_CERTIFIED", "PARENT_CERTIFIED_UNIT_AS_PUBLISHED"):
            category = "CERTIFIED_IDENTITY_NO_GEOMETRY"
        elif identity == "CANDIDATE":
            category = "CANDIDATE_ONLY"
        else:
            category = "UNRESOLVED"
        if u["unit_ref_id"] in conflated:
            category = "UNRESOLVED"
        reason = ""
        if category == "HISTORICAL_GEOMETRY_REVIEW":
            reason = ("block equivalence of the assessment unit only probable (unit type not printed in this series)"
                      if not u["unit_equivalence"].startswith("BLOCK_VERIFIED") else "") + (
                "; " if not u["unit_equivalence"].startswith("BLOCK_VERIFIED") and risk != "LOW" else "") + (
                f"temporal risk {risk}: " + " | ".join(notes[1:]) if risk != "LOW" else "")
        elif category == "CERTIFIED_IDENTITY_NO_GEOMETRY":
            reason = {"NOT_AVAILABLE_NO_OFFICIAL_FIRKA_POLYGONS_REACHED": "firka: no official firka polygon reachable",
                      "NOT_AVAILABLE_NO_PUBLIC_SUBDISTRICT_POLYGONS": "taluk (LGD sub-district): no public official taluk polygon",
                      "NOT_AVAILABLE_NO_UNIT_IDENTIFIER": "urban or non-block unit: no administrative polygon"}.get(
                u["boundary_availability"], u["boundary_availability"])
        elif category in ("CANDIDATE_ONLY", "UNRESOLVED"):
            reason = u["unresolved_reason"] or u["unit_match_evidence"]
        if u["unit_ref_id"] in conflated:
            reason = ("CONFLATED_DISTINCT_PUBLISHED_UNITS: the source prints distinct units whose names differ only "
                      "in punctuation and the M7 reference merges them: " + "; ".join(sorted(conflated[u["unit_ref_id"]])))
        conf.append({"unit_ref_id": u["unit_ref_id"], "state": u["state"], "source_family": u["source_family"],
                     "unit_series": u["unit_series"], "assessment_years": u["assessment_years"],
                     "district_as_published": u["district_as_published"], "lgd_district_code": u["lgd_district_code"],
                     "parent_district_status": u["parent_district_status"],
                     "unit_name_as_published": u["unit_name_as_published"],
                     "unit_type_as_published": u["unit_type_as_published"], "unit_equivalence": u["unit_equivalence"],
                     "official_unit_id": u["official_unit_id"], "official_unit_id_type": u["official_unit_id_type"],
                     "identity_certainty": identity, "geometry_certainty": geom_cert, "geometry_validity": validity,
                     "temporal_risk": risk, "mapping_confidence": category, "reason": reason})
        if u["match_status"] == "PROBABLE_CANDIDATE":
            for c in (u["candidate_unit_ids"] or "").split():
                b = blk.get(c)
                if b:
                    cands.append({"unit_ref_id": u["unit_ref_id"], "state": u["state"], "unit_series": u["unit_series"],
                                  "district_as_published": u["district_as_published"],
                                  "unit_name_as_published": u["unit_name_as_published"], "candidate_lgd_block_code": c,
                                  "candidate_block_name": b["block_name"], "candidate_district": b["district_name"],
                                  "candidate_polygon": "BM_BLOCK_2017" if b["polygon_bm_block_2017"] == "YES" else "NONE",
                                  "candidate_polygon_validity": (("VALID" if gv[c]["is_valid"] == "YES" else "INVALID_REPAIRED_COPY")
                                                                 if c in gv else ""),
                                  "candidate_evidence": u["unit_match_evidence"],
                                  "status": "CANDIDATE_NOT_FOR_USE: certification needs an official id, crosswalk or "
                                            "alternate name"})
    wr(audit / "historical_geometry_review.csv", hist)
    wr(audit / "mapping_confidence_report.csv", conf)
    wr(geo / "mapping_readiness" / "geometry_candidates.csv", cands, list(cands[0].keys()) if cands else ["none"])
    cby = {c["unit_ref_id"]: c for c in conf}

    # --- D: per label record readiness
    versions = {v["label_record_id"]: v["unit_ref_id"] for v in versions_rows}
    labels = rd(ROOT / "data/processed/groundwater_labels/official_labels_corrected.csv")
    review_res = {r["record_id"]: r for r in rd(ROOT / "data/audit/m6/label_review_results.csv")}
    corrected_ids = {r["record_id"] for r in rd(ROOT / "data/audit/m6/label_corrections.csv")
                     if r["correction_type"] != "NORMALIZED_NAME_FILLED" and r["applied"] == "YES"}
    lgd_d = {r["lgd_district_code"]: r for r in rd(cross / "lgd_districts.csv")}
    conflict_primaries = {lab["duplicate_status"].split()[1] for lab in labels
                          if "CATEGORY_CONFLICT" in lab["duplicate_status"]}
    ready = []
    for lab in labels:
        uid = versions.get(lab["record_id"], "")
        u, c = uby.get(uid, {}), cby.get(uid, {})
        fam = u.get("source_family", "")
        printed = lambda x: " ".join((x or "").upper().split())          # case and spacing folded, punctuation kept
        stable = "MR-" + hashlib.sha1("|".join([lab["state"], u.get("unit_series", ""), lab["assessment_year"],
                                                lab["source_doc_id"], printed(lab["district"]),
                                                printed(lab["assessment_unit_name"])]).encode()
                                      ).hexdigest()[:14].upper()
        rv = review_res.get(lab["record_id"])
        if lab["duplicate_status"] != "PRIMARY":
            overall, why = "NOT_USED_DUPLICATE", lab["duplicate_status"]
        elif not uid:
            overall, why = "UNRESOLVED", "label record not linked to a unit reference"
        elif rv and rv["review_result"] not in ("CONFIRMED_PRINTED_SOE_ROUNDED",
                                                 "CONFIRMED_OFFICIAL_CATEGORY_DIFFERS_FROM_SOE_BAND",
                                                 "CONFIRMED_SALINE_UNIT_RESOURCE_NOT_ASSESSED"):
            overall, why = "LABEL_REVIEW_REQUIRED", f"{rv['review_result']}: {rv['reason'][:200]}"
        elif lab["record_id"] in conflict_primaries:
            overall, why = "LABEL_REVIEW_REQUIRED", ("the same document prints this unit twice with different "
                                                     "categories (duplicate row flagged CATEGORY_CONFLICT)")
        else:
            overall, why = c.get("mapping_confidence", "UNRESOLVED"), c.get("reason", "")
        dcode = u.get("lgd_district_code", "")
        ready.append({
            "mapping_record_id": stable, "label_record_id": lab["record_id"], "unit_ref_id": uid,
            "state": lab["state"], "district_as_published": lab["district"],
            "district_normalized": lab["district_normalized"], "official_district_id_lgd": dcode,
            "official_district_name_lgd": lgd_d.get(dcode, {}).get("district_name", ""),
            "india_wris_district_ids_certified": " ".join(wris_by_lgd.get(dcode, [])),
            "assessment_unit_name": lab["assessment_unit_name"],
            "assessment_unit_name_normalized": lab["assessment_unit_name_normalized"],
            "official_unit_id": u.get("official_unit_id", ""), "official_unit_id_type": u.get("official_unit_id_type", ""),
            "unit_type_published": lab["assessment_unit_type"] or "not stated",
            "unit_level_inferred": u.get("unit_equivalence", ""), "unit_level_evidence": u.get("unit_level_evidence", ""),
            "assessment_year": lab["assessment_year"], "source_family": fam, "unit_series": u.get("unit_series", ""),
            "official_category": lab["official_category"], "category_original": lab["category_original"],
            "label_source_reference": f"{lab['source_doc_id']} {lab['source_page_or_table']}",
            "label_corrected_in_m6_correction": "YES" if lab["record_id"] in corrected_ids else "NO",
            "label_review_result": rv["review_result"] if rv else "",
            "verified_parent_status": u.get("parent_district_status", ""),
            "geometry_identity": (f"LGD block {u.get('official_unit_id')}" if c.get("geometry_certainty", "NO_GEOMETRY")
                                  != "NO_GEOMETRY" else ""),
            "geometry_source": u.get("boundary_source", ""), "geometry_source_year": "2017" if u.get("boundary_source") else "",
            "geometry_validity": c.get("geometry_validity", ""), "identity_status": c.get("identity_certainty", ""),
            "geometry_status": c.get("geometry_certainty", ""),
            "historical_compatibility": c.get("temporal_risk", ""), "overall_status": overall,
            "exact_unresolved_reason": "" if overall == "CERTIFIED_IDENTITY_AND_GEOMETRY" else why})
    wr(geo / "mapping_readiness" / "assessment_unit_mapping_readiness.csv", ready)

    # --- readiness summaries
    prim = [r for r in ready if r["overall_status"] != "NOT_USED_DUPLICATE"]
    per_state = {}
    for s in sorted({r["state"] for r in ready}):
        rs = [r for r in ready if r["state"] == s]
        ps = [r for r in rs if r["overall_status"] != "NOT_USED_DUPLICATE"]
        us = [c for c in conf if c["state"] == s]
        per_state[s] = {
            "label_records": len(rs), "primary_label_records": len(ps),
            "label_records_corrected": sum(r["label_corrected_in_m6_correction"] == "YES" for r in rs),
            "label_records_still_needing_review": sum(r["overall_status"] == "LABEL_REVIEW_REQUIRED" for r in ps),
            "unit_references": len(us),
            "units_certified_identity": sum(c["identity_certainty"] in ("UNIT_ID_CERTIFIED",
                                                                        "PARENT_CERTIFIED_UNIT_AS_PUBLISHED") for c in us),
            "units_certified_unit_id": sum(c["identity_certainty"] == "UNIT_ID_CERTIFIED" for c in us),
            "units_with_validated_polygon": sum(c["geometry_validity"] != "" for c in us),
            "units_historical_geometry_review": sum(c["mapping_confidence"] == "HISTORICAL_GEOMETRY_REVIEW" for c in us),
            "units_geometry_unavailable": sum(c["geometry_certainty"] == "NO_GEOMETRY" for c in us),
            "units_candidate_only": sum(c["mapping_confidence"] == "CANDIDATE_ONLY" for c in us),
            "units_unresolved": sum(c["mapping_confidence"] == "UNRESOLVED" for c in us),
            "units_ready_for_exact_spatial_alignment": sum(c["mapping_confidence"] == "CERTIFIED_IDENTITY_AND_GEOMETRY"
                                                           for c in us),
            "label_records_by_overall_status": dict(Counter(r["overall_status"] for r in ps)),
            "label_records_district_alignment_ready": sum(bool(r["official_district_id_lgd"]) and
                                                          r["verified_parent_status"].startswith("VERIFIED") and
                                                          r["overall_status"] != "LABEL_REVIEW_REQUIRED" for r in ps),
            "label_records_unit_alignment_ready": sum(r["overall_status"] == "CERTIFIED_IDENTITY_AND_GEOMETRY" for r in ps),
        }
    tn = [c for c in conf if c["state"] == "Tamil Nadu"]
    summary = {
        "generated_utc": now,
        "label_version": "M6-corrected-2026-12-04",
        "inputs": {"labels": "data/processed/groundwater_labels/official_labels_corrected.csv",
                   "unit_references": "data/processed/geography/crosswalks/official_assessment_units.csv",
                   "geometry_validation": "data/audit/m7/geometry_validation_summary.json"},
        "india_wris_crosswalk": wris_summary,
        "series_compatibility": dict(Counter(p["compatibility"] for p in pairs)),
        "unit_series_links": dict(Counter(l["relation"] for l in links)),
        "mapping_confidence_units": dict(Counter(c["mapping_confidence"] for c in conf)),
        "historical_geometry_temporal_risk": dict(Counter(h["temporal_risk"] for h in hist)),
        "geometry_candidates": len(cands),
        "label_records_overall_status": dict(Counter(r["overall_status"] for r in ready)),
        "per_state": per_state,
        "alignment_readiness": {
            "district_level_alignment": {
                "status": "READY_FOR_CERTIFIED_DISTRICTS",
                "label_records_ready": sum(v["label_records_district_alignment_ready"] for v in per_state.values()),
                "primary_label_records": len(prim),
                "note": "parent district verified to an LGD code with a current Bharat Maps district polygon (164/164 "
                        "valid); district boundaries are current-service vintage (year_stat per feature)"},
            "unit_level_alignment": {
                "status": "PARTIAL",
                "label_records_ready": sum(v["label_records_unit_alignment_ready"] for v in per_state.values()),
                "note": "only CERTIFIED_IDENTITY_AND_GEOMETRY units (source-defined blocks, valid 2017 polygon, no "
                        "evidence of change); Tamil Nadu has no unit polygons"},
            "groundwater_station_spatial_matching": {
                "status": "SPEC_READY_DATA_PENDING",
                "note": "station coordinates come from the running Level 1 collector, which was not read; matching "
                        "uses point-in-polygon on CERTIFIED_IDENTITY_AND_GEOMETRY units and district polygons, plus the "
                        "certified India-WRIS district ids (GWATERLVL) for district-coded stations"},
            "rainfall_station_spatial_matching": {
                "status": "NOT_READY_DATA_NOT_COLLECTED",
                "note": "rainfall collection not approved/started; rainfall district ids may differ from GWATERLVL ids "
                        "and need their own crosswalk"},
            "district_level_et_joins": {
                "status": "NOT_READY_DATA_NOT_COLLECTED",
                "note": "ET collection not approved/started; the ET dataset's district registry must be crosswalked "
                        "to LGD like the GWATERLVL list (188/194 certified there)"},
        },
        "tamil_nadu": {
            "unit_references": len(tn),
            "firka_units_parent_certified_no_geometry": sum(c["unit_type_as_published"] == "FIRKA" for c in tn),
            "polygons": 0,
            "note": "non-spatial reference only: data/processed/geography/mapping_readiness/tamil_nadu_unit_reference.csv"},
    }
    (audit / "final_mapping_readiness_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

    # --- Tamil Nadu non-spatial reference
    tn_rows = []
    sub = {}
    for p in rd(cross / "lgd_subdistricts.csv"):
        if p["state"] == "Tamil Nadu":
            sub[(p["lgd_district_code"], norm(p["subdistrict_name"]))] = p
    for u in units:
        if u["state"] != "Tamil Nadu":
            continue
        tal = sub.get((u["lgd_district_code"], norm(u["unit_name_as_published"])))
        lvl, ev = series_level([x for x in units if x["unit_series"] == u["unit_series"] and x["state"] == "Tamil Nadu"])
        tn_rows.append({"unit_ref_id": u["unit_ref_id"], "unit_series": u["unit_series"],
                        "assessment_years": u["assessment_years"], "source_doc_ids": u["source_doc_ids"],
                        "district_as_published": u["district_as_published"], "lgd_district_code": u["lgd_district_code"],
                        "parent_district_status": u["parent_district_status"],
                        "unit_name_as_published": u["unit_name_as_published"],
                        "unit_type_as_published": u["unit_type_as_published"], "series_unit_level": lvl,
                        "series_level_evidence": ev,
                        "lgd_taluk_code_if_taluk_series": (tal["lgd_subdistrict_code"] if tal and lvl == "TALUK" else ""),
                        "same_name_lgd_taluk_note": (f"name equals LGD taluk {tal['lgd_subdistrict_code']} "
                                                     f"{tal['subdistrict_name']!r}; a firka named after its taluk "
                                                     "town is NOT the taluk" if tal and lvl != "TALUK" else ""),
                        "parent_taluk": "UNKNOWN (no official firka-to-taluk list reached)" if lvl == "FIRKA" else "",
                        "alternate_names": u["historical_name_variants"], "polygon": "NONE",
                        "evidence": u["unit_level_evidence"] or u["parent_district_evidence"]})
    wr(geo / "mapping_readiness" / "tamil_nadu_unit_reference.csv", tn_rows)
    print(json.dumps({k: summary[k] for k in ("india_wris_crosswalk", "series_compatibility", "unit_series_links",
                                              "mapping_confidence_units", "historical_geometry_temporal_risk",
                                              "geometry_candidates", "label_records_overall_status")}, indent=1))
    print(json.dumps(per_state, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
