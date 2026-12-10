"""Shared paths, small CSV helpers and the four-state label loader (read-only inputs, atomic outputs)."""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOUR_STATES = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")
OUT_REL = "data/audit/offline_followup"

INPUTS = {
    "labels_by_state_year": "data/processed/groundwater_labels/by_state_year",
    "document_inventory": "data/processed/groundwater_labels/nationwide/official_document_inventory.csv",
    "raw_extracted_labels": "data/processed/groundwater_labels/nationwide/raw_extracted_labels.csv",
    # identity columns (unit_identity_status, LGD links) are filled here, not in raw_extracted_labels
    "nationwide_corrected_labels": "data/processed/groundwater_labels/nationwide/corrected_labels.csv",
    "label_geography_crosswalk": "data/processed/geography/nationwide/label_geography_crosswalk.csv",
    "official_unit_types": "data/audit/geography_nationwide/official_unit_types.csv",
    "unit_type_document_evidence": "data/audit/m7/assessment_unit_type_evidence.csv",
    "text_dirs": ["data/interim/official_groundwater_assessments/nationwide_text",
                  "data/interim/official_groundwater_assessments/text"],
}


def letters(s: str | None) -> str:
    """Letters-only, case-folded key (used to group spellings; never to merge records)."""
    return re.sub(r"[^a-z]", "", (s or "").casefold())


def read_csv(path: Path, keep: tuple[str, ...] | None = None, where=None) -> list[dict]:
    """Stream a CSV and keep only the wanted columns of the wanted rows (keeps memory small)."""
    out = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if where is not None and not where(r):
                continue
            out.append({k: r.get(k, "") for k in keep} if keep else r)
    return out


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


def load_four_state_labels(root: Path = ROOT) -> list[dict]:
    """The finalized M6 four-state label records (12,523 at the time of writing), unchanged."""
    recs: list[dict] = []
    for f in sorted((root / INPUTS["labels_by_state_year"]).glob("*.csv")):
        recs += read_csv(f)
    return recs


_PUB = re.compile(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s*,?\s*(\d{4})")


def parse_publication_date(text: str | None) -> date | None:
    """'CGWB repository posting date 20 Feb,2024' -> 2024-02-20. None when no full date is printed."""
    m = _PUB.search(text or "")
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2).title()} {m.group(3)}", "%d %b %Y").date()
    except ValueError:
        return None


def decimals(text: str | None) -> int | None:
    """Number of printed decimal places of a numeric string; None if not numeric."""
    t = str(text or "").replace(",", "").strip()
    if not re.fullmatch(r"-?\d+(\.\d+)?", t):
        return None
    return len(t.split(".")[1]) if "." in t else 0


def num(text) -> float | None:
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
