"""Merge step: M6 four-state baseline + nationwide source observations -> nationwide label tables.

Inputs (read only): the M6 corrected labels (official_labels_corrected.csv) and original labels (official_labels.csv),
the M7 mapping-readiness table (four states), the nationwide checkpoint records, the state-wise official summary
tables extracted from the national compilations, and the LGD district lists.

Rules
* Four-state rows of the M6 documents are taken from the M6 baseline (identical to a nationwide re-parse; see the
  regression test); they are not extracted twice. The M6 file is never modified.
* Assessment series: per state and source family, consecutive assessment years whose unit-name sets have a
  Jaccard index >= series.min_unit_name_jaccard form one series ('CGWB_NATIONAL_LIST[2020-2025]'); below it a new
  series starts. Historical years (2017 and older) are always their own series and their own cohort.
* National list and state report of the same state and year are one unit system only if their (district, unit)
  key sets have Jaccard >= the same threshold; otherwise they are different series and are never compared.
* Duplicate group = same assessment year, state, unit system, normalized district and normalized unit name.
  Categories agree -> one primary record (config precedence: state report > national list; then lowest page/line);
  the others are duplicate source records. Categories differ -> no primary; all members CONFLICT_UNRESOLVED and
  excluded from training-ready exports. Units with the same name in different districts are never grouped.
* Validation per state-year: the parsed national-list category counts are compared with the official state-wise
  categorization table of the same year (national compilation). State-report counts are compared with the
  national list of the same state and year.
* Nothing is fabricated: aggregate counts never become unit records; unknown values stay empty.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from level4_labels.src.label_normalizer import normalize_name

from . import geography, states
from .registry import Registry, utcnow

CATS4 = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
CATS = CATS4 + ("Saline",)
REVIEW_FLAGS = ("CATEGORY_SPLIT_FROM_NAME_CELL", "UNIT_NAME_TRUNCATED_IN_SOURCE", "CATEGORY_DIFFERS_FROM_SOE_BAND",
                "NAME_SPLIT_BY_POSITION", "DISTRICT_NOT_FOUND_ON_PAGE", "RECORD_FLAGGED_FOR_REVIEW",
                "STATE_NOT_RECOGNISED", "CATEGORY_NOT_RECOGNISED", "MISSING_NAME")
FAMILY = {"national_blockwise_categorization": "CGWB_NATIONAL_LIST", "state_report": "STATE_GWRA_REPORT"}

COLUMNS = [
    "record_id", "assessment_year", "cohort", "publication_year", "state_name", "state_name_original",
    "state_lgd_code", "state_identity_status", "district_name", "district_name_normalized", "district_lgd_code",
    "district_lgd_name", "district_identity_status", "district_match_rule", "assessment_unit_name_original",
    "assessment_unit_name_normalized", "assessment_unit_type", "official_assessment_unit_id",
    "official_assessment_unit_id_type", "unit_identity_status", "geometry_status", "assessment_series",
    "source_family", "category_original", "category_normalized", "extraction_stage_percent",
    "source_organization", "source_document_id", "source_document_title", "source_url", "source_page",
    "source_table", "source_row_reference", "source_sha256", "extraction_method", "extraction_confidence",
    "validation_status", "state_year_reconciliation", "duplicate_group_id", "duplicate_group_size",
    "primary_record", "primary_eligibility", "m6_primary_record", "conflict_resolution", "correction_status", "review_reason", "flags", "record_origin",
    "original_record",
]


def write_csv(path: Path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("; ".join(v) if isinstance(v, list) else v) for k, v in r.items() if k in cols})


def pub_year(text: str | None) -> int | None:
    m = re.search(r"(19|20)\d\d", text or "")
    return int(m.group(0)) if m else None


def key(s: str | None) -> str:
    return normalize_name(s) or ""


# --------------------------------------------------------------------------------------------- loading
def load_baseline(root: Path, cfg: dict, docs: dict) -> list[dict]:
    st = cfg["storage"]
    m7 = {}
    p7 = root / st["m7_mapping_readiness"]
    if p7.is_file():
        with open(p7, encoding="utf-8") as fh:
            m7 = {r["label_record_id"]: r for r in csv.DictReader(fh)}
    out = []
    with open(root / st["m6_baseline"], encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            d = docs.get(r["source_doc_id"])
            mm = re.search(r":p(\d+):l(\d+)", r["record_id"])
            page, line = mm.groups() if mm else (None, None)
            sm = states.match_state(r["state"])
            g = m7.get(r["record_id"], {})
            out.append({
                "rid": r["record_id"], "origin": "M6_BASELINE", "doc_id": r["source_doc_id"],
                "kind": d["kind"] if d else None, "year": int(r["assessment_year"]), "state": r["state"],
                "state_lgd_code": sm["lgd_code"] if sm else None, "state_original": r["state_original"],
                "district": r["district"], "unit": r["assessment_unit_name"], "unit_type": r["assessment_unit_type"] or None,
                "cat_orig": r["category_original"], "cat": r["official_category"] or None,
                "soe": r["stage_of_extraction_pct"] or None, "page": page, "line": line,
                "row_ref": f"{r['source_page_or_table']}", "flags": [f for f in re.split(r"[;|]\s*", r["flags"]) if f],
                "status": r["extraction_status"], "original_record": r["original_record"],
                "method": r["extraction_method"], "m6_dup": r["duplicate_status"],
                "correction_ids": r.get("correction_ids", ""), "source_url": r["source_url"],
                "sha256": r["source_sha256"], "publication": r["source_publication_date"],
                "unit_id": g.get("official_unit_id") or None, "unit_id_type": g.get("official_unit_id_type") or None,
                "m7": g,
            })
    return out


def load_new(reg: Registry, cfg: dict, docs: dict) -> list[dict]:
    four = set(cfg["four_states"])
    out = []
    for r in reg.records():
        d = docs[r["doc_id"]]
        if d["origin"] == "M6_EXISTING" and r.get("state") in four:
            continue                                      # four-state rows of M6 documents: M6 baseline instead
        out.append({
            "rid": r["source_record_id"], "origin": "NATIONWIDE", "doc_id": r["doc_id"], "kind": d["kind"],
            "year": int(r["assessment_year"]), "state": r.get("state"), "state_lgd_code": r.get("state_lgd_code"),
            "state_original": r.get("state_original"), "district": r.get("district"),
            "unit": r.get("assessment_unit_name"), "unit_type": r.get("assessment_unit_type"),
            "cat_orig": r.get("category_original"), "cat": r.get("official_category"),
            "soe": r.get("stage_of_extraction_pct"), "page": r.get("page"), "line": r.get("line_no"),
            "row_ref": f"PDF page {r.get('page')}, line {r.get('line_no')}"
                       + (f", serial {r['source_row_number']}" if r.get("source_row_number") else ""),
            "flags": list(r.get("flags") or []), "status": r.get("status"),
            "original_record": r.get("original_record"), "method": r.get("extraction_method"), "m6_dup": "",
            "correction_ids": "", "source_url": d["source_url"], "sha256": d["sha256"],
            "publication": d["publication_date"], "unit_id": None, "unit_id_type": None, "m7": {},
        })
    return out


# --------------------------------------------------------------------------------------------- series
def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def assign_series(recs: list[dict], cfg: dict) -> list[dict]:
    """Series per (state, family). Returns the series table."""
    thr = float(cfg["series"]["min_unit_name_jaccard"])
    hist = set(cfg["plan"]["historical_years"])
    sets = defaultdict(lambda: defaultdict(set))
    for r in recs:
        fam = FAMILY.get(r["kind"])
        if fam and r["state"] and r["cat"]:
            sets[(r["state"], fam)][r["year"]].add(key(r["unit"]))
    table, sid = [], {}
    for (state, fam), by_year in sorted(sets.items()):
        years = sorted(by_year)
        recent = [y for y in years if y not in hist]
        for y in [y for y in years if y in hist]:
            sid[(state, fam, y)] = f"{fam}_HISTORICAL[{y}]"
            nxt = min(recent) if recent else None
            table.append({"state": state, "source_family": fam, "series": sid[(state, fam, y)], "years": str(y),
                          "units_per_year": str(len(by_year[y])), "jaccard_to_next_series": round(
                              jaccard(by_year[y], by_year[nxt]), 4) if nxt else "", "cohort": "HISTORICAL"})
        groups, cur = [], []
        for y in recent:
            if cur and jaccard(by_year[cur[-1]], by_year[y]) < thr:
                groups.append(cur)
                cur = []
            cur.append(y)
        if cur:
            groups.append(cur)
        for gi, g in enumerate(groups):
            name = f"{fam}[{g[0]}-{g[-1]}]" if len(g) > 1 else f"{fam}[{g[0]}]"
            for y in g:
                sid[(state, fam, y)] = name
            j_next = round(jaccard(by_year[g[-1]], by_year[groups[gi + 1][0]]), 4) if gi + 1 < len(groups) else ""
            table.append({"state": state, "source_family": fam, "series": name, "years": " ".join(map(str, g)),
                          "units_per_year": " ".join(str(len(by_year[y])) for y in g),
                          "jaccard_to_next_series": j_next, "cohort": "RECENT"})
    for r in recs:
        fam = FAMILY.get(r["kind"])
        r["family"] = fam or (r["kind"] or "").upper()
        r["series"] = sid.get((r["state"], fam, r["year"]), f"{r['family']}[{r['year']}]")
        r["cohort"] = "HISTORICAL" if r["year"] in hist else "RECENT"
    return table


def unit_systems(recs: list[dict], cfg: dict) -> tuple[dict, list[dict]]:
    """(state, year) -> True when national list and state report share one unit system."""
    thr = float(cfg["series"]["min_unit_name_jaccard"])
    keys = defaultdict(lambda: defaultdict(set))
    for r in recs:
        if r["state"] and r["cat"] and r["family"] in ("CGWB_NATIONAL_LIST", "STATE_GWRA_REPORT"):
            keys[(r["state"], r["year"])][r["family"]].add((key(r["district"]), key(r["unit"])))
    out, table = {}, []
    for (s, y), fam in sorted(keys.items()):
        if len(fam) == 2:
            a, b = fam["CGWB_NATIONAL_LIST"], fam["STATE_GWRA_REPORT"]
            j = jaccard(a, b)
            out[(s, y)] = j >= thr
            table.append({"state": s, "assessment_year": y, "national_list_units": len(a), "state_report_units": len(b),
                          "shared_district_unit_keys": len(a & b), "jaccard": round(j, 4),
                          "compatibility": "SAME_UNIT_SYSTEM_EXACT_KEYS_COMPARED" if j >= thr
                          else "DIFFERENT_UNIT_SYSTEM_NOT_COMPARED"})
    return out, table


# --------------------------------------------------------------------------------------------- validation
def reconcile(recs: list[dict], summaries: dict, docs: dict, cfg: dict | None = None) -> tuple[dict, list[dict]]:
    # official state rows, summed per state within one summary document (the two historical UTs share LGD code 38)
    per_doc = defaultdict(dict)
    for did, rows in summaries.items():
        for s in rows:
            if not s["state"]:
                continue
            k = (s["state"], s["assessment_year"])
            cur = per_doc[did].get(k)
            if cur is None:
                per_doc[did][k] = dict(s, flags=list(s["flags"]))
            else:
                cur["total_assessed_units"] += s["total_assessed_units"]
                for c in CATS:
                    cur[f"count_{c}"] += s[f"count_{c}"]
                cur["flags"] = cur["flags"] + s["flags"] + ["ROWS_SUMMED_HISTORICAL_UTS"]
    official = {}
    for did in sorted(per_doc):
        for k, s in per_doc[did].items():
            official.setdefault(k, (did, s))
    parsed = defaultdict(Counter)
    for r in recs:
        if r["family"] == "CGWB_NATIONAL_LIST" and r["state"]:
            parsed[(r["state"], r["year"], r["doc_id"])][r["cat"]] += 1
    # national category totals (no state-wise table available for the year), from config with evidence
    nat = {int(y): v for y, v in ((cfg or {}).get("national_category_totals") or {}).items() if not y.startswith("_")}
    doc_tot = defaultdict(Counter)
    for r in recs:
        if r["family"] == "CGWB_NATIONAL_LIST":
            doc_tot[(r["year"], r["doc_id"])][r["cat"]] += 1           # every row, also rows without a state
    out, table = {}, []
    for (s, y, did), c in sorted(parsed.items()):
        o = official.get((s, y))
        row = {"state": s, "assessment_year": y, "label_document": did, "parsed_total": sum(c.values()),
               **{f"parsed_{k}": c.get(k, 0) for k in CATS}, "parsed_unrecognised": c.get(None, 0)}
        if not o and y in nat:
            t, n = doc_tot[(y, did)], nat[y]
            exact = all(t.get(k, 0) == n[k] for k in CATS)
            within = all(n[k] - t.get(k, 0) >= 0 for k in CATS) and \
                sum(n[k] - t.get(k, 0) for k in CATS) == t.get(None, 0)
            status = ("NATIONAL_TOTALS_RECONCILED_NO_STATE_SUMMARY" if exact else
                      "NATIONAL_TOTALS_MATCH_EXCEPT_UNRESOLVED_ROWS_NO_STATE_SUMMARY" if within else
                      "NATIONAL_TOTALS_DIFFER_NO_STATE_SUMMARY")
            row.update({"summary_document": n.get("evidence"), **{f"official_{k}": "" for k in CATS}})
        elif not o:
            status = "NO_OFFICIAL_STATE_SUMMARY"
        else:
            sdid, srow = o
            row.update({"summary_document": sdid, "summary_page": srow["page"],
                        "official_total": srow["total_assessed_units"],
                        **{f"official_{k}": srow[f"count_{k}"] for k in CATS}, "summary_flags": srow["flags"]})
            same_total = row["parsed_total"] == srow["total_assessed_units"]
            same_cats = all(c.get(k, 0) == srow[f"count_{k}"] for k in CATS)
            status = ("RECONCILED_EXACT" if same_total and same_cats else
                      "TOTAL_MATCH_CATEGORY_COUNTS_DIFFER" if same_total else "TOTAL_DIFFERS")
            if srow["flags"] and status != "RECONCILED_EXACT":
                status += "_SUMMARY_TABLE_FLAGGED"
        row["reconciliation"] = status
        out[(s, y, did)] = status
        table.append(row)
    return out, table


def m7_statuses(g: dict) -> dict:
    if not g:
        return {}
    dmap = {"VERIFIED": "IDENTITY_VERIFIED", "VERIFIED_BY_UNIT_CONSISTENCY": "IDENTITY_VERIFIED",
            "CANDIDATE": "IDENTITY_CANDIDATE"}
    umap = {"UNIT_ID_CERTIFIED": "IDENTITY_VERIFIED", "CANDIDATE": "IDENTITY_CANDIDATE",
            "PARENT_CERTIFIED_UNIT_AS_PUBLISHED": "IDENTITY_CANDIDATE"}
    gmap = {"GEOMETRY_CERTIFIED_NO_CHANGE_EVIDENCE_2017_VINTAGE": "GEOMETRY_VERIFIED",
            "GEOMETRY_NEEDS_REVIEW": "HISTORICAL_BOUNDARY_MISMATCH", "NO_GEOMETRY": "GEOMETRY_UNAVAILABLE"}
    return {"district_lgd_code": g.get("official_district_id_lgd") or None,
            "district_lgd_name": g.get("official_district_name_lgd") or None,
            "district_identity_status": dmap.get(g.get("verified_parent_status"), "UNRESOLVED"),
            "district_match_rule": f"M7 verified_parent_status={g.get('verified_parent_status')}",
            "unit_identity_status": umap.get(g.get("identity_status"), "UNRESOLVED")
            + (f" (M7 {g.get('identity_status')})" if g.get("identity_status") else ""),
            "geometry_status": gmap.get(g.get("geometry_status"), "GEOMETRY_UNAVAILABLE")}


# --------------------------------------------------------------------------------------------- build
def build(reg: Registry, cfg: dict, root: Path, log=print) -> dict:
    st = cfg["storage"]
    out_dir, audit = root / st["processed_dir"], root / st["audit_dir"]
    docs = {r["doc_id"]: dict(r) for r in reg.documents()}
    recs = load_baseline(root, cfg, docs) + load_new(reg, cfg, docs)
    series_table = assign_series(recs, cfg)
    systems, system_table = unit_systems(recs, cfg)
    sp = audit / "_statewise_summaries.json"
    summaries = json.loads(sp.read_text(encoding="utf-8")) if sp.is_file() else {}
    recon, recon_table = reconcile(recs, summaries, docs, cfg)
    nl_keys, nl_units, nl_unit_district = defaultdict(set), defaultdict(Counter), defaultdict(dict)
    for r in recs:
        if r["family"] == "CGWB_NATIONAL_LIST" and r["cat"]:
            sy = (r["state"], r["year"])
            nl_keys[sy].add((key(r["district"]), key(r["unit"])))
            nl_units[sy][key(r["unit"])] += 1
            nl_unit_district[sy][key(r["unit"])] = key(r["district"])
    nl_counts = defaultdict(Counter)
    for r in recs:
        if r["family"] == "CGWB_NATIONAL_LIST":
            nl_counts[(r["state"], r["year"])][r["cat"]] += 1
    # state-report counts against the national list of the same state-year
    sr_counts = defaultdict(Counter)
    for r in recs:
        if r["family"] == "STATE_GWRA_REPORT":
            sr_counts[(r["state"], r["year"], r["doc_id"])][r["cat"]] += 1
    for (s, y, did), c in sr_counts.items():
        n = nl_counts.get((s, y))
        if not systems.get((s, y)):
            recon[(s, y, did)] = "DIFFERENT_UNIT_SYSTEM_FROM_NATIONAL_LIST" if n else "NO_NATIONAL_LIST_FOR_YEAR"
        else:
            recon[(s, y, did)] = "COUNTS_EQUAL_NATIONAL_LIST" if all(c.get(k, 0) == n.get(k, 0) for k in CATS) \
                else "COUNTS_DIFFER_FROM_NATIONAL_LIST"
        recon_table.append({"state": s, "assessment_year": y, "label_document": did, "parsed_total": sum(c.values()),
                            **{f"parsed_{k}": c.get(k, 0) for k in CATS}, "parsed_unrecognised": c.get(None, 0),
                            "summary_document": "national list of the same year",
                            **{f"official_{k}": (n or {}).get(k, 0) for k in CATS},
                            "official_total": sum((n or {}).values()), "reconciliation": recon[(s, y, did)]})

    # ---------------------------------------------------------------- identity, validation, groups
    rootstr = str(root)
    groups = defaultdict(list)
    for r in recs:
        r["recon"] = recon.get((r["state"], r["year"], r["doc_id"]), "NOT_RECONCILED")
        m7 = m7_statuses(r["m7"])
        if m7:
            r.update(m7)
        else:
            r.update(geography.district_identity(rootstr, r["state_lgd_code"], r["district"]))
            r["unit_identity_status"] = "UNRESOLVED"
            r["geometry_status"] = "GEOMETRY_UNAVAILABLE"
        r["state_identity_status"] = ("HISTORICAL_BOUNDARY_MISMATCH" if "HISTORICAL_UT_MERGED_2020" in r["flags"]
                                      else "IDENTITY_VERIFIED" if r["state_lgd_code"] else "UNRESOLVED")
        review = [f for f in r["flags"] if f.startswith(REVIEW_FLAGS)]
        if r["m7"].get("label_review_result") == "OFFICIAL_SOURCES_DISAGREE":
            review.append("M6_REVIEW_OFFICIAL_SOURCES_DISAGREE")
        r["review"] = review
        usable = r["status"] == "EXTRACTED" and r["cat"] and r["state"] and r["unit"] and r["district"]
        if not usable:
            r["validation"] = "UNRESOLVED"
        elif review:
            r["validation"] = "EXTRACTED_FLAGGED_FOR_REVIEW"
        elif r["recon"] in ("RECONCILED_EXACT", "COUNTS_EQUAL_NATIONAL_LIST"):
            r["validation"] = "VERIFIED_RECONCILED"
        elif r["recon"].startswith(("NATIONAL_TOTALS_RECONCILED", "NATIONAL_TOTALS_MATCH_EXCEPT")):
            r["validation"] = "VERIFIED_NATIONAL_TOTALS_ONLY"
        else:
            r["validation"] = "EXTRACTED_NOT_RECONCILED"
        r["confidence"] = ("LOW" if r["validation"] == "UNRESOLVED" else
                           "MEDIUM" if review or any(f.startswith(("WRAPPED_", "NAME_JOINED")) for f in r["flags"])
                           else "HIGH")
        r["primary_eligibility"] = "ELIGIBLE" if usable else "NOT_ELIGIBLE_UNRESOLVED"
        dkey, ukey = key(r["district"]), key(r["unit"])
        if usable and r["origin"] == "NATIONWIDE" and r["family"] == "STATE_GWRA_REPORT":
            # a newly downloaded state report never adds a second primary for a unit: it joins a national-list unit
            # (exact district+unit key, else a unit name unique in that state-year) and only when its state-year
            # counts equal the national list's; otherwise it stays a source observation only
            sy = (r["state"], r["year"])
            if r["recon"] != "COUNTS_EQUAL_NATIONAL_LIST":
                usable, r["primary_eligibility"] = False, f"NOT_ELIGIBLE_STATE_REPORT_{r['recon']}"
            elif (dkey, ukey) not in nl_keys[sy]:
                if nl_units[sy].get(ukey, 0) == 1:
                    dkey = nl_unit_district[sy][ukey]
                    r["flags"].append("MATCHED_TO_NATIONAL_LIST_BY_UNIQUE_UNIT_NAME_DISTRICT_SPELLING_DIFFERS")
                else:
                    usable, r["primary_eligibility"] = False, "NOT_ELIGIBLE_NO_NATIONAL_LIST_UNIT_MATCH"
        if usable:
            system = "COMMON" if systems.get((r["state"], r["year"])) else r["family"]
            g = (r["year"], r["state"], r["series"] if system != "COMMON" else f"COMMON:{r['year']}", dkey, ukey)
            groups[g].append(r)
    prec = {k: i for i, k in enumerate(cfg["precedence"]["order"])}
    conflicts, dups = [], []
    for g, members in groups.items():
        gid = "DG-" + hashlib.sha1("|".join(map(str, g)).encode()).hexdigest()[:12].upper()
        cats = {m["cat"] for m in members}
        for m in members:
            m["gid"], m["gsize"], m["primary"] = gid, len(members), "NO"
        if len(cats) > 1:
            # Documented precedence, applied only here: if every reconciled member (state-year counts equal to the
            # official state-wise table) agrees, and only members from documents whose counts do NOT reconcile
            # disagree, the reconciled category stands; the disagreement is still listed in conflicting_labels.csv.
            ok = [m for m in members if m["validation"] == "VERIFIED_RECONCILED"]
            ok_cats = {m["cat"] for m in ok}
            bad = [m for m in members if m["validation"] != "VERIFIED_RECONCILED"]
            resolvable = len(ok_cats) == 1 and all(m["validation"] == "EXTRACTED_NOT_RECONCILED" for m in bad)
            tag = f"CATEGORIES_DISAGREE({'/'.join(sorted(c or '' for c in cats))})"
            for m in members:
                m["conflict_resolution"] = ("RECONCILED_SOURCE_PREFERRED: dissenting document not reconciled"
                                            if resolvable else "UNRESOLVED")
                m["review"] = m["review"] + [tag]
                conflicts.append(m)
                if not resolvable or m["cat"] not in ok_cats:
                    m["validation"] = "CONFLICT_UNRESOLVED" if not resolvable else "DISAGREES_WITH_RECONCILED_SOURCE"
            if not resolvable:
                continue
            members = [m for m in members if m["cat"] in ok_cats]
        best = min(members, key=lambda m: (m["validation"] != "VERIFIED_RECONCILED", prec.get(m["kind"], 9),
                                           m["doc_id"], int(m["page"] or 0), int(m["line"] or 0)))
        best["primary"] = "YES"
        for m in members:
            if m is not best:
                m["primary_of"] = best["rid"]
                dups.append(m)
    for r in recs:
        r.setdefault("gid", "")
        r.setdefault("gsize", 0)
        r.setdefault("primary", "NO")

    rows = [to_row(r, docs) for r in recs]
    by_id = {r["record_id"]: r for r in rows}
    primary = [r for r in rows if r["primary_record"] == "YES"]
    for r in primary:
        r["training_level"] = readiness(r)
    # ---------------------------------------------------------------- outputs
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_cols = ["record_id", "source_document_id", "source_page", "source_row_reference", "assessment_year",
                "state_name_original", "district_name", "assessment_unit_name_original", "category_original",
                "extraction_stage_percent", "assessment_unit_type", "flags", "record_origin", "original_record"]
    write_csv(out_dir / "raw_extracted_labels.csv", rows, raw_cols)
    write_csv(out_dir / "corrected_labels.csv", rows, COLUMNS)
    pcols = COLUMNS + ["training_level"]
    write_csv(out_dir / "primary_labels.csv", [r for r in primary if r["cohort"] == "RECENT"], pcols)
    write_csv(out_dir / "historical_labels.csv", [r for r in primary if r["cohort"] == "HISTORICAL"], pcols)
    for r in dups:
        by_id[r["rid"]]["primary_record_id"] = r["primary_of"]
    write_csv(out_dir / "duplicate_source_records.csv", [by_id[r["rid"]] for r in dups],
              ["primary_record_id"] + COLUMNS)
    write_csv(out_dir / "conflicting_labels.csv", sorted((by_id[r["rid"]] for r in conflicts),
                                                         key=lambda x: x["duplicate_group_id"]), COLUMNS)
    unres_id = [r for r in primary if not str(r["district_identity_status"]).startswith("IDENTITY_VERIFIED")
                or not str(r["unit_identity_status"]).startswith("IDENTITY_VERIFIED")]
    write_csv(out_dir / "unresolved_unit_identities.csv", unres_id,
              ["record_id", "assessment_year", "state_name", "district_name", "assessment_unit_name_original",
               "assessment_series", "district_identity_status", "district_match_rule", "district_lgd_code",
               "unit_identity_status", "geometry_status", "source_document_id", "source_page"])
    write_csv(out_dir / "unreconciled_state_report_records.csv",
              [r for r in rows if str(r["primary_eligibility"]).startswith("NOT_ELIGIBLE_STATE_REPORT")
               or r["primary_eligibility"] == "NOT_ELIGIBLE_NO_NATIONAL_LIST_UNIT_MATCH"], COLUMNS)
    eligible = [r for r in primary if r["training_level"] == "ELIGIBLE_FOR_FEATURE_INTEGRATION"]
    write_csv(out_dir / "training_candidate_labels.csv", [r for r in primary if r["cohort"] == "RECENT"
                                                          and r["category_normalized"] in CATS4
                                                          and r["validation_status"] == "VERIFIED_RECONCILED"], pcols)
    bys = out_dir / "by_state"
    for s in sorted({r["state_name"] for r in primary if r["state_name"]}):
        write_csv(bys / f"{re.sub(r'[^A-Za-z0-9]+', '_', s)}.csv", [r for r in primary if r["state_name"] == s], pcols)
    coverage = coverage_rows(recs, primary, recon_table, systems)
    write_csv(out_dir / "state_year_coverage.csv", coverage, list(coverage[0].keys()))
    dist = distribution_rows(primary)
    write_csv(out_dir / "category_distribution.csv", dist, list(dist[0].keys()))
    dd = district_distribution(primary)
    write_csv(out_dir / "category_distribution_by_district.csv", dd, list(dd[0].keys()))
    write_csv(out_dir / "assessment_series.csv", series_table, list(series_table[0].keys()))
    if system_table:
        write_csv(out_dir / "unit_system_compatibility.csv", system_table, list(system_table[0].keys()))
    # audit
    audit.mkdir(parents=True, exist_ok=True)
    rc_cols = ["state", "assessment_year", "label_document", "reconciliation", "parsed_total", "official_total"] + \
              [f"{p}_{k}" for k in CATS for p in ("parsed", "official")] + ["parsed_unrecognised", "summary_document",
                                                                             "summary_page", "summary_flags"]
    write_csv(audit / "state_year_reconciliation.csv", recon_table, rc_cols)
    summ_rows = [s for rows_ in summaries.values() for s in rows_]
    if summ_rows:
        write_csv(out_dir / "statewise_official_summaries.csv", summ_rows,
                  ["doc_id", "assessment_year", "page", "line_no", "state_original", "state", "total_assessed_units"]
                  + [f"count_{k}" for k in CATS] + ["flags", "original_record"])
    inv = [dict(d) for d in docs.values()]
    write_csv(out_dir / "official_document_inventory.csv", inv, inventory_cols())
    write_csv(audit / "official_document_inventory.csv", inv, inventory_cols())
    vf = validation_failures(rows, recon_table, reg)
    write_csv(audit / "validation_failures.csv", vf, ["kind", "record_id", "source_document_id", "state",
                                                     "assessment_year", "source_page", "line_no", "detail"])
    summary = summary_json(rows, primary, eligible, conflicts, dups, coverage, docs, recon_table, root, cfg)
    (out_dir / "nationwide_collection_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False),
                                                                encoding="utf-8")
    log(f"merge: {len(rows)} source observations, {len(primary)} primary, {len(dups)} duplicates, "
        f"{len(conflicts)} conflict members")
    return summary


def to_row(r: dict, docs: dict) -> dict:
    d = docs.get(r["doc_id"], {})
    if r["origin"] == "M6_BASELINE":
        corr = ("M6_NAME_CORRECTED" if r["m7"].get("label_corrected_in_m6_correction") == "YES"
                else "M6_NORMALIZED_NAMES_FILLED_ONLY") + f" ({r['correction_ids']})"
    elif any(f in r["flags"] for f in ("CATEGORY_SPLIT_FROM_NAME_CELL", "STATE_TEXT_TRUNCATED_IN_SOURCE")):
        corr = "SOURCE_TRUNCATION_REPAIR_FLAGGED"
    else:
        corr = "ORIGINAL"
    return {
        "record_id": r["rid"], "assessment_year": r["year"], "cohort": r["cohort"],
        "publication_year": pub_year(r["publication"]), "state_name": r["state"],
        "state_name_original": r["state_original"], "state_lgd_code": r["state_lgd_code"],
        "state_identity_status": r["state_identity_status"], "district_name": r["district"],
        "district_name_normalized": normalize_name(r["district"]), "district_lgd_code": r.get("district_lgd_code"),
        "district_lgd_name": r.get("district_lgd_name"), "district_identity_status": r.get("district_identity_status"),
        "district_match_rule": r.get("district_match_rule"), "assessment_unit_name_original": r["unit"],
        "assessment_unit_name_normalized": normalize_name(r["unit"]), "assessment_unit_type": r["unit_type"]
        or "NOT_STATED_IN_SOURCE", "official_assessment_unit_id": r["unit_id"],
        "official_assessment_unit_id_type": r["unit_id_type"], "unit_identity_status": r.get("unit_identity_status"),
        "geometry_status": r.get("geometry_status"), "assessment_series": r["series"], "source_family": r["family"],
        "category_original": r["cat_orig"], "category_normalized": r["cat"], "extraction_stage_percent": r["soe"],
        "source_organization": d.get("issuing_organization") or "Central Ground Water Board (CGWB)",
        "source_document_id": r["doc_id"], "source_document_title": d.get("title"),
        "source_url": d.get("source_url") or r["source_url"], "source_page": r["page"],
        "source_table": "national block-wise category list" if r["family"] == "CGWB_NATIONAL_LIST"
        else "state report assessment-unit table" if r["family"] == "STATE_GWRA_REPORT" else r["kind"],
        "source_row_reference": r["row_ref"], "source_sha256": r["sha256"] or d.get("sha256"),
        "extraction_method": r["method"], "extraction_confidence": r["confidence"],
        "validation_status": r["validation"], "state_year_reconciliation": r["recon"],
        "duplicate_group_id": r["gid"], "duplicate_group_size": r["gsize"], "primary_record": r["primary"],
        "m6_primary_record": ("YES" if r["m6_dup"] == "PRIMARY" else "NO") if r["origin"] == "M6_BASELINE" else "",
        "conflict_resolution": r.get("conflict_resolution", ""), "primary_eligibility": r.get("primary_eligibility"),
        "correction_status": corr, "review_reason": r["review"], "flags": r["flags"], "record_origin": r["origin"],
        "original_record": r["original_record"],
    }


def readiness(r: dict) -> str:
    if r["cohort"] != "RECENT":
        return ("VERIFIED_PRIMARY_HISTORICAL" if r["validation_status"] in
                ("VERIFIED_RECONCILED", "VERIFIED_NATIONAL_TOTALS_ONLY") else "SOURCE_BACKED_ONLY_HISTORICAL")
    if r["validation_status"] != "VERIFIED_RECONCILED":
        return "SOURCE_BACKED_ONLY"
    if not str(r["district_identity_status"]).startswith("IDENTITY_VERIFIED"):
        return "VERIFIED_PRIMARY"
    if not str(r["unit_identity_status"]).startswith("IDENTITY_VERIFIED"):
        return "DISTRICT_IDENTITY_CERTIFIED"
    if r["geometry_status"] != "GEOMETRY_VERIFIED":
        return "IDENTITY_CERTIFIED"
    if r["category_normalized"] not in CATS4:
        return "GEOMETRY_CERTIFIED_NOT_FOUR_CLASS"
    return "ELIGIBLE_FOR_FEATURE_INTEGRATION"


def inventory_cols() -> list[str]:
    return ["doc_id", "pnm_id", "title", "issuing_organization", "kind", "assessment_year", "publication_date",
            "coverage", "origin", "priority", "plan_status", "plan_reason", "source_url", "resource_url", "final_url",
            "file_path", "file_format", "bytes", "sha256", "duplicate_of", "http_status", "download_utc",
            "download_status", "download_error", "attempts", "pages", "pages_with_text", "text_status",
            "extraction_status", "extraction_note", "unit_level", "usable_records", "extracted_utc"]


def coverage_rows(recs, primary, recon_table, systems) -> list[dict]:
    allst = sorted(states.lgd_states())
    years = sorted({r["year"] for r in recs})
    nl = defaultdict(int)
    sr = defaultdict(int)
    for r in recs:
        if r["family"] == "CGWB_NATIONAL_LIST":
            nl[(r["state"], r["year"])] += 1
        elif r["family"] == "STATE_GWRA_REPORT":
            sr[(r["state"], r["year"])] += 1
    pc = defaultdict(Counter)
    ser = defaultdict(set)
    for r in primary:
        pc[(r["state_name"], r["assessment_year"])][r["category_normalized"]] += 1
        ser[(r["state_name"], r["assessment_year"])].add(r["assessment_series"])
    rec = defaultdict(list)
    for t in recon_table:
        rec[(t["state"], t["assessment_year"])].append(f"{t['label_document']}:{t['reconciliation']}")
    out = []
    for s in allst:
        for y in years:
            c = pc.get((s, y), Counter())
            out.append({"state": s, "state_lgd_code": states.lgd_states()[s], "assessment_year": y,
                        "cohort": "HISTORICAL" if y < 2020 else "RECENT",
                        "national_list_rows": nl.get((s, y), 0), "state_report_rows": sr.get((s, y), 0),
                        "primary_labels": sum(c.values()), **{k: c.get(k, 0) for k in CATS},
                        "series": " ".join(sorted(ser.get((s, y), []))),
                        "national_list_vs_state_report": ("SAME_UNIT_SYSTEM" if systems.get((s, y)) else
                                                          "DIFFERENT_UNIT_SYSTEM" if (s, y) in systems else ""),
                        "reconciliation": " | ".join(rec.get((s, y), [])),
                        "coverage_status": "COVERED" if sum(c.values()) else "NO_UNIT_LABELS_FOUND"})
    return out


def distribution_rows(primary) -> list[dict]:
    out = []
    for dims in (("assessment_year",), ("state_name",), ("state_name", "assessment_year"),
                 ("assessment_series",), ("assessment_unit_type",), ("cohort",)):
        agg = defaultdict(Counter)
        for r in primary:
            agg[tuple(r[d] for d in dims)][r["category_normalized"]] += 1
        for k, c in sorted(agg.items(), key=lambda kv: tuple(map(str, kv[0]))):
            tot = sum(c.values())
            out.append({"dimension": "+".join(dims), "value": " | ".join(map(str, k)), "total": tot,
                        **{x: c.get(x, 0) for x in CATS},
                        **{f"{x}_pct": round(100 * c.get(x, 0) / tot, 2) for x in CATS}})
    return out


def district_distribution(primary) -> list[dict]:
    agg = defaultdict(Counter)
    for r in primary:
        agg[(r["state_name"], r["district_name_normalized"], r["assessment_year"])][r["category_normalized"]] += 1
    return [{"state": k[0], "district_normalized": k[1], "assessment_year": k[2], "total": sum(c.values()),
             **{x: c.get(x, 0) for x in CATS}} for k, c in sorted(agg.items(), key=lambda kv: tuple(map(str, kv[0])))]


def validation_failures(rows, recon_table, reg) -> list[dict]:
    out = []
    for r in rows:
        if r["validation_status"] in ("UNRESOLVED", "CONFLICT_UNRESOLVED", "EXTRACTED_FLAGGED_FOR_REVIEW",
                                      "DISAGREES_WITH_RECONCILED_SOURCE"):
            out.append({"kind": r["validation_status"], "record_id": r["record_id"],
                        "source_document_id": r["source_document_id"], "state": r["state_name"],
                        "assessment_year": r["assessment_year"], "source_page": r["source_page"],
                        "detail": "; ".join(r["review_reason"]) if isinstance(r["review_reason"], list)
                        else r["review_reason"]})
    for t in recon_table:
        if t["reconciliation"] not in ("RECONCILED_EXACT", "COUNTS_EQUAL_NATIONAL_LIST"):
            out.append({"kind": "STATE_YEAR_" + t["reconciliation"], "source_document_id": t["label_document"],
                        "state": t["state"], "assessment_year": t["assessment_year"],
                        "detail": json.dumps({k: v for k, v in t.items() if k.startswith(("parsed", "official"))})})
    for u in reg.unresolved():
        out.append({"kind": "ROW_NOT_EXTRACTED:" + str(u["kind"]), "source_document_id": u["doc_id"],
                    "source_page": u["page"], "line_no": u["line_no"],
                    "detail": f"{u['detail']} | {u['original_text']}"})
    return out


def summary_json(rows, primary, eligible, conflicts, dups, coverage, docs, recon_table, root, cfg) -> dict:
    recent = [r for r in primary if r["cohort"] == "RECENT"]
    hist = [r for r in primary if r["cohort"] == "HISTORICAL"]
    base = [r for r in rows if r["record_origin"] == "M6_BASELINE"]
    new = [r for r in rows if r["record_origin"] == "NATIONWIDE"]
    m6_units = {(r["state_name"], r["district_name_normalized"], r["assessment_unit_name_normalized"]) for r in base}
    new_units = {(r["state_name"], r["district_name_normalized"], r["assessment_unit_name_normalized"])
                 for r in recent if r["record_origin"] == "NATIONWIDE"} - m6_units
    dl = Counter(d["download_status"] for d in docs.values() if d["plan_status"] != "NOT_PLANNED")
    cov_recent = {(c["state"], c["assessment_year"]) for c in coverage if c["primary_labels"] and c["cohort"] == "RECENT"}
    return {
        "generated_utc": utcnow(),
        "headline": {"source_observations": len(rows), "primary_recent": len(recent), "primary_historical": len(hist),
                     "states_with_recent_labels": len({s for s, _ in cov_recent}),
                     "state_years_recent": len(cov_recent), "conflict_members": len(conflicts),
                     "eligible_for_feature_integration": len(eligible)},
        "baseline": {"m6_records": len(base), "m6_primary_records": sum(1 for r in base if r["m6_primary_record"] == "YES"),
                     "m6_file": cfg["storage"]["m6_baseline"], "m6_file_unchanged": "see tests/regression"},
        "new_extraction": {"records": len(new), "recent": sum(1 for r in new if r["cohort"] == "RECENT"),
                           "historical": sum(1 for r in new if r["cohort"] == "HISTORICAL"),
                           "new_unique_units_recent": len(new_units)},
        "documents": {"inventoried": len(docs), "download_status": dict(dl),
                      "bytes_downloaded_new": sum(d["bytes"] or 0 for d in docs.values()
                                                  if d["origin"] == "CGWB_CATALOGUE" and d["download_status"] == "VERIFIED"),
                      "extraction_status": dict(Counter(d["extraction_status"] for d in docs.values()
                                                        if d["extraction_status"]))},
        "class_distribution_primary_recent": dict(Counter(r["category_normalized"] for r in recent)),
        "class_distribution_primary_historical": dict(Counter(r["category_normalized"] for r in hist)),
        "class_distribution_by_year": {y: dict(Counter(r["category_normalized"] for r in primary
                                                       if r["assessment_year"] == y))
                                       for y in sorted({r["assessment_year"] for r in primary})},
        "quality": {"duplicate_source_records": len(dups), "conflict_members": len(conflicts),
                    "conflict_groups": len({r["duplicate_group_id"] for r in rows if r["validation_status"] ==
                                            "CONFLICT_UNRESOLVED"}),
                    "validation_status": dict(Counter(r["validation_status"] for r in rows)),
                    "flagged_for_review_primary": sum(1 for r in primary if r["validation_status"] ==
                                                      "EXTRACTED_FLAGGED_FOR_REVIEW"),
                    "state_year_reconciliation": dict(Counter(t["reconciliation"] for t in recon_table))},
        "geography_primary_recent": {
            "state_identity": dict(Counter(r["state_identity_status"] for r in recent)),
            "district_identity": dict(Counter(r["district_identity_status"] for r in recent)),
            "unit_identity": dict(Counter(str(r["unit_identity_status"]).split(" (")[0] for r in recent)),
            "geometry": dict(Counter(r["geometry_status"] for r in recent))},
        "training_readiness_primary": dict(Counter(r["training_level"] for r in primary)),
        "leakage_note": "extraction_stage_percent is label evidence only; it must not be used as a predictor",
    }
