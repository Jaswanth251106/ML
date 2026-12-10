"""Administrative changes, unresolved geography and mapping readiness, derived only from the stored evidence."""
from __future__ import annotations

from collections import Counter, defaultdict


def administrative_changes(cfg, lgd, state_codes, district_refs, layer_ids, units, labels, series,
                           layer_share: dict) -> list[dict]:
    out = []

    def add(state, level, change, code, name, evidence, source, years=""):
        out.append({"state": state, "entity_level": level, "change_type": change, "official_code": code,
                    "name": name, "evidence": evidence, "evidence_source": source, "applicable_years": years})

    for s in cfg["states"]:
        state, sc = s["name"], state_codes[s["name"]]
        ref = district_refs[state]
        for code, e in sorted(ref.entities.items()):
            c11 = e["extra"]["census2011"]
            if not c11 or set(c11) == {"0"}:
                add(state, "DISTRICT", "CREATED_AFTER_CENSUS_2011", code, e["name"],
                    f"LGD census2011Code is {c11!r}: no 2011 census district", "LGD districtList")
            for lid in ("BM_DISTRICT_2017", "BM_DISTRICT_CURRENT"):
                if layer_share.get((lid, state), 0) >= 0.5 and code not in layer_ids[lid].get(state, {}):
                    add(state, "DISTRICT", f"NO_POLYGON_IN_{lid}", code, e["name"],
                        f"LGD district code absent from the {lid} boundary layer (district newer than the layer, "
                        "or recoded)", f"Bharat Maps {lid}")
            others = sorted(a for a, srcs in e["alts"].items() if a != e["name"] and "primary" not in srcs)
            if others:
                add(state, "DISTRICT", "NAME_DIFFERS_BETWEEN_OFFICIAL_SOURCES", code, e["name"],
                    "same LGD code spelled " + " | ".join(others) + " in boundary layers (rename or spelling; not "
                    "distinguished)", "LGD + Bharat Maps")
        for lid in ("BM_DISTRICT_2017", "BM_DISTRICT_CURRENT"):
            if layer_share.get((lid, state), 0) < 0.5:
                add(state, "DISTRICT", f"LAYER_WITHOUT_LGD_CODES_{lid}", "", "",
                    f"only {layer_share.get((lid, state), 0):.0%} of the {lid} features for this state carry an LGD "
                    "district code in the source; the layer cannot be linked to LGD by identifier and is not used "
                    "for district presence or absence", f"Bharat Maps {lid}")
            for code, f in sorted(layer_ids[lid].get(state, {}).items(), key=lambda kv: str(kv[0])):
                if code not in ref.entities:
                    add(state, "DISTRICT", "BOUNDARY_DISTRICT_NOT_IN_CURRENT_LGD", code, f.get("name", ""),
                        f"{lid} feature carries LGD code {code!r} that the current LGD district list does not contain",
                        f"Bharat Maps {lid}")
        for dc, subs in sorted(lgd["subdistricts"].items()):
            if dc not in ref.entities:
                continue
            for x in subs or []:
                c11 = (x.get("census2011Code") or "").strip()
                if not c11 or set(c11) == {"0"}:
                    add(state, "SUBDISTRICT", "CREATED_AFTER_CENSUS_2011", x["subdistrictCode"],
                        x["subdistrictNameEnglish"].strip(), f"LGD census2011Code {c11!r}; district {ref.entities[dc]['name']}",
                        "LGD subdistrictList")
        blocks_2017 = layer_ids["BM_BLOCK_2017"].get(state, {})
        for dc, bl in sorted(lgd["blocks"].items()):
            if dc not in ref.entities:
                continue
            for x in bl or []:
                if x["blockCode"] not in blocks_2017:
                    add(state, "BLOCK", "NO_POLYGON_IN_BM_BLOCK_2017", x["blockCode"], x["blockNameEnglish"].strip(),
                        f"current LGD block of {ref.entities[dc]['name']} absent from the LGD-2017 block layer "
                        "(created or recoded after 2017)", "LGD blockList + Bharat Maps BM_BLOCK_2017")

    # label-side: district sets and unit sets across assessment years
    dsets, usets = defaultdict(set), defaultdict(set)
    for r in labels:
        if r["duplicate_status"] == "PRIMARY":
            fam = "CGWB_NATIONAL_LIST" if r["source_doc_id"].startswith("CGWB-BLOCK-") else "STATE_GWRA_REPORT"
            key = (r["state"], fam, int(r["assessment_year"]))
            dsets[key].add(r["m7_district_key"])
            usets[key].add((r["m7_district_key"], r["m7_unit_key"]))
    by_sf = defaultdict(list)
    for (s, f, y) in dsets:
        by_sf[(s, f)].append(y)
    for (s, f), years in sorted(by_sf.items()):
        years.sort()
        for a, b in zip(years, years[1:]):
            new_d, gone_d = dsets[(s, f, b)] - dsets[(s, f, a)], dsets[(s, f, a)] - dsets[(s, f, b)]
            if new_d or gone_d:
                add(s, "DISTRICT", "LABEL_DISTRICT_SET_CHANGED", "", "",
                    f"{f}: districts printed in {b} but not {a}: {sorted(new_d)}; in {a} but not {b}: {sorted(gone_d)}",
                    f"M6 labels ({f})", f"{a}->{b}")
            sa, sb = series[(s, f, a)], series[(s, f, b)]
            ua, ub = usets[(s, f, a)], usets[(s, f, b)]
            if sa != sb:
                add(s, "ASSESSMENT_UNIT", "ASSESSMENT_UNIT_SYSTEM_CHANGED", "", "",
                    f"{f}: {len(ua)} units in {a} vs {len(ub)} in {b}; {len(ua & ub)} keys shared; treated as "
                    f"different unit series ({sa} / {sb}); not merged", f"M6 labels ({f})", f"{a}->{b}")
            elif ua != ub:
                add(s, "ASSESSMENT_UNIT", "ASSESSMENT_UNITS_ADDED_OR_REMOVED", "", "",
                    f"{f}: added {len(ub - ua)} {sorted(ub - ua)[:8]}; removed {len(ua - ub)} {sorted(ua - ub)[:8]} "
                    "(printed district|unit keys; renames appear as one removal plus one addition)",
                    f"M6 labels ({f})", f"{a}->{b}")
    for u in units:
        for fl in (u["flags"] or "").split(";"):
            if fl.startswith("BLOCK_POLYGON_2017_DISTRICT_") or fl == "PARENT_DISTRICT_DIFFERS_FROM_CURRENT_LGD":
                add(u["state"], "ASSESSMENT_UNIT", "PARENT_DISTRICT_DIFFERS_BETWEEN_SOURCES", u["official_unit_id"],
                    u["unit_name_as_published"], f"{fl}; printed district {u['district_as_published']}",
                    "M6 labels + LGD + Bharat Maps", u["assessment_years"])
    return out


def unresolved_rows(units, wris_xw, sources_checked) -> list[dict]:
    out = []
    for w in wris_xw:
        if w.get("review_status") != "ACCEPTED_BY_RULE":
            out.append({"kind": "INDIA_WRIS_DISTRICT", "state": w["state"], "district": w.get("india_wris_district_name", ""),
                        "unit_name": "", "unit_type": "", "assessment_years": "", "unit_ref_id": "",
                        "match_status": w.get("match_status"), "stable_identifier_available": "India-WRIS id "
                        + str(w.get("india_wris_district_id", "")), "official_parent_established": "n/a",
                        "polygon_missing": "n/a", "reason": w.get("match_evidence", ""),
                        "candidates": w.get("candidate_lgd_names", ""), "sources_checked": "LGD districtList; Bharat Maps district layers",
                        "possible_resolution": "manual check against LGD district history / India-WRIS district master"})
    for u in units:
        if u["match_status"] == "EXACT" and u["boundary_availability"].startswith("AVAILABLE"):
            continue
        reason = u["unresolved_reason"] or ""
        if not u["boundary_availability"].startswith("AVAILABLE"):
            reason = (reason + " / " if reason else "") + "boundary: " + u["boundary_availability"]
        out.append({"kind": "ASSESSMENT_UNIT", "state": u["state"], "district": u["district_as_published"],
                    "unit_name": u["unit_name_as_published"], "unit_type": u["unit_type_as_published"]
                    + (f" (source text: {u['unit_kinds_defined_in_source_text']})" if u["unit_kinds_defined_in_source_text"] != "not found" else ""),
                    "assessment_years": u["assessment_years"], "unit_ref_id": u["unit_ref_id"],
                    "match_status": u["match_status"],
                    "stable_identifier_available": f"{u['official_unit_id_type']} {u['official_unit_id']}" if u["official_unit_id"] else "NO",
                    "official_parent_established": u["parent_district_status"],
                    "polygon_missing": "NO" if u["boundary_availability"].startswith("AVAILABLE") else "YES",
                    "reason": reason, "candidates": u["candidate_unit_ids"],
                    "sources_checked": "M6 labels; LGD blockList/subdistrictList; Bharat Maps BM_BLOCK_2017; "
                                       + "; ".join(s["source"] for s in sources_checked),
                    "possible_resolution": possible_resolution(u)})
    return out


def possible_resolution(u: dict) -> str:
    if u["boundary_availability"].startswith("NOT_AVAILABLE_NO_OFFICIAL_FIRKA"):
        return "TN Revenue Department / TNGIS firka boundaries (requires TNeGA permission); IN-GRES assessment-unit GIS"
    if u["boundary_availability"] == "NOT_AVAILABLE_NO_PUBLIC_SUBDISTRICT_POLYGONS":
        return "Survey of India administrative boundary database (registration) or TNGIS taluk layer (permission)"
    if u["unit_equivalence"].startswith("URBAN"):
        return "IN-GRES assessment-unit GIS or state groundwater department urban-unit maps"
    if u["boundary_availability"] == "NOT_AVAILABLE_BLOCK_CODE_NOT_IN_2017_LAYER":
        return "newer block boundary release (Bharat Maps/SOI) or IN-GRES assessment-unit GIS"
    return "manual check of the printed name against LGD block/sub-district lists and the source document page"


def coverage_rows(cfg, district_refs, wris_xw, units, changes, layer_ids) -> list[dict]:
    rows = []
    for s in cfg["states"]:
        st = s["name"]
        us = [u for u in units if u["state"] == st]
        wx = [w for w in wris_xw if w["state"] == st]
        ch = [c for c in changes if c["state"] == st]
        fam = Counter(u["unit_series"] for u in us)
        n = len(us)

        def pct(k):
            return f"{100 * k / n:.1f}" if n else "0.0"
        geo = sum(u["boundary_availability"].startswith("AVAILABLE") for u in us)
        nonspatial = sum(u["match_status"] in ("EXACT", "PARENT_VERIFIED_NO_UNIT_ID") for u in us)
        manual = sum(u["match_status"] in ("PROBABLE_CANDIDATE", "AMBIGUOUS", "UNRESOLVED") for u in us)
        rows.append({
            "state": st,
            "official_districts_identified_lgd": len(district_refs[st].entities),
            "district_polygons_bm_current": len(layer_ids["BM_DISTRICT_CURRENT"].get(st, {})),
            "district_polygons_bm_2017": len(layer_ids["BM_DISTRICT_2017"].get(st, {})),
            "block_polygons_bm_2017": len(layer_ids["BM_BLOCK_2017"].get(st, {})),
            "india_wris_district_ids": len(wx),
            "india_wris_ids_matched_certified": sum(w.get("review_status") == "ACCEPTED_BY_RULE" for w in wx),
            "india_wris_ids_candidate_review": sum(w.get("review_status") == "MANUAL_REVIEW_REQUIRED" for w in wx),
            "india_wris_ids_unresolved": sum(w.get("review_status") == "UNRESOLVED" for w in wx),
            "assessment_unit_references": n,
            "unit_series": "; ".join(f"{k}: {v}" for k, v in sorted(fam.items())),
            "units_parent_district_verified": sum(u["parent_district_status"].startswith("VERIFIED") for u in us),
            "units_with_official_identifier": sum(bool(u["official_unit_id"]) and u["unit_match_status"] == "MATCHED" for u in us),
            "units_exact": sum(u["match_status"] == "EXACT" for u in us),
            "units_parent_verified_no_unit_id": sum(u["match_status"] == "PARENT_VERIFIED_NO_UNIT_ID" for u in us),
            "units_probable_candidate": sum(u["match_status"] == "PROBABLE_CANDIDATE" for u in us),
            "units_ambiguous": sum(u["match_status"] == "AMBIGUOUS" for u in us),
            "units_unresolved": sum(u["match_status"] == "UNRESOLVED" for u in us),
            "units_with_boundary_geometry": geo,
            "units_with_boundary_equivalence_verified": sum(u["boundary_availability"] == "AVAILABLE_ADMIN_BLOCK_POLYGON" for u in us),
            "units_without_boundary": n - geo,
            "pct_units_usable_geometry": pct(geo),
            "pct_units_verified_nonspatial_crosswalk": pct(nonspatial),
            "pct_units_requiring_manual_evidence": pct(manual),
            "historical_changes_identified": len(ch),
            "historical_changes_by_type": "; ".join(f"{k}: {v}" for k, v in sorted(Counter(c["change_type"] for c in ch).items()))})
    return rows
