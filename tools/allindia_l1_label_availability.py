"""ALL-INDIA Level 1 — label availability for every state and assessment year 2017-2025 (offline, read-only).

    .venv\\Scripts\\python.exe -B tools\\allindia_l1_label_availability.py

Rule (fail-closed, same evidence standard as ADR-0019 and Step 2 v2):
- 2017 / 2020 / 2022: the operator-approved national date in config/label_availability_approved.json applies to
  every state (UNKNOWN stays UNKNOWN). 2018, 2019 and 2021 have no national assessment.
- 2023-2025: a state-year date is the earliest verified catalogue posting of ONE document that prints the
  category of every unit (normalized name) that the national block-wise table lists for the state (a complete state
  document); otherwise the national block-wise posting. A partial state document never sets the date, so no unit
  gets a date earlier than its own publication.
- A state absent from the national block-wise table for a year is UNKNOWN.

Writes data/audit/allindia_l1/label_availability_allindia.csv and prints the JSON block that
config/label_availability_approved.json carries under "allindia_state_year".
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAT = ROOT / "data/processed/groundwater_labels/nationwide"
CONFIG = ROOT / "config/label_availability_approved.json"
OUT = ROOT / "data/audit/allindia_l1/label_availability_allindia.csv"
YEARS = range(2017, 2026)
NO_ASSESSMENT = {2018, 2019, 2021}


def posting(text: str) -> str | None:
    m = re.search(r"(\d{1,2}) (\w{3}),\s*(\d{4})", text or "")
    return datetime.strptime(" ".join(m.groups()), "%d %b %Y").date().isoformat() if m else None


def state_year_dates(rows, inventory, approved) -> list[dict]:
    """rows: (year, state, doc_id, unit_name); inventory: doc_id -> posting date; approved: year -> date."""
    units = defaultdict(lambda: defaultdict(set))                       # (year, state) -> doc -> unit names
    for y, s, d, u in rows:
        units[(y, s)][d].add(u)
    states = sorted({s for _, s in units})
    out = []
    for y in YEARS:
        for s in states:
            rec = {"assessment_year": y, "state": s}
            if y in NO_ASSESSMENT:
                rec.update(availability_date="", status="NO_NATIONAL_ASSESSMENT", evidence="")
            elif y < 2023:
                a = approved[str(y)]
                rec.update(availability_date=a["availability_date"] or "", status=a["status"],
                           evidence=a.get("source", a.get("note", "")))
            else:
                docs = units.get((y, s), {})
                nat = f"CGWB-BLOCK-{y}"
                if nat not in docs:
                    rec.update(availability_date="", status="UNKNOWN_NOT_IN_NATIONAL_BLOCKWISE",
                               evidence=";".join(sorted(docs)))
                else:
                    best = (inventory[nat], nat, "NATIONAL_BLOCKWISE_POSTING")
                    for d, n in docs.items():
                        if d != nat and n >= docs[nat] and inventory.get(d) and inventory[d] < best[0]:
                            best = (inventory[d], d, "COMPLETE_STATE_DOCUMENT_POSTING")
                    rec.update(availability_date=best[0], status=best[2],
                               evidence=f"{best[1]} ({len(docs[best[1]])} units; national {len(docs[nat])})")
            out.append(rec)
    return out


def main() -> int:
    approved = json.loads(CONFIG.read_text(encoding="utf-8"))["assessment_years"]
    with (NAT / "official_document_inventory.csv").open(encoding="utf-8", newline="") as f:
        inventory = {r["doc_id"]: posting(r["publication_date"]) for r in csv.DictReader(f)}
    with (NAT / "corrected_labels.csv").open(encoding="utf-8", newline="") as f:
        rows = [(int(r["assessment_year"]), r["state_name"], r["source_document_id"],
                 r["assessment_unit_name_normalized"]) for r in csv.DictReader(f)
                if r["category_normalized"] and r["assessment_year"].isdigit()]
    recs = state_year_dates(rows, inventory, approved)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(recs[0]))
        w.writeheader()
        w.writerows(recs)
    block = defaultdict(dict)
    for r in recs:
        block[str(r["assessment_year"])][r["state"]] = {"date": r["availability_date"] or None,
                                                       "status": r["status"], "evidence": r["evidence"]}
    print(json.dumps(block, indent=1, ensure_ascii=False))
    print(f"wrote {OUT} ({len(recs)} state-years)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
