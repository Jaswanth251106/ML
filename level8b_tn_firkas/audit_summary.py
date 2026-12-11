"""Offline deterministic builder for Level 8B Tamil Nadu boundary source search audit."""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_cra_summary(raw_dir: Path) -> dict[str, Any]:
    pdf_404 = raw_dir / "cra" / "tn_gvillages.pdf.http_404.bin"
    home_html = raw_dir / "cra" / "cra_home.html"
    idx_html = raw_dir / "cra" / "cra_index_php.html"

    counts = {}
    if home_html.is_file():
        txt = home_html.read_text(encoding="utf-8", errors="replace")
        patterns = {
            "districts": r"(\d+)\s*மாவட்டங்கள்",
            "divisions": r"(\d+)\s*கோட்டங்கள்",
            "taluks": r"(\d+)\s*வட்டங்கள்",
            "firkas": r"(\d+)\s*குறுவட்டங்கள்",
            "villages": r"(\d+)\s*கிராமங்கள்",
        }
        for k, pat in patterns.items():
            m = re.search(pat, txt)
            if m:
                counts[k] = int(m.group(1))
    return {
        "pdf_url": "https://www.cra.tn.gov.in/tn_gvillages.pdf",
        "pdf_http_status": 404 if pdf_404.is_file() else None,
        "pdf_404_sha256": _sha256_file(pdf_404) if pdf_404.is_file() else None,
        "cra_home_sha256": _sha256_file(home_html) if home_html.is_file() else None,
        "cra_index_php_sha256": _sha256_file(idx_html) if idx_html.is_file() else None,
        "cra_homepage_reported_counts": counts,
        "cra_homepage_pdf_links_active": False,
    }


def _parse_tngis_summary(src_dir: Path) -> dict[str, Any]:
    layers: list[dict[str, Any]] = []
    for fn in sorted(src_dir.glob("tngis_download_list_p*.json")):
        if fn.name.endswith(".meta.json"):
            continue
        rows = json.loads(fn.read_text(encoding="utf-8", errors="replace"))
        for r in rows:
            name = str(r.get("layers", ""))
            html = str(r.get("vector files", ""))
            layers.append(
                {
                    "index": r.get("#"),
                    "layer_name": name,
                    "gated_by_check_download_auth": "check_download_auth(" in html,
                    "shapefile_urls": re.findall(r'href="(https://[^"]+)"', html),
                }
            )

    relevant_names = {
        "Block_Boundary",
        "Corporations",
        "Districts",
        "Municipality",
        "Panchayat_Village",
        "Revenue_Sub_Division_RDO_Jurisdiction",
        "Revenue_Villages_Boundary",
        "State_boundary",
        "Taluk",
        "Town_Panchayat_Boundary",
        "Urban_Local_Body_Boundary",
    }
    relevant = [x for x in layers if x["layer_name"] in relevant_names]
    firka_layers = [x["layer_name"] for x in layers if "firka" in x["layer_name"].lower()]

    admin_count_file = src_dir / "tngis_admin_count.json"
    admin_counts = json.loads(admin_count_file.read_text(encoding="utf-8", errors="replace")) if admin_count_file.is_file() else []
    wfs_404 = src_dir / "tngis_geoserver_wfs_caps.xml.http_404.bin"

    return {
        "portal_url": "https://tngis.tn.gov.in/",
        "geoserver_wfs_http_status": 404 if wfs_404.is_file() else None,
        "geoserver_wfs_404_sha256": _sha256_file(wfs_404) if wfs_404.is_file() else None,
        "total_vector_layers_listed": len(layers),
        "firka_polygon_layers_listed": firka_layers,
        "relevant_admin_vector_layers": relevant,
        "admin_table_counts": admin_counts,
        "login_captcha_otp_required_for_download": all(x["gated_by_check_download_auth"] for x in relevant) if relevant else None,
        "terms_summary": (
            "Informational purpose only; Not for legal use; cannot be shared/published in public or social media "
            "or used commercially without prior TNGIS/TNeGA approval; disclaimer states data is not yet verified "
            "and approved by authorised departments."
        ),
    }


def _parse_bharat_maps_summary(src_dir: Path) -> dict[str, Any]:
    gp_layer = json.loads((src_dir / "bm_admingp_layer3.json").read_text(encoding="utf-8"))
    gp_tn_count = json.loads((src_dir / "bm_gp_tn_count.json").read_text(encoding="utf-8"))
    matribhoomi = json.loads((src_dir / "bm_matribhoomi_svc.json").read_text(encoding="utf-8"))
    tn_matribhoomi = [
        l.get("name")
        for l in matribhoomi.get("layers", [])
        if any(k in str(l.get("name", "")).lower() for k in ("tamil", "chennai", "madurai", "coimbatore"))
    ]
    return {
        "host": "mapservice.gov.in",
        "panchayat_admingp_layer3_name": gp_layer.get("name"),
        "panchayat_admingp_layer3_description": gp_layer.get("description"),
        "panchayat_admingp_layer3_tn_count": gp_tn_count.get("count"),
        "matribhoomi_tn_layers": tn_matribhoomi,
        "has_tn_revenue_village_polygons": False,
        "has_tn_firka_polygons": False,
        "has_tn_taluk_polygons": False,
    }


def _offline_tn_label_counts(root: Path) -> dict[str, Any]:
    csv_path = root / "data" / "processed" / "groundwater_labels" / "official_labels_corrected.csv"
    by_year_type: collections.Counter[tuple[str, str]] = collections.Counter()
    by_year_type_cat: collections.Counter[tuple[str, str, str]] = collections.Counter()
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if "TAMIL" not in (r.get("state") or "").upper():
                continue
            yr = r.get("assessment_year") or ""
            if yr not in {"2022", "2023", "2024", "2025"}:
                continue
            ut = r.get("assessment_unit_type") or "UNSPECIFIED"
            cat = r.get("official_category") or ""
            by_year_type[(yr, ut)] += 1
            by_year_type_cat[(yr, ut, cat)] += 1
    return {
        "source_csv": csv_path.relative_to(root).as_posix(),
        "total_rows_2022_2025": sum(by_year_type.values()),
        "by_year_and_unit_type": [
            {"assessment_year": yr, "assessment_unit_type": ut, "rows": n}
            for (yr, ut), n in sorted(by_year_type.items())
        ],
        "by_year_unit_type_category": [
            {"assessment_year": yr, "assessment_unit_type": ut, "official_category": cat, "rows": n}
            for (yr, ut, cat), n in sorted(by_year_type_cat.items())
        ],
    }


def build_source_search_inventory(root: Path = ROOT) -> dict[str, Any]:
    raw_dir = root / "data" / "raw" / "geography" / "tamil_nadu"
    src_dir = raw_dir / "source_search"
    inventory = {
        "schema": "aquaviz.level8b.source_search_inventory.v1",
        "gate_decision": "STOPPED_AT_STEP_1_NO_LEGAL_DOWNLOADABLE_VILLAGE_OR_FIRKA_LAYER",
        "cra": _parse_cra_summary(raw_dir),
        "tngis": _parse_tngis_summary(src_dir),
        "bharat_maps": _parse_bharat_maps_summary(src_dir),
        "offline_tn_labels_waiting_for_boundaries": _offline_tn_label_counts(root),
    }
    out = root / "data" / "audit" / "level8b_tn_firkas" / "source_search_inventory.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inventory, indent=2, ensure_ascii=False), encoding="utf-8")
    return inventory


def main() -> int:
    inv = build_source_search_inventory(ROOT)
    print("GATE:", inv["gate_decision"])
    print("CRA:", inv["cra"]["pdf_http_status"], inv["cra"]["cra_homepage_reported_counts"])
    print("TNGIS:", inv["tngis"]["total_vector_layers_listed"], "firka_layers=", inv["tngis"]["firka_polygon_layers_listed"])
    print("BM GP TN count:", inv["bharat_maps"]["panchayat_admingp_layer3_tn_count"])
    print("Offline TN 2022-2025 label rows:", inv["offline_tn_labels_waiting_for_boundaries"]["total_rows_2022_2025"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
