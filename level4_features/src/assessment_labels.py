"""Assessment labels for M8: one candidate row per M7 readiness record, with an explicit label decision.

- Target classes: Safe, Semi-Critical, Critical, Over-Exploited. Saline rows go to a separate exclusion list.
- Never-predictor fields (category, SOE, resource and extraction values) are carried only as target / audit.
- ``assessment_unit_id`` = series + unit reference + the unit name exactly as printed, so units whose names
  normalise to the same text (TRICHY NORTH / TRICHY-NORTH) stay distinct.
- ``geographic_unit_id`` = ``LGD_BLOCK:<code>`` / ``LGD_SUBDISTRICT:<code>`` when the unit has a certified official
  id, else the assessment_unit_id (an uncertified unit never shares geography with another row).
- Conflicts: two rows of the same year that describe the same unit (series link SAME_UNIT_EXACT_KEY_* or the same
  certified official id) with different categories, or a row the M6 review marked OFFICIAL_SOURCES_DISAGREE, are a
  conflicting target. Unless ``labels.conflict_policy.state_report_precedence_verified`` is true (identity, series,
  year and authority confirmed by the user), every row of the conflict is excluded and the reason recorded;
  neither category is chosen. Names shared across series with the relation SAME_NAME_DIFFERENT_UNIT_SYSTEM are
  different areas and never compared.
- Agreeing rows of the same geographic unit and year from two series are merged into one training row
  (``label_record_ids_all`` keeps every source record); the target is identical, so nothing is chosen.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

SAME_UNIT_RELATIONS = ("SAME_UNIT_EXACT_KEY_COMPATIBLE_SERIES",)
STATUS_RANK = {"CERTIFIED_IDENTITY_AND_GEOMETRY": 0, "HISTORICAL_GEOMETRY_REVIEW": 1,
               "CERTIFIED_IDENTITY_NO_GEOMETRY": 2, "CANDIDATE_ONLY": 3, "LABEL_REVIEW_REQUIRED": 4, "UNRESOLVED": 5}


def _read(p: Path) -> list[dict]:
    with p.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def assessment_unit_id(r: dict) -> str:
    return f"{r.get('unit_series') or 'NO_SERIES'}|{r.get('unit_ref_id') or r['mapping_record_id']}|{r['assessment_unit_name']}"


def geographic_unit_id(r: dict) -> str:
    t, code = r.get("official_unit_id_type"), r.get("official_unit_id")
    if t in ("LGD_BLOCK", "LGD_SUBDISTRICT") and code and r.get("identity_status") == "UNIT_ID_CERTIFIED":
        return f"{t}:{code}"
    return "UNIT:" + assessment_unit_id(r)


def load_label_rows(root: Path, cfg: dict) -> tuple[list[dict], dict]:
    P, L = cfg["paths"], cfg["labels"]
    rows = _read(root / P["mapping_readiness"])
    links = _read(root / P["unit_series_links"]) if (root / P["unit_series_links"]).is_file() else []
    classes = set(L["target_classes"])
    out = []
    for r in rows:
        x = dict(r)
        x["assessment_unit_id"] = assessment_unit_id(r)
        x["geographic_unit_id"] = geographic_unit_id(r)
        x["decision"], x["decision_reasons"] = "CANDIDATE", []
        cat = r.get("official_category")
        if cat == L["separate_class_excluded"]:
            x["decision"] = "SALINE_EXCLUDED"
            x["decision_reasons"].append("SALINE_CLASS_SEPARATE_DATASET")
        elif cat not in classes:
            x["decision"] = "EXCLUDED"
            x["decision_reasons"].append(f"CATEGORY_NOT_IN_TARGET_CLASSES:{cat}")
        if r.get("overall_status") == "NOT_USED_DUPLICATE":
            x["decision"] = "EXCLUDED"
            x["decision_reasons"].append("M7_DUPLICATE_RECORD_NOT_USED")
        if r.get("identity_status") == "UNRESOLVED_CONFLATED":
            x["decision"] = "EXCLUDED"
            x["decision_reasons"].append("UNIT_IDENTITY_CONFLATED_UNRESOLVED")
        out.append(x)
    # conflicts
    same = defaultdict(set)
    for l in links:
        if l["relation"] in SAME_UNIT_RELATIONS:
            same[l["unit_ref_id_a"]].add(l["unit_ref_id_b"])
            same[l["unit_ref_id_b"]].add(l["unit_ref_id_a"])
    by_ref_year = defaultdict(list)
    by_geo_year = defaultdict(list)
    for x in out:
        if x["decision"] == "EXCLUDED" and "M7_DUPLICATE_RECORD_NOT_USED" in x["decision_reasons"]:
            continue
        if x.get("unit_ref_id"):
            by_ref_year[(x["unit_ref_id"], x["assessment_year"])].append(x)
        if not x["geographic_unit_id"].startswith("UNIT:"):
            by_geo_year[(x["geographic_unit_id"], x["assessment_year"])].append(x)
    groups = []
    seen = set()
    for (ref, yr), xs in by_ref_year.items():
        members = list(xs)
        for other in same.get(ref, ()):
            members += by_ref_year.get((other, yr), [])
        groups.append(members)
    groups += list(by_geo_year.values())
    precedence = bool(L["conflict_policy"].get("state_report_precedence_verified"))
    n_conflict_groups = 0
    for g in groups:
        ids = tuple(sorted(x["mapping_record_id"] for x in g))
        if ids in seen or len(g) < 2:
            continue
        seen.add(ids)
        cats = {x["official_category"] for x in g}
        if len(cats) > 1:
            n_conflict_groups += 1
            for x in g:
                if precedence and x.get("source_family") == "STATE_GWRA_REPORT":
                    continue
                x["decision"] = "EXCLUDED"
                r = ("CONFLICTING_TARGET_SUPERSEDED_BY_VERIFIED_STATE_REPORT" if precedence else
                     "CONFLICTING_TARGET_SOURCES_DISAGREE_PRECEDENCE_NOT_VERIFIED")
                if r not in x["decision_reasons"]:
                    x["decision_reasons"].append(r)
                x["conflict_with"] = ";".join(sorted(y["label_record_id"] for y in g if y is not x))
    # rows the M6 review marked OFFICIAL_SOURCES_DISAGREE (or M7 LABEL_REVIEW_REQUIRED), plus their partners: other
    # records of the same unit in the same document family and year (same district and printed-name key, e.g. a
    # state report printing one unit twice with different categories) and the linked same-unit rows of other series
    by_name = defaultdict(list)
    for x in out:
        by_name[(x["state"], x["assessment_year"], x.get("district_normalized"),
                 x.get("assessment_unit_name_normalized"))].append(x)
    by_ref_year_all = defaultdict(list)
    for x in out:
        if x.get("unit_ref_id"):
            by_ref_year_all[(x["unit_ref_id"], x["assessment_year"])].append(x)
    flagged = [x for x in out if x.get("label_review_result") == "OFFICIAL_SOURCES_DISAGREE"
               or x.get("overall_status") == "LABEL_REVIEW_REQUIRED"]
    for x in flagged:
        fam = x.get("source_family") or ""
        # same document family, or an M7 duplicate record whose family was left blank
        partners = {id(y): y for y in by_name[(x["state"], x["assessment_year"], x.get("district_normalized"),
                                               x.get("assessment_unit_name_normalized"))]
                    if fam and (y.get("source_family") or "") in (fam, "")}
        partners[id(x)] = x
        for y in list(partners.values()):
            for other in same.get(y.get("unit_ref_id") or "", ()):
                for z in by_ref_year_all.get((other, x["assessment_year"]), []):
                    partners[id(z)] = z
        group = list(partners.values())
        for y in group:
            if precedence and y.get("source_family") == "STATE_GWRA_REPORT":
                continue
            y["decision"] = "EXCLUDED"
            r = ("CONFLICTING_TARGET_SUPERSEDED_BY_VERIFIED_STATE_REPORT" if precedence else
                 "CONFLICTING_TARGET_SOURCES_DISAGREE_PRECEDENCE_NOT_VERIFIED")
            if r not in y["decision_reasons"]:
                y["decision_reasons"].append(r)
            others = sorted(z["label_record_id"] for z in group if z is not y)
            if others:
                y["conflict_with"] = ";".join(sorted(set(filter(None, (y.get("conflict_with") or "").split(";")))
                                                     | set(others)))
    stats = {"label_rows": len(out), "conflict_groups": n_conflict_groups,
             "saline_rows": sum(x["decision"] == "SALINE_EXCLUDED" for x in out),
             "excluded_rows": sum(x["decision"] == "EXCLUDED" for x in out),
             "candidate_rows": sum(x["decision"] == "CANDIDATE" for x in out),
             "precedence_verified": precedence}
    return out, stats


def merge_agreeing_series(rows: list[dict]) -> list[dict]:
    """One row per (geographic_unit_id, year) among candidate rows whose categories agree; rows with an
    uncertified geography are never merged."""
    groups = defaultdict(list)
    out = []
    for x in rows:
        if x["geographic_unit_id"].startswith("UNIT:"):
            out.append({**x, "label_record_ids_all": x["label_record_id"], "merged_series_rows": 1})
        else:
            groups[(x["geographic_unit_id"], x["assessment_year"])].append(x)
    for key, xs in groups.items():
        cats = {x["official_category"] for x in xs}
        if len(cats) != 1:                       # cannot happen after conflict handling; keep the check
            raise AssertionError(f"unmerged conflict {key}")
        xs = sorted(xs, key=lambda x: (x.get("source_family") != "CGWB_NATIONAL_LIST", x["label_record_id"]))
        base = dict(xs[0])
        base["label_record_ids_all"] = ";".join(x["label_record_id"] for x in xs)
        base["merged_series_rows"] = len(xs)
        base["unit_series_all"] = ";".join(sorted({x.get("unit_series", "") for x in xs}))
        # the merged row is only as certain as its weakest member's geography
        base["overall_status"] = max((x["overall_status"] for x in xs), key=lambda s: STATUS_RANK.get(s, 99))
        out.append(base)
    return sorted(out, key=lambda x: (x["state"], x["assessment_year"], x["geographic_unit_id"], x["label_record_id"]))
