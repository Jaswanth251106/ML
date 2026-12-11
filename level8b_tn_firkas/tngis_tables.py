"""Read-only offline inspection of TNGIS public master Excel tables (no geometry redistribution)."""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_MAIN_T = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"
_REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def _col_idx(ref: str) -> int:
    n = 0
    m = re.match(r"([A-Z]+)", ref)
    if not m:
        return 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().upper())


def read_xlsx_sheets(path: Path) -> dict[str, list[list[str]]]:
    """Read all worksheets from an .xlsx file using Python stdlib only."""
    with zipfile.ZipFile(path) as z:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("a:si", _NS):
                shared.append("".join(t.text or "" for t in si.iter(_MAIN_T)))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = [(s.attrib.get("name", ""), s.attrib.get(_REL_ID, "")) for s in wb.findall(".//a:sheet", _NS)]
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        rid_to_target = {r.attrib["Id"]: r.attrib["Target"].lstrip("/") for r in rels}
        out: dict[str, list[list[str]]] = {}
        for sname, rid in sheets:
            target = rid_to_target[rid]
            if not target.startswith("xl/"):
                target = "xl/" + target
            sroot = ET.fromstring(z.read(target))
            rows: list[list[str]] = []
            for row in sroot.findall(".//a:sheetData/a:row", _NS):
                vals: dict[int, str] = {}
                for c in row.findall("a:c", _NS):
                    idx = _col_idx(c.attrib["r"])
                    t = c.attrib.get("t", "")
                    v = c.find("a:v", _NS)
                    isel = c.find("a:is", _NS)
                    if t == "s" and v is not None:
                        vals[idx] = shared[int(v.text or "0")]
                    elif t == "inlineStr" and isel is not None:
                        vals[idx] = "".join(x.text or "" for x in isel.iter(_MAIN_T))
                    elif v is not None and v.text is not None:
                        vals[idx] = v.text
                if vals:
                    mx = max(vals) + 1
                    rows.append([vals.get(i, "") for i in range(mx)])
            out[sname] = rows
        return out


def summarize_tngis_tables(root: Path = ROOT) -> dict[str, Any]:
    """Compute schema, counts, taluk differences, and TN GEC label overlap from archived TNGIS Excel files."""
    tdir = root / "data" / "raw" / "geography" / "tamil_nadu" / "tngis_tables"
    firka_path = tdir / "firka_master.xlsx"
    rv_path = tdir / "revenue_village.xlsx"
    taluk_path = tdir / "Taluk.xlsx"

    firka_sheets = read_xlsx_sheets(firka_path)
    firka_sheet_name = next(iter(firka_sheets))
    f_raw = firka_sheets[firka_sheet_name]
    f_data = [r + [""] * (15 - len(r)) for r in f_raw[2:]]

    taluk_sheets = read_xlsx_sheets(taluk_path)
    t_raw = taluk_sheets[next(iter(taluk_sheets))]
    t_data = [r + [""] * (9 - len(r)) for r in t_raw[1:]]

    rv_sheets = read_xlsx_sheets(rv_path)
    rv_s1 = rv_sheets.get("Sheet1", [])
    rv_s2 = rv_sheets.get("Sheet2", [])

    dists = {(r[0].strip(), r[1].strip(), _norm(r[2])) for r in f_data}
    taluks = {(r[1].strip(), r[4].strip(), _norm(r[5])) for r in f_data}
    firkas_code = {(r[1].strip(), r[4].strip(), r[9].strip(), _norm(r[10])) for r in f_data}
    firkas_name = {(_norm(r[2]), _norm(r[5]), _norm(r[10])) for r in f_data}
    vill_lgd = {r[7].strip() for r in f_data if r[7].strip()}
    empty_firka = sum(1 for r in f_data if not r[10].strip())

    fm_taluk_keys = {(r[1].strip(), r[4].strip()): (_norm(r[2]), _norm(r[5])) for r in f_data}
    tk_taluk_keys = {(r[1].strip(), r[5].strip()): (_norm(r[3]), _norm(r[7])) for r in t_data}
    missing_vs_taluk = [
        {"district": v[0], "taluk": v[1], "dist_lgd": k[0], "taluk_lgd": k[1]}
        for k, v in sorted(tk_taluk_keys.items(), key=lambda kv: (kv[1][0], kv[1][1]))
        if k not in fm_taluk_keys
    ]
    extra_vs_taluk = [
        {"district": v[0], "taluk": v[1], "dist_lgd": k[0], "taluk_lgd": k[1]}
        for k, v in sorted(fm_taluk_keys.items(), key=lambda kv: (kv[1][0], kv[1][1]))
        if k not in tk_taluk_keys
    ]

    firka_by_dist: dict[str, set[str]] = collections.defaultdict(set)
    for d, _, fn in firkas_name:
        firka_by_dist[d].add(fn)
    taluk_by_dist: dict[str, set[str]] = collections.defaultdict(set)
    for r in t_data:
        taluk_by_dist[_norm(r[3])].add(_norm(r[7]))

    lbl_path = root / "data" / "processed" / "groundwater_labels" / "official_labels_corrected.csv"
    with lbl_path.open(encoding="utf-8-sig", newline="") as f:
        tn_rows = [
            r
            for r in csv.DictReader(f)
            if "TAMIL" in (r.get("state") or "").upper() and r.get("assessment_year") in {"2022", "2023", "2024", "2025"}
        ]
    groups: dict[tuple[str, str], list[dict[str, str]]] = collections.defaultdict(list)
    for r in tn_rows:
        groups[(r["assessment_year"], r["assessment_unit_type"] or "UNSPECIFIED")].append(r)

    label_overlap = []
    for (yr, ut), subset in sorted(groups.items()):
        hit_f = sum(1 for r in subset if _norm(r["assessment_unit_name"]) in firka_by_dist.get(_norm(r["district"]), set()))
        hit_t = sum(1 for r in subset if _norm(r["assessment_unit_name"]) in taluk_by_dist.get(_norm(r["district"]), set()))
        label_overlap.append(
            {
                "assessment_year": yr,
                "assessment_unit_type": ut,
                "label_rows": len(subset),
                "exact_dist_name_in_firka_master_firkas": hit_f,
                "exact_dist_name_in_taluk_xlsx": hit_t,
            }
        )

    summary = {
        "schema": "aquaviz.level8b.tngis_master_tables_summary.v1",
        "files": {
            "firka_master.xlsx": {
                "sha256": hashlib.sha256(firka_path.read_bytes()).hexdigest(),
                "bytes": firka_path.stat().st_size,
                "sheet_name": firka_sheet_name,
                "data_rows": len(f_data),
                "unique_districts": len(dists),
                "unique_taluks": len(taluks),
                "unique_firkas_by_taluk_code": len(firkas_code),
                "unique_firkas_by_dist_taluk_name": len(firkas_name),
                "unique_village_lgd_codes": len(vill_lgd),
                "empty_firka_name_rows": empty_firka,
                "has_polygon_geometry": False,
            },
            "Taluk.xlsx": {
                "sha256": hashlib.sha256(taluk_path.read_bytes()).hexdigest(),
                "bytes": taluk_path.stat().st_size,
                "data_rows": len(t_data),
                "has_polygon_geometry": False,
            },
            "revenue_village.xlsx": {
                "sha256": hashlib.sha256(rv_path.read_bytes()).hexdigest(),
                "bytes": rv_path.stat().st_size,
                "sheet1_data_rows": max(0, len(rv_s1) - 1),
                "sheet2_updated_codes_rows": max(0, len(rv_s2) - 1),
                "has_polygon_geometry": False,
            },
        },
        "taluk_comparison": {
            "in_taluk_xlsx_missing_from_firka_master_count": len(missing_vs_taluk),
            "in_taluk_xlsx_missing_from_firka_master": missing_vs_taluk,
            "in_firka_master_missing_from_taluk_xlsx_count": len(extra_vs_taluk),
            "in_firka_master_missing_from_taluk_xlsx": extra_vs_taluk,
        },
        "tn_label_exact_string_overlap_before_normalization": label_overlap,
    }
    out = root / "data" / "audit" / "level8b_tn_firkas" / "tngis_master_tables_summary.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main() -> int:
    s = summarize_tngis_tables(ROOT)
    fm = s["files"]["firka_master.xlsx"]
    print(
        f"firka_master: rows={fm['data_rows']} dists={fm['unique_districts']} "
        f"taluks={fm['unique_taluks']} firkas={fm['unique_firkas_by_taluk_code']} "
        f"villages={fm['unique_village_lgd_codes']}"
    )
    print(f"Taluk.xlsx rows={s['files']['Taluk.xlsx']['data_rows']}, missing_in_fm={s['taluk_comparison']['in_taluk_xlsx_missing_from_firka_master_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
