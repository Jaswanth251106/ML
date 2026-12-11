"""Paced source search for official Tamil Nadu village/firka boundary layers and CRA village list.

Authorized hosts only:
- mapservice.gov.in (Bharat Maps / NIC) + letsencrypt.org (TLS chain completion, already cached locally)
- tngis.tn.gov.in (Tamil Nadu GIS portal)
- www.cra.tn.gov.in (TN Commissionerate of Revenue Administration: tn_gvillages.pdf)

Every response is archived unchanged under data/raw/geography/tamil_nadu/ with SHA-256 and .meta.json.
Existing archived files are never overwritten.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from level4_geography.src.georef_registry import GeoRegistry, utcnow  # noqa: E402
from level4_geography.src.official_boundary_sources import AccessRefused, Fetcher, sha256_bytes  # noqa: E402

ALLOWED_HOSTS = [
    "mapservice.gov.in",
    "tngis.tn.gov.in",
    "www.cra.tn.gov.in",
    "letsencrypt.org",
    "cms.tn.gov.in",  # user-provided TN WRD G.O. (2026-12-11)
]
CHAIN_CERT_URL = "https://letsencrypt.org/certs/gen-y/root-yr-by-x1.pem"
CHAIN_CERT_SHA256_DER = "072639d0b140d5bffae16ad9c3f6cc6086040621f51ee61a6d46a8915c07cf76"


def build_net_config(min_interval_seconds: float = 3.0) -> dict[str, Any]:
    return {
        "user_agent": "Mozilla/5.0 (compatible; AquaViz-Level8B-TN-Firkas/1.0)",
        "min_interval_seconds": min_interval_seconds,
        "timeout_seconds": 60,
        "attempts": 2,
        "allowed_hosts": list(ALLOWED_HOSTS),
        "tls_chain_completion": {
            "url": CHAIN_CERT_URL,
            "expected_sha256_der": CHAIN_CERT_SHA256_DER,
            "applies_to_hosts": ["mapservice.gov.in"],
        },
    }


def make_fetcher(root: Path = ROOT, min_interval_seconds: float = 3.0) -> Fetcher:
    raw_root = root / "data" / "raw" / "geography"
    ckpt = root / "data" / "checkpoints" / "level8b_tn_firkas.sqlite"
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    reg = GeoRegistry(ckpt)
    return Fetcher(build_net_config(min_interval_seconds=min_interval_seconds), reg, raw_root, print)


def probe_raw(fetcher: Fetcher, resource_id: str, url: str, rel_path: str, form: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fetch a URL once via Fetcher; if non-200 or network error, still record metadata without failing the batch."""
    host = urllib.parse.urlparse(url).hostname
    if host not in fetcher.allowed:
        raise AccessRefused(f"Host {host!r} is outside Level 8B allowlist")
    path = fetcher.raw_dir / rel_path
    done = fetcher.reg.resource(resource_id)
    if done and done["status"] == "STORED" and path.is_file() and sha256_bytes(path.read_bytes()) == done["sha256"]:
        return {
            "resource_id": resource_id,
            "url": url,
            "status": "PRESENT_UNCHANGED",
            "http_status": 200,
            "bytes": path.stat().st_size,
            "sha256": done["sha256"],
            "file_path": path.as_posix(),
        }
    if path.exists():
        # Never overwrite an existing raw file
        data = path.read_bytes()
        return {
            "resource_id": resource_id,
            "url": url,
            "status": "EXISTING_FILE_PRESERVED",
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "file_path": path.as_posix(),
        }
    try:
        ctx = fetcher._context_for(host)
        status, headers, body, final_url = fetcher._request(url, form, ctx)
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
        fetcher.reg.upsert_resource(
            resource_id, url=url, params=json.dumps(form), status="ERROR", file_path=None, sha256=None, retrieved_utc=utcnow()
        )
        return {"resource_id": resource_id, "url": url, "status": "ERROR", "error": err}

    if status == 200:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        fetcher._write_meta(path, url, form, status, headers, body, final_url)
        digest = sha256_bytes(body)
        fetcher.reg.upsert_resource(
            resource_id,
            url=url,
            params=json.dumps(form),
            status="STORED",
            file_path=path.as_posix(),
            sha256=digest,
            retrieved_utc=utcnow(),
        )
        return {
            "resource_id": resource_id,
            "url": url,
            "final_url": final_url,
            "status": "DOWNLOADED",
            "http_status": status,
            "content_type": headers.get("Content-Type") or headers.get("content-type"),
            "bytes": len(body),
            "sha256": digest,
            "file_path": path.as_posix(),
        }

    # Archive non-200 evidence too cleanly for audit (never overwrite)
    err_path = path.with_name(path.name + f".http_{status}.bin")
    if not err_path.exists():
        err_path.parent.mkdir(parents=True, exist_ok=True)
        err_path.write_bytes(body)
        fetcher._write_meta(err_path, url, form, status, headers, body, final_url)
    fetcher.reg.upsert_resource(
        resource_id,
        url=url,
        params=json.dumps(form),
        status=f"HTTP_{status}",
        file_path=err_path.as_posix(),
        sha256=sha256_bytes(body),
        retrieved_utc=utcnow(),
    )
    return {
        "resource_id": resource_id,
        "url": url,
        "final_url": final_url,
        "status": f"HTTP_{status}",
        "http_status": status,
        "content_type": headers.get("Content-Type") or headers.get("content-type"),
        "bytes": len(body),
        "sha256": sha256_bytes(body),
        "file_path": err_path.as_posix(),
    }


def run_source_search(root: Path = ROOT, phase: str = "initial") -> dict[str, Any]:
    fetcher = make_fetcher(root)
    initial_probes = [
        # 1. CRA Tamil Nadu official village/firka/taluk PDF
        ("CRA:tn_gvillages_pdf", "https://www.cra.tn.gov.in/tn_gvillages.pdf", "tamil_nadu/cra/tn_gvillages.pdf"),
        # 2. Bharat Maps NIC catalogs & service metadata
        ("BM:gismapservice_root", "https://mapservice.gov.in/gismapservice/rest/services?f=json", "tamil_nadu/source_search/bm_gismapservice_root.json"),
        ("BM:gismapservice_bharatmapservice", "https://mapservice.gov.in/gismapservice/rest/services/BharatMapService?f=json", "tamil_nadu/source_search/bm_bharatmapservice_folder.json"),
        ("BM:serv176_root", "https://mapservice.gov.in/mapserviceserv176/rest/services?f=json", "tamil_nadu/source_search/bm_serv176_root.json"),
        ("BM:serv176_panchayat", "https://mapservice.gov.in/mapserviceserv176/rest/services/Panchayat?f=json", "tamil_nadu/source_search/bm_serv176_panchayat_folder.json"),
        ("BM:admin_boundary_district_svc", "https://mapservice.gov.in/gismapservice/rest/services/BharatMapService/Admin_Boundary_District/MapServer?f=json", "tamil_nadu/source_search/bm_admin_boundary_district_svc.json"),
        # 3. TNGIS public landing + OGC WFS check
        ("TNGIS:home", "https://tngis.tn.gov.in/", "tamil_nadu/source_search/tngis_home.html"),
        ("TNGIS:geoserver_wfs_caps", "https://tngis.tn.gov.in/geoserver/ows?service=WFS&request=GetCapabilities", "tamil_nadu/source_search/tngis_geoserver_wfs_caps.xml"),
    ]
    followup_probes = [
        # CRA landing page to check if tn_gvillages.pdf moved or was renamed
        ("CRA:home", "https://www.cra.tn.gov.in/", "tamil_nadu/cra/cra_home.html"),
        # TNGIS public terms, downloads, data, api pages
        ("TNGIS:translation_js", "https://tngis.tn.gov.in/assets/lang/translation.js", "tamil_nadu/source_search/tngis_translation.js"),
        ("TNGIS:downloads", "https://tngis.tn.gov.in/downloads.html", "tamil_nadu/source_search/tngis_downloads.html"),
        ("TNGIS:data", "https://tngis.tn.gov.in/data.html", "tamil_nadu/source_search/tngis_data.html"),
        ("TNGIS:api", "https://tngis.tn.gov.in/api.html", "tamil_nadu/source_search/tngis_api.html"),
        # Bharat Maps NIC Panchayat & village candidate folders/services
        ("BM:panchayat_admin_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/Panchayat/panchayat_admin/MapServer?f=json", "tamil_nadu/source_search/bm_panchayat_admin_svc.json"),
        ("BM:admingp_layer3", "https://mapservice.gov.in/mapserviceserv176/rest/services/Panchayat/AdminGPHierarchy/MapServer/3?f=json", "tamil_nadu/source_search/bm_admingp_layer3.json"),
        ("BM:grammanchitra_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/GramManchitra?f=json", "tamil_nadu/source_search/bm_grammanchitra_folder.json"),
        ("BM:matribhoomi_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/Matribhoomi?f=json", "tamil_nadu/source_search/bm_matribhoomi_folder.json"),
        ("BM:jalshakti_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/JalShakti?f=json", "tamil_nadu/source_search/bm_jalshakti_folder.json"),
        ("BM:svamitva_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/svamitva?f=json", "tamil_nadu/source_search/bm_svamitva_folder.json"),
        ("BM:fsi_admin_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/FSI_Admin?f=json", "tamil_nadu/source_search/bm_fsi_admin_folder.json"),
        ("BM:cpc_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/CPC?f=json", "tamil_nadu/source_search/bm_cpc_folder.json"),
    ]
    inspect2_probes = [
        # TNGIS JS scripts powering downloads.html / api.html
        ("TNGIS:downloads_js", "https://tngis.tn.gov.in/assets/lang/downloads.js", "tamil_nadu/source_search/tngis_downloads.js"),
        ("TNGIS:api_js", "https://tngis.tn.gov.in/assets/lang/api.js", "tamil_nadu/source_search/tngis_api.js"),
        ("TNGIS:custom_js", "https://tngis.tn.gov.in/assets/js/custom.js", "tamil_nadu/source_search/tngis_custom.js"),
        ("TNGIS:main_js", "https://tngis.tn.gov.in/assets/js/main.js", "tamil_nadu/source_search/tngis_main.js"),
        # CRA pages linked on cra_home.html
        ("CRA:firka_adm", "https://www.cra.tn.gov.in/firka_adm_t.php", "tamil_nadu/cra/firka_adm_t.html"),
        ("CRA:village_admn", "https://www.cra.tn.gov.in/village_admn_t.php", "tamil_nadu/cra/village_admn_t.html"),
        ("CRA:taluk_level", "https://www.cra.tn.gov.in/taluk_level_t.php", "tamil_nadu/cra/taluk_level_t.html"),
        # Remaining Bharat Maps NIC MapServers
        ("BM:matribhoomi_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/Matribhoomi/Matribhoomi/MapServer?f=json", "tamil_nadu/source_search/bm_matribhoomi_svc.json"),
        ("BM:matribhoomi_theme_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/Matribhoomi/MatribhoomiTheme/MapServer?f=json", "tamil_nadu/source_search/bm_matribhoomi_theme_svc.json"),
        ("BM:jalshakti_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/JalShakti/JalshaktiEditing/MapServer?f=json", "tamil_nadu/source_search/bm_jalshakti_svc.json"),
        ("BM:svamitva_asp_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/svamitva/Aspirational_Blocks/MapServer?f=json", "tamil_nadu/source_search/bm_svamitva_asp_svc.json"),
        ("BM:india_boundary_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/India_Boundary/MapServer?f=json", "tamil_nadu/source_search/bm_india_boundary_svc.json"),
        ("BM:cpc_svc_check", "https://mapservice.gov.in/mapserviceserv176/rest/services/NetworkDataSet?f=json", "tamil_nadu/source_search/bm_networkdataset_folder.json"),
        ("BM:grammanchitra_mp", "https://mapservice.gov.in/mapserviceserv176/rest/services/GramManchitra/MP/MapServer?f=json", "tamil_nadu/source_search/bm_grammanchitra_mp_svc.json", None),
    ]
    inspect3_probes = [
        # TNGIS public catalog API (no auth required for listing layer metadata; downloads themselves require login)
        ("TNGIS:download_list_p0", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p0.json", {"downloadVector_offset": "0", "query": "", "case": "getdownloadData"}),
        ("TNGIS:download_list_village", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_village.json", {"downloadVector_offset": "0", "query": "Village", "case": "getdownloadData"}),
        ("TNGIS:download_list_firka", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_firka.json", {"downloadVector_offset": "0", "query": "Firka", "case": "getdownloadData"}),
        ("TNGIS:api_list_p0", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_api_list_p0.json", {"api_offset": "0", "case": "getapiDetails"}),
        # CRA English index check
        ("CRA:index_php", "https://www.cra.tn.gov.in/index.php", "tamil_nadu/cra/cra_index_php.html", None),
        # Remaining Bharat Maps serv176 folders
        ("BM:cpc_folder_real", "https://mapservice.gov.in/mapserviceserv176/rest/services/CPC?f=json", "tamil_nadu/source_search/bm_cpc_folder_real.json", None),
        ("BM:gharauni_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/Gharauni?f=json", "tamil_nadu/source_search/bm_gharauni_folder.json", None),
        ("BM:pmayg_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/PMAYG?f=json", "tamil_nadu/source_search/bm_pmayg_folder.json", None),
        ("BM:vibrantvillage_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/VibrantVillage?f=json", "tamil_nadu/source_search/bm_vibrantvillage_folder.json", None),
        ("BM:parivesh_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/parivesh?f=json", "tamil_nadu/source_search/bm_parivesh_folder.json", None),
        ("BM:swaas_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/swaas?f=json", "tamil_nadu/source_search/bm_swaas_folder.json", None),
        ("BM:utilities_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/Utilities?f=json", "tamil_nadu/source_search/bm_utilities_folder.json", None),
        ("BM:rec_folder", "https://mapservice.gov.in/mapserviceserv176/rest/services/REC?f=json", "tamil_nadu/source_search/bm_rec_folder.json", None),
    ]
    inspect4_probes = [
        # Remaining pages of TNGIS public layer catalog (128 layers total, 20 per page)
        ("TNGIS:download_list_p20", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p20.json", {"downloadVector_offset": "20", "query": "", "case": "getdownloadData"}),
        ("TNGIS:download_list_p40", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p40.json", {"downloadVector_offset": "40", "query": "", "case": "getdownloadData"}),
        ("TNGIS:download_list_p60", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p60.json", {"downloadVector_offset": "60", "query": "", "case": "getdownloadData"}),
        ("TNGIS:download_list_p80", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p80.json", {"downloadVector_offset": "80", "query": "", "case": "getdownloadData"}),
        ("TNGIS:download_list_p100", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p100.json", {"downloadVector_offset": "100", "query": "", "case": "getdownloadData"}),
        ("TNGIS:download_list_p120", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_download_list_p120.json", {"downloadVector_offset": "120", "query": "", "case": "getdownloadData"}),
        # Remaining Bharat Maps NIC MapServers metadata
        ("BM:swaas_admin17_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/swaas/admin17new/MapServer?f=json", "tamil_nadu/source_search/bm_swaas_admin17_svc.json", None),
        ("BM:swaas_panchayat_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/swaas/panchayat_data/MapServer?f=json", "tamil_nadu/source_search/bm_swaas_panchayat_svc.json", None),
        ("BM:pmayg_n_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/PMAYG/PMAYG_N/MapServer?f=json", "tamil_nadu/source_search/bm_pmayg_n_svc.json", None),
        ("BM:vibrantvillage_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/VibrantVillage/VibrantVillage/MapServer?f=json", "tamil_nadu/source_search/bm_vibrantvillage_svc.json", None),
        ("BM:rec_svc", "https://mapservice.gov.in/mapserviceserv176/rest/services/REC/REC/MapServer?f=json", "tamil_nadu/source_search/bm_rec_svc.json", None),
    ]
    inspect5_probes = [
        # TNGIS data.html layer metadata (department, availability, API availability)
        ("TNGIS:data_view_village", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_data_view_village.json", {"filter_type": "", "filter_value": "", "dataView_offset": "0", "query": "Revenue", "case": "getdataView"}),
        ("TNGIS:data_view_taluk", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_data_view_taluk.json", {"filter_type": "", "filter_value": "", "dataView_offset": "0", "query": "Taluk", "case": "getdataView"}),
        ("TNGIS:admin_count", "https://tngis.tn.gov.in/tngis_api/api/api_results.php", "tamil_nadu/source_search/tngis_admin_count.json", {"case": "getAdminCount"}),
        # Bharat Maps Layer 3 (Gram Panchayat) TN count check (confirm GP != 16,744 Revenue Villages)
        ("BM:gp_tn_count", "https://mapservice.gov.in/mapserviceserv176/rest/services/Panchayat/AdminGPHierarchy/MapServer/3/query?where=STNAME%3D%27TAMIL%20NADU%27&returnCountOnly=true&f=json", "tamil_nadu/source_search/bm_gp_tn_count.json", None),
    ]
    admin_tables_probes = [
        # Public homepage carousel links (#admin_owl in tngis_main.js L1390-1398; no auth gate)
        ("TNGIS:firka_master_xlsx", "https://tngis.tn.gov.in/apps/tngis-redesign/assets/download/excel/firka_master.xlsx", "tamil_nadu/tngis_tables/firka_master.xlsx", None),
        ("TNGIS:revenue_village_xlsx", "https://tngis.tn.gov.in/apps/tngis-redesign/assets/download/excel/revenue_village.xlsx", "tamil_nadu/tngis_tables/revenue_village.xlsx", None),
        ("TNGIS:taluk_xlsx", "https://tngis.tn.gov.in/apps/tngis-redesign/assets/download/excel/Taluk.xlsx", "tamil_nadu/tngis_tables/Taluk.xlsx", None),
    ]
    cms_go_probes = [
        # User-supplied Tamil Nadu WRD G.O.(Ms) No. 15 / 2023 PDF
        ("CMS:wrd_e_15_2023_pdf", "https://cms.tn.gov.in/cms_migrated/document/GO/wrd_e_15_2023.pdf", "tamil_nadu/cms_go/wrd_e_15_2023.pdf", None),
    ]
    if phase == "initial":
        probes = initial_probes
    elif phase == "followups":
        probes = followup_probes
    elif phase == "inspect2":
        probes = inspect2_probes
    elif phase == "inspect3":
        probes = inspect3_probes
    elif phase == "inspect4":
        probes = inspect4_probes
    elif phase == "inspect5":
        probes = inspect5_probes
    elif phase == "admin_tables":
        probes = admin_tables_probes
    elif phase == "cms_go":
        probes = cms_go_probes
    else:
        probes = (
            initial_probes
            + followup_probes
            + inspect2_probes
            + inspect3_probes
            + inspect4_probes
            + inspect5_probes
            + admin_tables_probes
            + cms_go_probes
        )

    results = []
    for item in probes:
        rid, url, rel = item[0], item[1], item[2]
        form = item[3] if len(item) > 3 else None
        res = probe_raw(fetcher, rid, url, rel, form=form)
        print(f"{rid}: {res.get('status')} bytes={res.get('bytes')} err={res.get('error', '')}")
        results.append(res)

    out_dir = root / "data" / "audit" / "level8b_tn_firkas"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"checked_utc": utcnow(), "phase": phase, "allowed_hosts": ALLOWED_HOSTS, "probes": results}
    (out_dir / f"source_search_probes_{phase}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Level 8B Tamil Nadu boundary source search")
    parser.add_argument("--phase", choices=("initial", "followups", "inspect2", "inspect3", "inspect4", "inspect5", "admin_tables", "cms_go", "all"), default="initial")
    args = parser.parse_args()
    run_source_search(ROOT, phase=args.phase)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
