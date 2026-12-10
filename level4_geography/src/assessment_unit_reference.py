"""Official assessment-unit references built from the M6 labels (labels are read, never changed).

Units are kept apart by state, source family and unit series:
- source family: CGWB national block-wise list vs. state GWRA report;
- series: consecutive years of one family whose unit sets overlap (Jaccard >= 0.5). This keeps, for example,
  Tamil Nadu's 2020/2022 national list (1,166 units) apart from its 2023-2025 national list (313 units).
A unit row = (state, series, printed district key, printed unit key). The same name in two districts is two units.
Every row links back to the M6 reference key (state|district_key|unit_key).
"""
from __future__ import annotations

import csv
import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

from .geographic_matcher import CERTIFIED_RULES, Reference, loose, norm

NATIONAL_PREFIX = "CGWB-BLOCK-"
UNIT_DEFINITION = re.compile(r"(\d[\d,]*\s*)?assessment\s+units?\s*\(([^)]{3,60})\)|"
                             r"\d+\s*\(\s*\d+\s*blocks?\s*\+\s*\d+\s*urban[^)]*\)|"
                             r"\d+\s+administrative\s+blocks\s+and\s+\d+\s+urban\s+areas", re.I)


def family_of(doc_id: str) -> str:
    return "CGWB_NATIONAL_LIST" if doc_id.startswith(NATIONAL_PREFIX) else "STATE_GWRA_REPORT"


def unit_type_evidence(text_dir: Path, doc_ids: list[str]) -> list[dict]:
    """Sentences in the official documents that state what the assessment units are (first 3 per document)."""
    out = []
    for d in doc_ids:
        n = 0
        for p in sorted((text_dir / d).glob("page_*.txt")):
            for ln in p.read_text(encoding="utf-8").split("\n"):
                if UNIT_DEFINITION.search(ln) and re.search(r"(?i)block|firka|taluk|tehsil|mandal|urban", ln):
                    out.append({"doc_id": d, "page": int(p.stem.split("_")[1]), "text": " ".join(ln.split())[:200]})
                    n += 1
                    if n >= 3:
                        break
            if n >= 3:
                break
    return out


def stated_types(evidence: list[dict]) -> dict:
    """doc_id -> set of unit kinds the document says its assessment units are."""
    kinds = defaultdict(set)
    for e in evidence:
        t = e["text"].lower()
        for k in ("block", "firka", "taluk", "tehsil", "mandal", "urban"):
            if k in t:
                kinds[e["doc_id"]].add(k.upper())
    return kinds


def read_labels(path: Path) -> list[dict]:
    """M6 labels (file unchanged). The M6 CSV leaves district_normalized / assessment_unit_name_normalized empty,
    so the keys are recomputed in memory with M6's own normalize_name: identical to the keys of the M6
    assessment_unit_reference.csv."""
    from level4_labels.src.label_normalizer import normalize_name
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["m7_district_key"] = normalize_name(r["district"]) or ""
        r["m7_unit_key"] = normalize_name(r["assessment_unit_name"]) or ""
    return rows


def series_of(labels: list[dict]) -> dict:
    """(state, family, year) -> series label, by overlap of consecutive years' unit sets."""
    sets = defaultdict(set)
    for r in labels:
        if r["duplicate_status"] == "PRIMARY":
            sets[(r["state"], family_of(r["source_doc_id"]), int(r["assessment_year"]))].add(
                (r["m7_district_key"], r["m7_unit_key"]))
    out = {}
    by_sf = defaultdict(list)
    for (s, f, y) in sets:
        by_sf[(s, f)].append(y)
    for (s, f), years in by_sf.items():
        groups, cur = [], []
        for y in sorted(years):
            if cur:
                a, b = sets[(s, f, cur[-1])], sets[(s, f, y)]
                if len(a & b) / max(1, len(a | b)) < 0.5:
                    groups.append(cur)
                    cur = []
            cur.append(y)
        groups.append(cur)
        for g in groups:
            label = f"{f}[{g[0]}-{g[-1]}]" if len(g) > 1 else f"{f}[{g[0]}]"
            for y in g:
                out[(s, f, y)] = label
    return out


def unit_ref_id(state: str, series: str, dkey: str, ukey: str) -> str:
    return "AU-" + hashlib.sha1(f"{state}|{series}|{dkey}|{ukey}".encode()).hexdigest()[:12].upper()


def overall_status(uid, um: dict, pm: dict, parent_status: str, is_firka: bool, equivalence: str) -> str:
    """EXACT / PARENT_VERIFIED_NO_UNIT_ID / PROBABLE_CANDIDATE / AMBIGUOUS / UNRESOLVED (kept separate, never pooled)."""
    if "AMBIGUOUS" in (um["status"], pm["status"]):
        return "AMBIGUOUS"
    if uid and um["rule"] in CERTIFIED_RULES and parent_status.startswith("VERIFIED"):
        return "EXACT"
    if parent_status.startswith("VERIFIED") and (is_firka or equivalence.startswith("URBAN")):
        return "PARENT_VERIFIED_NO_UNIT_ID"
    if um["status"] == "CANDIDATE" or parent_status == "CANDIDATE":
        return "PROBABLE_CANDIDATE"
    return "UNRESOLVED"


def build_units(labels: list[dict], m6_ref_keys: set, district_refs: dict, lgd: dict, state_codes: dict,
                block_polys: dict, defining: dict) -> tuple[list[dict], list[dict]]:
    """Unit reference rows and per-year version rows."""
    ser = series_of(labels)
    groups = defaultdict(list)
    for r in labels:
        if r["duplicate_status"] != "PRIMARY":
            continue
        fam = family_of(r["source_doc_id"])
        key = (r["state"], ser[(r["state"], fam, int(r["assessment_year"]))], r["m7_district_key"],
               r["m7_unit_key"])
        groups[key].append(r)

    # LGD block / sub-district references per state, parent = LGD district code
    blocks, subdists = {}, {}
    for state, code in state_codes.items():
        b, sd = Reference(), Reference()
        for d in lgd["districts"].get(code, []):
            dc = d["districtCode"]
            for x in lgd["blocks"].get(dc) or []:
                b.add(x["blockCode"], x["blockNameEnglish"].strip(), parent=dc)
            for x in lgd["subdistricts"].get(dc) or []:
                sd.add(x["subdistrictCode"], x["subdistrictNameEnglish"].strip(), parent=dc,
                       extra={"census2011": (x.get("census2011Code") or "").strip()})
        for f in block_polys.get(state, {}).values():               # 2017 layer spelling as official alternate
            if f["block_lgd"] in b.entities:
                b.add_alt(f["block_lgd"], f["block_name"], "Bharat Maps BM_BLOCK_2017.block_name")
        blocks[state], subdists[state] = b, sd

    # state-report unit keys per state (for evidence on national-list rows)
    report_units = defaultdict(set)
    for (s, series, dk, uk) in groups:
        if series.startswith("STATE_GWRA_REPORT"):
            report_units[s].add((dk, uk))
    # Unit level of national-list series in states whose state reports use firkas (Tamil Nadu). Names cannot
    # decide it (taluks are usually named after their headquarters firka), so per-district unit counts are compared
    # with the parent districts' LGD sub-district (taluk) counts after the parent districts are resolved below.
    firka_states = {s for (s, series, dk, uk), recs in groups.items() if series.startswith("STATE_GWRA_REPORT")
                    and any("FIRKA" in defining.get(r["source_doc_id"], set()) for r in recs)}
    lgd_sub_count = {state: Counter() for state in state_codes}
    for state, code in state_codes.items():
        for d in lgd["districts"].get(code, []):
            lgd_sub_count[state][d["districtCode"]] = len(lgd["subdistricts"].get(d["districtCode"]) or [])
    series_level = {}
    for state in firka_states:
        per = defaultdict(Counter)
        for (s, series, dk, uk), recs in groups.items():
            if s == state and series.startswith("CGWB_NATIONAL_LIST") and recs[0]["district"]:
                m = district_refs[s].match(recs[0]["district"])
                if m["status"] == "MATCHED":
                    per[series][m["ids"][0]] += 1
        for series, c in per.items():
            equal = sum(c[d] == lgd_sub_count[state][d] for d in c)
            share = equal / len(c) if c else 0
            total_ratio = sum(c.values()) / max(1, sum(lgd_sub_count[state][d] for d in c))
            if share >= 0.5:
                series_level[(state, series)] = ("TALUK", f"unit count equals the LGD sub-district (taluk) count in "
                                                 f"{equal}/{len(c)} districts")
            elif total_ratio >= 2:
                series_level[(state, series)] = ("SUB_TALUK", f"{sum(c.values())} units in {len(c)} districts = "
                                                 f"{total_ratio:.1f}x their LGD taluks; equal to the taluk count in "
                                                 f"{equal} districts")
            else:
                series_level[(state, series)] = ("UNDETERMINED", f"taluk-count match in {equal}/{len(c)} districts")

    units, versions = [], []
    for (state, series, dk, uk), recs in sorted(groups.items()):
        fam = series.split("[")[0]
        docs = sorted({r["source_doc_id"] for r in recs})
        years = sorted({int(r["assessment_year"]) for r in recs})
        printed_d = sorted({r["district"] for r in recs if r["district"]})
        printed_u = sorted({r["assessment_unit_name"] for r in recs})
        types = sorted({r["assessment_unit_type"] for r in recs if r["assessment_unit_type"]})
        stated = sorted(set().union(*[defining.get(d, set()) for d in docs]))
        rid = unit_ref_id(state, series, dk, uk)
        flags = []

        # parent district: printed district -> LGD district
        dref = district_refs[state]
        pm = dref.match(printed_d[0]) if printed_d else {"status": "UNRESOLVED", "rule": None, "ids": [],
                                                           "evidence": "no district printed"}
        if len(printed_d) > 1:
            alts = {dref.match(x)["ids"][0] if dref.match(x)["status"] == "MATCHED" else None for x in printed_d}
            if len(alts) > 1:
                pm = {"status": "AMBIGUOUS", "rule": None, "ids": [], "evidence": f"printed districts {printed_d} "
                      "resolve to different identifiers"}
        parent = pm["ids"][0] if pm["status"] == "MATCHED" else None
        parent_status = ("VERIFIED" if parent is not None and pm["rule"] in CERTIFIED_RULES
                         else "CANDIDATE" if pm["status"] == "CANDIDATE" else "UNRESOLVED")

        # unit identifier
        firka_stated = "FIRKA" in stated or any(t.upper() == "FIRKA" for t in types)
        level, level_why = series_level.get((state, series), (None, ""))
        firka_by_evidence = not firka_stated and level in ("SUB_TALUK", "UNDETERMINED")
        is_tn_firka = firka_stated or firka_by_evidence
        unit_name = printed_u[0]
        uid = uid_type = uname = ""
        um = {"status": "NOT_ATTEMPTED", "rule": None, "ids": [], "evidence": ""}
        equivalence = ""
        target = None
        if is_tn_firka:
            equivalence = ("FIRKA_STATED_IN_SOURCE_NOT_AN_LGD_ENTITY" if firka_stated else
                           f"{level}_LEVEL_BY_COUNT_EVIDENCE_TYPE_NOT_PRINTED")
            um = {"status": "NO_OFFICIAL_ID_SOURCE", "rule": None, "ids": [],
                  "evidence": "firkas (revenue circles) are not listed in LGD; no official firka identifier source reached"}
            if not firka_stated:
                um["evidence"] = (f"unit type not printed; series-level evidence: {level_why}; sub-taluk units "
                                  "(likely firkas) have no LGD identifier")
        else:
            tn_national = level == "TALUK"
            target = subdists[state] if tn_national else blocks[state]
            tname = "LGD_SUBDISTRICT" if tn_national else "LGD_BLOCK"
            if parent is not None:
                um = target.match(unit_name, parent=parent)
            if um["status"] != "MATCHED":
                sm = target.match(unit_name)                        # whole state
                if (sm["status"] == "MATCHED" and parent is None and pm["status"] == "CANDIDATE"
                        and target.entities[sm["ids"][0]]["parent"] in pm["ids"]):
                    # printed district only similar to an LGD name, but the exact unit name exists (once in the
                    # state) inside that same candidate district: two independent agreements
                    parent = target.entities[sm["ids"][0]]["parent"]
                    parent_status = "VERIFIED_BY_UNIT_CONSISTENCY"
                    pm = {**pm, "evidence": pm["evidence"] + f"; confirmed: unit {unit_name!r} is an exact LGD "
                          f"{tname} name found only in candidate district {dref.entities[parent]['name']} ({parent})"}
                    um = {**sm, "evidence": sm["evidence"] + " (unique in state, inside the candidate parent district)"}
                elif sm["status"] == "MATCHED":
                    um = {"status": "CANDIDATE", "rule": "CANDIDATE_REVIEW", "ids": sm["ids"],
                          "evidence": sm["evidence"] + "; found under another LGD district "
                          f"({target.entities[sm['ids'][0]]['parent']}) than the printed one" + (
                              "" if parent is None else f" ({parent})")}
                    flags.append("PARENT_DISTRICT_DIFFERS_FROM_CURRENT_LGD")
                elif um["status"] == "NOT_ATTEMPTED":
                    um = sm
            if um["status"] == "MATCHED":
                uid, uid_type = um["ids"][0], tname
                uname = target.entities[uid]["name"]
                if tn_national:
                    equivalence = "TALUK_BY_NAME_AND_COUNT_EVIDENCE_TYPE_NOT_PRINTED"
                    um = {**um, "evidence": um["evidence"] + f"; series-level evidence: {level_why}"}
                elif "BLOCK" in stated:
                    equivalence = "BLOCK_VERIFIED_SOURCE_DEFINES_UNITS_AS_BLOCKS"
                elif any(t.upper() == "BLOCK" for t in types):
                    equivalence = "BLOCK_VERIFIED_SOURCE_PRINTS_UNIT_TYPE_BLOCK"
                elif (dk, uk) in report_units[state]:
                    equivalence = "BLOCK_PROBABLE_SAME_UNIT_IN_STATE_REPORT_DEFINED_AS_BLOCKS"
                else:
                    equivalence = "BLOCK_PROBABLE_NAME_AND_DISTRICT_ONLY"
            elif re.search(r"(?i)\burban\b|\bcity\b|\bcorporation\b|\bmunicipal", unit_name) or "URBAN" in [t.upper() for t in types]:
                equivalence = "URBAN_UNIT_NO_ADMINISTRATIVE_BLOCK"

        # boundary
        boundary_src = boundary = version = ""
        poly = block_polys.get(state, {}).get(uid) if uid_type == "LGD_BLOCK" else None
        if poly:
            boundary_src, version = "BM_BLOCK_2017", "LGD 2017 block boundary (Bharat Maps; SOI-derived)"
            boundary = "AVAILABLE_ADMIN_BLOCK_POLYGON" if equivalence.startswith("BLOCK_VERIFIED") else \
                "AVAILABLE_ADMIN_BLOCK_POLYGON_EQUIVALENCE_PROBABLE"
            if poly["dist_lgd"] not in (None, parent):
                flags.append(f"BLOCK_POLYGON_2017_DISTRICT_{poly['dist_lgd']}_DIFFERS_FROM_PARENT_{parent}")
        elif uid_type == "LGD_BLOCK":
            boundary = "NOT_AVAILABLE_BLOCK_CODE_NOT_IN_2017_LAYER"
        elif uid_type == "LGD_SUBDISTRICT":
            boundary = "NOT_AVAILABLE_NO_PUBLIC_SUBDISTRICT_POLYGONS"
        elif is_tn_firka:
            boundary = "NOT_AVAILABLE_NO_OFFICIAL_FIRKA_POLYGONS_REACHED"
        else:
            boundary = "NOT_AVAILABLE_NO_UNIT_IDENTIFIER"
        temporal = ""
        if boundary.startswith("AVAILABLE"):
            temporal = f"boundary vintage 2017 precedes assessment years {years[0]}-{years[-1]}; changes after 2017 not reflected"

        # level evidence for national-list rows
        level_ev = []
        if fam == "CGWB_NATIONAL_LIST" and (dk, uk) in report_units[state]:
            level_ev.append("same district and unit name in a state GWRA report")
        if state == "Tamil Nadu" and parent is not None:
            if subdists[state].match(unit_name, parent=parent)["status"] == "MATCHED":
                level_ev.append("name equals an LGD sub-district (taluk) of the district")
            if blocks[state].match(unit_name, parent=parent)["status"] == "MATCHED":
                level_ev.append("name equals an LGD block of the district")

        unresolved = []
        if not parent_status.startswith("VERIFIED"):
            unresolved.append(f"parent district {parent_status.lower()}: {pm['evidence']}")
        if not uid and not is_tn_firka and not equivalence.startswith("URBAN"):
            unresolved.append(f"unit identifier {um['status'].lower()}: {um['evidence']}")
        if um["status"] == "CANDIDATE":
            unresolved.append("unit match is a candidate only")
        m6_key = f"{state}|{dk}|{uk}"
        units.append({
            "unit_ref_id": rid, "state": state, "source_family": fam, "unit_series": series,
            "m6_reference_key": m6_key if m6_key in m6_ref_keys else "", "district_as_published": " | ".join(printed_d),
            "district_key": dk, "unit_name_as_published": " | ".join(printed_u), "unit_key": uk,
            "unit_type_as_published": " | ".join(types) or "not stated",
            "unit_kinds_defined_in_source_text": " ".join(stated) or "not found",
            "assessment_years": " ".join(map(str, years)), "source_doc_ids": " ".join(docs),
            "source_pages": " ".join(sorted({f"{r['source_doc_id']}:{r['source_page_or_table'].split(',')[0]}" for r in recs}))[:400],
            "label_records": len(recs),
            "lgd_district_code": parent if parent is not None else "", "parent_district_status": parent_status,
            "parent_district_rule": pm["rule"] or "", "parent_district_evidence": pm["evidence"],
            "official_unit_id": uid, "official_unit_id_type": uid_type, "official_unit_name": uname,
            "unit_match_rule": um["rule"] or "", "unit_match_status": um["status"],
            "unit_match_evidence": um["evidence"],
            "candidate_unit_ids": " ".join(map(str, um["ids"])) if um["status"] in ("CANDIDATE", "AMBIGUOUS") else "",
            "unit_equivalence": equivalence, "unit_level_evidence": "; ".join(level_ev),
            "boundary_source": boundary_src, "boundary_availability": boundary, "boundary_version": version,
            "temporal_note": temporal, "historical_name_variants": " | ".join(printed_u) if len(printed_u) > 1 else "",
            "flags": ";".join(flags),
            "match_status": overall_status(uid, um, pm, parent_status, is_tn_firka, equivalence),
            "unresolved_reason": " / ".join(unresolved)})
        for r in recs:
            versions.append({"unit_ref_id": rid, "state": state, "unit_series": series,
                             "assessment_year": r["assessment_year"], "source_doc_id": r["source_doc_id"],
                             "label_record_id": r["record_id"], "district_as_published": r["district"],
                             "unit_name_as_published": r["assessment_unit_name"],
                             "unit_type_as_published": r["assessment_unit_type"],
                             "source_page_or_table": r["source_page_or_table"],
                             "source_publication_date": r["source_publication_date"]})
    return units, versions
