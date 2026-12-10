r"""Validate finalized label CSVs (read-only) and write a summary under data/audit/offline_preparation/.
    .venv\Scripts\python.exe -B -m offline_preparation.labels.run_validation
"""
from __future__ import annotations

import csv
import glob
import json
from collections import Counter
from pathlib import Path

from . import evidence as E

ROOT = Path(__file__).resolve().parents[2]
STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")
OUT = ROOT / "data/audit/offline_preparation"


def main() -> int:
    recs = []
    for f in sorted(glob.glob(str(ROOT / "data/processed/groundwater_labels/by_state_year/*.csv"))):
        with open(f, encoding="utf-8", newline="") as fh:
            recs += [r for r in csv.DictReader(fh) if r["state"] in STATES]
    src_ok, indep = set(), set()
    ver = ROOT / "data/audit/labels_nationwide/independent_verification/verified_label_eligibility.csv"
    with open(ver, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["source_row_check"] == "PASS":
                src_ok.add(r["record_id"])
            if r["verified_eligibility"] == "VERIFIED_FOUR_CLASS":
                indep.add(r["record_id"])
    findings = [f for r in recs for f in E.validate_record(r)] + E.duplicates_and_conflicts(recs) + E.district_spelling_variants(recs)
    ladder = Counter(E.rung(r, findings, src_ok, indep) for r in recs)
    four, other = E.split_exceptional(recs)
    summary = {"records_checked": len(recs), "four_class": len(four), "exceptional_preserved_apart": dict(Counter(r["official_category"] for r in other)),
               "findings_by_code": dict(Counter(f.code for f in findings)),
               "ladder_rungs": dict(ladder), "by_state_unit_type": {s: dict(Counter(r["assessment_unit_type"] or "(blank)" for r in recs if r["state"] == s)) for s in STATES},
               "note": "Rungs above SOURCE_CHECKED come only from the independent verification file; APPROVED_FOR_TRAINING is never granted here."}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "label_validation_summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    with open(OUT / "label_validation_findings.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["record_id", "code", "severity", "detail"])
        w.writerows([(f.record_id, f.code, f.severity, f.detail) for f in findings])
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
