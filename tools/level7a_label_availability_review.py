"""Level 7A step 3: label-availability review (read-only; changes no date).

For every assessment year (2017, 2020, 2022-2025) and H12 state, list the label_publication_date and
earliest_verified_availability that Step 2 v2 uses and where each came from, flag every UNKNOWN date,
and, for UNKNOWN dates, propose an official CGWB publication date with its source document and page.

Inputs (read only):
  data/processed/groundwater_labels/step2_v2_20261210/step2_v2_label_candidates.csv
  data/processed/groundwater_labels/nationwide/primary_labels.csv      (2020 labels)
  data/processed/groundwater_labels/nationwide/historical_labels.csv   (2017 labels)
  data/audit/labels_nationwide/official_document_inventory.csv          (CGWB catalogue posting dates)
  data/raw/official_groundwater_assessments/**.pdf                      (cover imprints, via pdftotext)

Output: data/audit/level7/label_availability_review.csv (+ .json summary). The approved_* columns carry the
operator's Level 7A decisions from config/label_availability_approved.json (dates, source URL, what this session
could check). Step 2 v2 files are never edited.
No network access. Run: .venv\\Scripts\\python.exe tools\\level7a_label_availability_review.py
"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEP2 = ROOT / "data/processed/groundwater_labels/step2_v2_20261210/step2_v2_label_candidates.csv"
PRIMARY = ROOT / "data/processed/groundwater_labels/nationwide/primary_labels.csv"
HISTORICAL = ROOT / "data/processed/groundwater_labels/nationwide/historical_labels.csv"
INVENTORY = ROOT / "data/audit/labels_nationwide/official_document_inventory.csv"
OUT_DIR = ROOT / "data/audit/level7"
OUT_CSV = OUT_DIR / "label_availability_review.csv"
OUT_JSON = OUT_DIR / "label_availability_review.json"
APPROVED = ROOT / "config/label_availability_approved.json"

YEARS = ("2017", "2020", "2022", "2023", "2024", "2025")
STATES = ("Kerala", "Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")
NATIONAL_REPORT = {"2017": "PNM549", "2020": "CGWB-NAT-2020", "2022": "CGWB-NAT-2022",
                   "2023": "CGWB-NAT-2023-APX", "2024": "CGWB-NAT-2024", "2025": "CGWB-NAT-2025"}
# Cover imprints found by scanning PDF pages 1-8 of every label document (pdftotext -layout).
# (doc_id, 1-based PDF page, exact text, year, month). Re-checked on every run.
IMPRINTS = (
    ("PNM549", 1, "July 2019", 2019, 7),
    ("CGWB-NAT-2020", 2, "June, 2021", 2021, 6),
    ("CGWB-NAT-2022", 3, "October, 2022", 2022, 10),
    ("CGWB-NAT-2023-APX", 3, "March, 2024", 2024, 3),
    ("CGWB-NAT-2024", 3, "December, 2024", 2024, 12),
    ("CGWB-NAT-2025", 3, "November, 2025", 2025, 11),
    ("PNM1288", 1, "December 2023", 2023, 12),
    ("MP-2025", 1, "December, 2025", 2025, 12),
    ("OD-2023", 1, "January, 2024", 2024, 1),
    ("OD-2024", 1, "January, 2025", 2025, 1),
    ("OD-2025", 1, "January, 2026", 2026, 1),
    ("RJ-2023", 1, "January, 2024", 2024, 1),
    ("RJ-2025", 1, "November 2025", 2025, 11),
    ("TN-2024", 1, "February 2025", 2025, 2),
    ("TN-2025", 1, "November 2025", 2025, 11),
)
NO_IMPRINT_FOUND = ("CGWB-BLOCK-2020", "CGWB-BLOCK-2022", "CGWB-BLOCK-2023", "CGWB-BLOCK-2024",
                    "CGWB-BLOCK-2025", "PNM299", "MP-2023", "MP-2024")


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def iso_posting(text: str) -> str:
    """'07 Jun,2023' or 'catalogue posting date 06 Jun,2023' -> '2023-06-07'."""
    m = re.search(r"(\d{1,2}) ([A-Za-z]{3}),\s*(\d{4})", text or "")
    if not m:
        return ""
    return dt.datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%d %b %Y").date().isoformat()


def month_end(year: int, month: int) -> str:
    return dt.date(year, month, calendar.monthrange(year, month)[1]).isoformat()


def first_target_year(date: str) -> str:
    """Smallest target year T with date <= C(T) = 31 March T-1 (ADR-0017)."""
    if not date:
        return ""
    d = dt.date.fromisoformat(date)
    t = d.year + 1 if d <= dt.date(d.year, 3, 31) else d.year + 2
    return str(t)


def counts(values) -> str:
    c = Counter(v or "NA" for v in values)
    return "; ".join(f"{k} ({n})" for k, n in sorted(c.items()))


def pdftotext() -> str:
    tool = shutil.which("pdftotext") or "C:/Program Files/Git/mingw64/bin/pdftotext.exe"
    if not Path(tool).exists() and not shutil.which(tool):
        sys.exit("pdftotext not found (expected with Git for Windows)")
    return tool


def verify_imprints(inv: dict[str, dict]) -> dict[str, dict]:
    tool = pdftotext()
    found = {}
    for doc, page, text, year, month in IMPRINTS:
        pdf = ROOT / inv[doc]["file_path"].replace("\\", "/")
        page_text = subprocess.run([tool, "-q", "-layout", "-f", str(page), "-l", str(page), str(pdf), "-"],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        if text not in re.sub(r"[ \t]+", " ", page_text):
            sys.exit(f"imprint check failed: '{text}' not on PDF page {page} of {doc}")
        found[doc] = {"page": page, "text": text, "date": month_end(year, month)}
    return found


def main() -> int:
    inv = {r["doc_id"]: r for r in read_csv(INVENTORY)}
    imprints = verify_imprints(inv)
    step2 = read_csv(STEP2)
    older = [r for r in read_csv(HISTORICAL) + read_csv(PRIMARY) if r["assessment_year"] in ("2017", "2020")]

    rows = []
    for year in YEARS:
        for state in STATES:
            used = [r for r in step2 if r["assessment_year"] == year and r["state"] == state]
            base = {"assessment_year": year, "state": state, "step2_v2_rows": len(used),
                    "national_report": NATIONAL_REPORT[year]}
            nat = imprints.get(NATIONAL_REPORT[year])
            if used:
                docs = sorted({r["official_report"] for r in used})
                evidence = [f"{d} PDF p{imprints[d]['page']} '{imprints[d]['text']}'" for d in docs if d in imprints]
                if nat and NATIONAL_REPORT[year] not in docs:
                    evidence.append(f"{NATIONAL_REPORT[year]} PDF p{nat['page']} '{nat['text']}' (national report)")
                imprint_dates = [imprints[d]["date"] for d in docs if d in imprints] + ([nat["date"]] if nat else [])
                eva = sorted({r["earliest_verified_availability"] for r in used})
                statuses = sorted({r["publication_date_status"] for r in used})
                flag = "UNKNOWN" if any(not r["earliest_verified_availability"] or "UNKNOWN" in
                                        r["publication_date_status"].upper() for r in used) else "VERIFIED"
                note = []
                if any(iso_posting(inv[d]["publication_date"]) == "2023-06-07" for d in docs):
                    note.append("REVIEW: posting 2023-06-07 is likely a bulk re-posting, not first publication (every "
                                "2009-2022 document in the inventory carries a catalogue date of 06-20 Jun 2023; "
                                "inference); the cover imprint is earlier")
                if imprint_dates and min(imprint_dates) < min(eva):
                    note.append(f"earliest cover imprint {min(imprint_dates)} precedes the verified date; "
                                "an imprint shows the document was printed, not that it was public")
                rows.append({**base,
                             "official_reports_used": counts(r["official_report"] for r in used),
                             "label_publication_date": counts(r["label_publication_date"] for r in used),
                             "earliest_verified_availability": counts(r["earliest_verified_availability"] for r in used),
                             "publication_date_status": "; ".join(statuses),
                             "date_source": "; ".join(sorted({r["publication_date_source"] for r in used})),
                             "witness_documents": counts(r["earliest_witness_document"] for r in used),
                             "catalogue_posting_dates": "; ".join(f"{d}={iso_posting(inv[d]['publication_date'])}"
                                                                  for d in docs),
                             "source_document_sha256": "; ".join(sorted({r["source_document_sha256"] for r in used})),
                             "cover_imprint_evidence": "; ".join(evidence) or "none found on PDF pages 1-8",
                             "flag": flag,
                             "earliest_target_year_at_verified_date": first_target_year(min(eva)),
                             "proposed_date": "", "proposed_basis": "", "proposed_source_document": "",
                             "proposed_source_url": "", "proposed_source_page": "",
                             "earliest_target_year_at_proposed_date": "",
                             "alternative_earlier_date": "", "alternative_basis": "",
                             "alternative_source_document": "", "alternative_source_page": "",
                             "earliest_target_year_at_alternative_date": "",
                             "notes": "; ".join(note)})
                continue
            src = [r for r in older if r["assessment_year"] == year and r["state_name"] == state]
            docs = sorted({r["source_document_id"] for r in src})
            assert len(docs) == 1, (year, state, docs)
            d = inv[docs[0]]
            posted = iso_posting(d["publication_date"])
            pages = sorted({int(r["source_page"].lstrip("p")) for r in src})
            rows.append({**base,
                         "official_reports_used": f"not in Step 2 v2; nationwide labels from {docs[0]} ({len(src)})",
                         "label_publication_date": "UNKNOWN (not set in Step 2 v2)",
                         "earliest_verified_availability": "UNKNOWN (not set in Step 2 v2)",
                         "publication_date_status": "UNKNOWN",
                         "date_source": "none in Step 2 v2; nationwide tables carry publication_year="
                                        + counts(r["publication_year"] for r in src),
                         "witness_documents": "",
                         "catalogue_posting_dates": f"{docs[0]}={posted}",
                         "source_document_sha256": d["sha256"],
                         "cover_imprint_evidence": (f"{docs[0]}: none found on PDF pages 1-8; {NATIONAL_REPORT[year]} "
                                                    f"PDF p{nat['page']} '{nat['text']}' (national report)"),
                         "flag": "UNKNOWN",
                         "earliest_target_year_at_verified_date": "",
                         "proposed_date": posted,
                         "proposed_basis": "VERIFIED_DOCUMENT_POSTING (CGWB publication catalogue posting date of the "
                                           "label document; same rule as Step 2 v2)",
                         "proposed_source_document": f"{docs[0]}: {d['title']} (sha256 {d['sha256'][:12]}...)",
                         "proposed_source_url": d["source_url"],
                         "proposed_source_page": (f"catalogue entry {d['source_url']} (posting date); labels on "
                                                  f"PDF pages {pages[0]}-{pages[-1]}"),
                         "earliest_target_year_at_proposed_date": first_target_year(posted),
                         "alternative_earlier_date": nat["date"],
                         "alternative_basis": ("COVER_IMPRINT_ONLY: month on the cover of the same-year national report, "
                                               "taken as the last day of that month; not a posting date and not the "
                                               "block-wise table itself"),
                         "alternative_source_document": (f"{NATIONAL_REPORT[year]}: {inv[NATIONAL_REPORT[year]]['title']} "
                                                         f"(sha256 {inv[NATIONAL_REPORT[year]]['sha256'][:12]}...)"),
                         "alternative_source_page": f"PDF page {nat['page']}: '{nat['text']}'",
                         "earliest_target_year_at_alternative_date": first_target_year(nat["date"]),
                         "notes": ("every 2009-2022 document in the inventory carries a CGWB catalogue date of 06-20 Jun "
                                   "2023, which suggests a bulk re-posting (inference); no local document states the "
                                   "first-publication date. Operator must choose.")})

    approved = json.loads(APPROVED.read_text(encoding="utf-8"))["assessment_years"]
    for r in rows:
        a = approved[r["assessment_year"]]
        date = a["availability_date"]
        r["approved_availability_date"] = ("keep Step 2 v2 earliest_verified_availability" if date == "STEP2_V2"
                                           else date or "UNKNOWN (prior stays MISSING)")
        r["approved_status"] = a["status"]
        r["approved_source"] = a.get("source", a.get("note", ""))
        r["approved_source_url"] = a.get("source_url", "")
        r["approved_session_check"] = a.get("session_check", "")
        r["approved_supporting"] = "; ".join(f"{k}: {v}" for k, v in (a.get("supporting") or a.get("candidate") or {}).items())
        r["approved_replaces"] = a.get("replaces", "")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    summary = {"generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "rows": len(rows), "flag_counts": dict(Counter(r["flag"] for r in rows)),
               "unknown": [f"{r['assessment_year']} {r['state']}" for r in rows if r["flag"] == "UNKNOWN"],
               "imprints_verified": {k: v for k, v in imprints.items()},
               "documents_without_imprint_on_pages_1_8": list(NO_IMPRINT_FOUND),
               "inputs_sha256": {str(p.relative_to(ROOT)).replace("\\", "/"):
                                 hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in (STEP2, PRIMARY, HISTORICAL, INVENTORY, APPROVED)},
               "output_sha256": hashlib.sha256(OUT_CSV.read_bytes()).hexdigest(),
               "dates_changed": 0}
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("rows", "flag_counts", "output_sha256")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
