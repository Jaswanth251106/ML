"""Step 2 v2 corrective release: document-specific label publication dates and earlier verified witnesses.

Fixes the Step 2 v1 defect where ``step2_build.LABEL_POSTED_BY_DOC`` gave some documents the posting date of a
different document from the same assessment year. Dates are now read from the official document inventory
(``data/audit/labels_nationwide/official_document_inventory.csv``, CGWB portal posting dates), not hardcoded.

Adds earlier publication *witnesses*: a record in an earlier-posted official document that the M6 deduplication
grouped with the cited target record (same duplicate group, same state, year and category, not in conflict). A
witness never changes the cited document or its date; it only records that the same official category was
publicly available earlier. Target rows are never duplicated.

Inputs are read only. The v1 release is not modified. Outputs:
  data/processed/groundwater_labels/step2_v2_20261210/
  data/audit/step2_v2_publication_20261210/
"""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

RELEASE = "step2_v2_20261210"
V1_LABELS = "data/processed/groundwater_labels/step2_v1_20261210/step2_label_candidates.csv"
V1_CROSSWALK = "data/processed/groundwater_labels/step2_v1_20261210/step2_crosswalk_candidates.csv"
DOC_INVENTORY = "data/audit/labels_nationwide/official_document_inventory.csv"
DUPLICATES = "data/processed/groundwater_labels/nationwide/duplicate_source_records.csv"
CONFLICTS = "data/processed/groundwater_labels/nationwide/conflicting_labels.csv"
V1_BUILDER = "offline_followup/step2_build.py"
NATIONWIDE_CROSSWALK = "data/processed/geography/nationwide/label_geography_crosswalk.csv"

PROC_DIR = f"data/processed/groundwater_labels/{RELEASE}"
AUDIT_DIR = "data/audit/step2_v2_publication_20261210"

TARGET_YEARS = ("2022", "2023", "2024", "2025")
CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
MONTHS = {m: i for i, m in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), start=1)}

# Step 2 v1 table, copied verbatim from offline_followup/step2_build.py for before/after accounting only.
V1_LABEL_POSTED_BY_DOC = {
    "CGWB-BLOCK-2020": "2023-06-07", "CGWB-BLOCK-2022": "2023-06-07", "CGWB-BLOCK-2023": "2024-02-20",
    "CGWB-BLOCK-2024": "2025-01-10", "CGWB-BLOCK-2025": "2026-01-02", "MP-2023": "2024-02-20",
    "OD-2023": "2024-02-20", "RJ-2023": "2024-02-20", "MP-2024": "2025-01-10", "OD-2024": "2025-01-10",
    "TN-2024": "2025-01-10", "MP-2025": "2026-01-02", "RJ-2025": "2026-01-02", "TN-2025": "2026-01-02",
}


def parse_portal_date(text: str) -> str:
    """'10 Jan,2025' -> '2025-01-10'. Raises ValueError for anything else (never guesses)."""
    t = text.strip().replace(", ", ",")
    day, rest = t.split(" ", 1)
    mon, year = rest.split(",")
    return date(int(year), MONTHS[mon.strip()[:3]], int(day)).isoformat()


def cutoff(target_year: int) -> str:
    """ADR-0017 H12 prediction cutoff C(T) = 31 March T-1."""
    return f"{target_year - 1}-03-31"


def is_available(posted: str, at: str) -> bool:
    """A label is available at date ``at`` only if its posting date is known and not later. Unknown is never timely."""
    return bool(posted) and posted <= at


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _write(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields or list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_document_dates(root: Path) -> dict[str, dict[str, str]]:
    docs = {}
    for r in _read(root / DOC_INVENTORY):
        try:
            posted = parse_portal_date(r["publication_date"]) if r["publication_date"].strip() else ""
        except (ValueError, KeyError):
            posted = ""
        docs[r["doc_id"]] = {"posted": posted, "raw": r["publication_date"], "sha256": r["sha256"],
                             "title": r["title"], "source_url": r["source_url"]}
    return docs


def find_witnesses(root: Path, targets: dict[str, dict], docs: dict[str, dict]) -> dict[str, list[dict]]:
    """Earlier-posted records grouped with a target by M6 deduplication, same category, not in conflict."""
    conflicted = {r["record_id"] for r in _read(root / CONFLICTS)}
    out: dict[str, list[dict]] = defaultdict(list)
    for d in _read(root / DUPLICATES):
        t = targets.get(d["primary_record_id"])
        if t is None:
            continue
        wdoc = d["source_document_id"]
        wposted = docs.get(wdoc, {}).get("posted", "")
        reasons = []
        if d["record_id"] in conflicted or d.get("conflict_resolution"):
            reasons.append("WITNESS_IN_CONFLICT")
        if d["category_normalized"] != t["official_category"]:
            reasons.append("CATEGORY_DIFFERS")
        if d["assessment_year"] != t["assessment_year"] or d["state_name"] != t["state"]:
            reasons.append("STATE_OR_YEAR_DIFFERS")
        if not wposted:
            reasons.append("WITNESS_DATE_UNKNOWN")
        elif not (wposted < t["label_publication_date"]):
            reasons.append("NOT_EARLIER_THAN_CITED")
        if d.get("district_identity_status") != "IDENTITY_VERIFIED":
            reasons.append("WITNESS_DISTRICT_NOT_VERIFIED")
        out[d["primary_record_id"]].append({
            "target_record_id": d["primary_record_id"],
            "witness_record_id": d["record_id"],
            "witness_document": wdoc,
            "witness_posted": wposted,
            "witness_sha256": d["source_sha256"],
            "witness_page": d["source_page"],
            "witness_row_reference": d["source_row_reference"],
            "witness_district": d["district_name"],
            "witness_unit_name": d["assessment_unit_name_original"],
            "witness_category": d["category_normalized"],
            "duplicate_group_id": d["duplicate_group_id"],
            "accepted": "YES" if not reasons else "NO",
            "rejection_reason": ";".join(reasons),
        })
    return out


def build(root: Path = Path(".")) -> dict:
    docs = load_document_dates(root)
    labels = _read(root / V1_LABELS)
    crosswalk = {r["source_record_id"]: r for r in _read(root / V1_CROSSWALK)}
    district_lgd = {r["record_id"]: r["district_lgd_code"] for r in _read(root / NATIONWIDE_CROSSWALK)}

    # 1. Document-specific publication dates.
    rows, discrepancies = [], []
    for r in labels:
        doc = r["official_report"]
        info = docs.get(doc, {})
        new = info.get("posted", "")
        old = r["label_publication_date"]
        cw = crosswalk.get(r["source_record_id"], {})
        row = dict(r)
        row.update({
            "label_publication_date": new,
            "label_publication_date_v1": old,
            "publication_date_source": f"{DOC_INVENTORY}:{doc}" if new else "UNKNOWN",
            "publication_date_status": "VERIFIED_DOCUMENT_POSTING" if new else "UNKNOWN_NOT_TIMELY",
            "source_document_sha256": info.get("sha256", ""),
            "district_lgd_code": district_lgd.get(r["source_record_id"], ""),
            "unit_identity": cw.get("unit_year_identity", ""),
            "unit_identity_system": cw.get("source_identifier_system", ""),
            "polygon_vintage": cw.get("polygon_vintage", ""),
        })
        rows.append(row)
        if old != new:
            discrepancies.append({
                "source_record_id": r["source_record_id"], "official_report": doc, "state": r["state"],
                "assessment_year": r["assessment_year"], "training_eligibility": r["training_eligibility"],
                "v1_date": old, "corrected_date": new,
                "days_shift": (date.fromisoformat(new) - date.fromisoformat(old)).days if new and old else "",
            })

    # 2. Earlier witnesses (computed for every target; used only for availability, never for the cited date).
    by_id = {r["source_record_id"]: r for r in rows}
    witnesses = find_witnesses(root, by_id, docs)
    witness_rows = [w for ws in witnesses.values() for w in ws]
    for r in rows:
        acc = [w for w in witnesses.get(r["source_record_id"], []) if w["accepted"] == "YES"]
        acc.sort(key=lambda w: (w["witness_posted"], w["witness_record_id"]))
        r["earliest_witness_document"] = acc[0]["witness_document"] if acc else ""
        r["earliest_witness_posted"] = acc[0]["witness_posted"] if acc else ""
        r["accepted_witness_record_ids"] = ";".join(w["witness_record_id"] for w in acc)
        dates = [d for d in (r["label_publication_date"], r["earliest_witness_posted"]) if d]
        r["earliest_verified_availability"] = min(dates) if dates else ""

    # 3. Chronological availability for each held-out target year T*: training rows (unit, T) with T < T*.
    eligible = [r for r in rows if r["training_eligibility"] == "YES"]
    avail_rows = []
    for tstar in (2023, 2024, 2025):
        c = cutoff(tstar)
        for r in eligible:
            if int(r["assessment_year"]) >= tstar:
                continue
            by_doc = is_available(r["label_publication_date"], c)
            by_wit = is_available(r["earliest_verified_availability"], c)
            avail_rows.append({
                "heldout_target_year": tstar, "cutoff": c, "source_record_id": r["source_record_id"],
                "state": r["state"], "assessment_year": r["assessment_year"], "district": r["district"],
                "district_lgd_code": r["district_lgd_code"],
                "unit_identity": r["unit_identity"], "official_category": r["official_category"],
                "official_report": r["official_report"], "label_publication_date": r["label_publication_date"],
                "earliest_verified_availability": r["earliest_verified_availability"],
                "available_by_cited_document": "YES" if by_doc else "NO",
                "available_with_witness": "YES" if by_wit else "NO",
                "availability_basis": ("CITED_DOCUMENT" if by_doc else
                                       "EARLIER_WITNESS" if by_wit else "NOT_AVAILABLE"),
            })

    # 4. 2025 historical fitting eligibility (T* = 2025, cutoff 2024-03-31).
    fit25 = [a for a in avail_rows if a["heldout_target_year"] == 2025 and a["available_with_witness"] == "YES"]
    summary25 = {
        "cutoff": cutoff(2025),
        "timely_by_cited_document": sum(a["availability_basis"] == "CITED_DOCUMENT" for a in fit25),
        "timely_by_earlier_witness": sum(a["availability_basis"] == "EARLIER_WITNESS" for a in fit25),
        "total_rows": len(fit25),
        "distinct_units": len({(a["state"], a["unit_identity"] or a["source_record_id"]) for a in fit25}),
        "units_without_identity": sum(1 for a in fit25 if not a["unit_identity"]),
        "distinct_districts_lgd": len({(a["state"], a["district_lgd_code"]) for a in fit25}),
        "rows_without_district_lgd": sum(1 for a in fit25 if not a["district_lgd_code"]),
        "distinct_district_spellings": len({(a["state"], a["district"].strip().upper()) for a in fit25}),
        "by_class": {k: sum(a["official_category"] == k for a in fit25) for k in CLASSES},
        "by_state_year_basis": {f"{k[0]}|{k[1]}|{k[2]}": v for k, v in sorted(Counter(
            (a["state"], a["assessment_year"], a["availability_basis"]) for a in fit25).items())},
    }

    # 5. Integrity checks.
    target_keys = Counter((r["state"], r["district"], r["unit_name"], r["unit_type"], r["assessment_year"])
                          for r in eligible)
    checks = {
        "row_count_unchanged": len(rows) == len(labels),
        "eligible_count_unchanged": len(eligible) == sum(r["training_eligibility"] == "YES" for r in labels),
        "no_duplicate_eligible_targets": max(target_keys.values()) == 1,
        "categories_unchanged": all(a["official_category"] == b["official_category"] for a, b in zip(rows, labels)),
        "eligibility_unchanged": all(a["training_eligibility"] == b["training_eligibility"]
                                     for a, b in zip(rows, labels)),
        "no_cited_date_earlier_than_inventory": all(
            r["label_publication_date"] == docs.get(r["official_report"], {}).get("posted", "") for r in rows),
        "unknown_dates": sum(1 for r in rows if not r["label_publication_date"]),
    }

    # 6. Document manifest.
    doc_rows = []
    for doc in sorted({r["official_report"] for r in rows} | set(V1_LABEL_POSTED_BY_DOC)):
        info = docs.get(doc, {})
        doc_rows.append({
            "document": doc, "inventory_posting_text": info.get("raw", ""),
            "verified_posting_date": info.get("posted", ""), "v1_hardcoded_date": V1_LABEL_POSTED_BY_DOC.get(doc, ""),
            "changed": "YES" if info.get("posted", "") != V1_LABEL_POSTED_BY_DOC.get(doc, "") else "NO",
            "rows_all": sum(r["official_report"] == doc for r in rows),
            "rows_eligible": sum(r["official_report"] == doc for r in eligible),
            "sha256": info.get("sha256", ""), "source_url": info.get("source_url", ""),
        })

    proc, audit = root / PROC_DIR, root / AUDIT_DIR
    _write(proc / "step2_v2_label_candidates.csv", rows)
    _write(audit / "publication_date_manifest.csv", doc_rows)
    _write(audit / "publication_date_discrepancies.csv", discrepancies,
           ["source_record_id", "official_report", "state", "assessment_year", "training_eligibility",
            "v1_date", "corrected_date", "days_shift"])
    _write(audit / "earlier_witness_manifest.csv", witness_rows)
    _write(audit / "chronological_availability.csv", avail_rows)

    inputs = [V1_LABELS, V1_CROSSWALK, DOC_INVENTORY, DUPLICATES, CONFLICTS, V1_BUILDER, NATIONWIDE_CROSSWALK]
    outputs = [proc / "step2_v2_label_candidates.csv"] + [audit / n for n in (
        "publication_date_manifest.csv", "publication_date_discrepancies.csv", "earlier_witness_manifest.csv",
        "chronological_availability.csv")]
    acc_w = [w for w in witness_rows if w["accepted"] == "YES"]
    elig_ids = {r["source_record_id"] for r in eligible}
    summary = {
        "schema": "aquaviz.step2.v2.publication_correction",
        "release": RELEASE,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rows": len(rows), "eligible_rows": len(eligible),
        "rows_with_changed_date": len(discrepancies),
        "eligible_rows_with_changed_date": sum(d["training_eligibility"] == "YES" for d in discrepancies),
        "changed_by_document": dict(Counter(d["official_report"] for d in discrepancies)),
        "witness_candidates": len(witness_rows),
        "witnesses_accepted": len(acc_w),
        "eligible_targets_with_accepted_witness": len({w["target_record_id"] for w in acc_w} & elig_ids),
        "witness_rejections": dict(Counter(x for w in witness_rows if w["rejection_reason"]
                                           for x in w["rejection_reason"].split(";"))),
        "heldout_2025_fitting_eligibility": summary25,
        "availability_counts": {f"T*={t}": dict(Counter(a["availability_basis"] for a in avail_rows
                                                       if a["heldout_target_year"] == t)) for t in (2023, 2024, 2025)},
        "integrity_checks": checks,
        "input_sha256": {p: sha256(root / p) for p in inputs},
        "output_sha256": {str(p.relative_to(root)).replace("\\", "/"): sha256(p) for p in outputs},
    }
    (audit / "step2_v2_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(build(), indent=2))
