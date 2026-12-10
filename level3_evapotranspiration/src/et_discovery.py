"""Evidence-backed ET district/agency discovery and source registry builder.

India-WRIS's /DataSet/DataSetList lists only station datasets and has no ET code, and the
master geographic endpoints (/masterState/StateList, /masterDistrict/getDistrictbyState,
/masterAgency/AgencyListInAnyCase) reject requests without a datasetcode (confirmed by
archived Method A probes). Therefore, ET discovery builds candidate districts from the
project's M7 LGD/India-WRIS crosswalks and Rainfall's India-WRIS district list (read-only),
then validates each candidate against POST /Dataset/Evapo Transpiration through the shared
parallel pacer.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import et_contract as ec
from .et_client import HttpsTransport, build_url

STATES = ["Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu"]
DEFAULT_AGENCY = "NRSC VIC MODEL"
PRODUCT_IDENTITY = "India-WRIS NRSC VIC MODEL (POST /Dataset/Evapo Transpiration)"
PROBE_WINDOW_PRIMARY = ("2024-02-01", "2024-03-02")
PROBE_WINDOW_FALLBACK = ("2021-02-01", "2021-03-02")

REGISTRY_COLUMNS = [
    "state",
    "state_id",
    "district_name",
    "source_district_name",
    "district_source_id",
    "lgd_district_code",
    "lgd_district_name",
    "alternative_district_names",
    "agency",
    "product_source_identity",
    "validation_status",
    "evidence_type",
    "evidence_ref",
    "last_attempted_utc",
    "supported_historical_dates",
    "may_proceed",
    "unresolved_reason",
]


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_")[:60] or "_"


def build_candidate_districts(root: Path, states: list[str] | None = None) -> dict[str, list[dict]]:
    """Build deduplicated candidate districts per state from LGD, WRIS crosswalk, and Rainfall (read-only)."""
    target_states = list(states or STATES)
    buckets: dict[str, dict[str, dict]] = {st: {} for st in target_states}

    def add(st: str, name: str, source: str, *, lgd_code: str = "", lgd_name: str = "",
            wris_id: str = "", wris_statecode: str = "", prefer_canonical: bool = False) -> None:
        if st not in buckets or not name or not name.strip():
            return
        clean = " ".join(name.split())
        cf = clean.casefold()
        entry = buckets[st].get(cf)
        if entry is None:
            entry = {
                "state": st,
                "district_name": clean,
                "variants": set(),
                "sources": set(),
                "lgd_district_code": lgd_code,
                "lgd_district_name": lgd_name,
                "district_source_id": wris_id,
                "state_id": wris_statecode,
            }
            buckets[st][cf] = entry
        elif prefer_canonical and not clean.isupper():
            entry["district_name"] = clean
        entry["variants"].add(clean)
        entry["sources"].add(source)
        if lgd_code and not entry["lgd_district_code"]:
            entry["lgd_district_code"] = lgd_code
        if lgd_name and not entry["lgd_district_name"]:
            entry["lgd_district_name"] = lgd_name
        if wris_id and not entry["district_source_id"]:
            entry["district_source_id"] = wris_id
        if wris_statecode and not entry["state_id"]:
            entry["state_id"] = wris_statecode

    cw_path = root / "data/processed/geography/crosswalks/india_wris_district_crosswalk_corrected.csv"
    if cw_path.exists():
        with cw_path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                add(
                    r.get("state", ""),
                    r.get("india_wris_district_name", ""),
                    "WRIS_GW_CW",
                    lgd_code=r.get("corrected_lgd_district_code", "") or r.get("lgd_district_code", ""),
                    lgd_name=r.get("corrected_lgd_district_name", "") or r.get("lgd_district_name", ""),
                    wris_id=r.get("india_wris_district_id", ""),
                    wris_statecode=r.get("india_wris_statecode", ""),
                    prefer_canonical=True,
                )

    rf_db = root / "data/checkpoints/rainfall.sqlite"
    if rf_db.exists():
        con = sqlite3.connect(f"file:{rf_db}?mode=ro", uri=True)
        try:
            for st, sc, did, dn in con.execute("SELECT DISTINCT state, statecode, district_id, district_name FROM districts"):
                add(st, dn, "WRIS_RAINF", wris_id=str(did or ""), wris_statecode=str(sc or ""), prefer_canonical=True)
        finally:
            con.close()

    lgd_path = root / "data/processed/geography/crosswalks/lgd_districts.csv"
    if lgd_path.exists():
        with lgd_path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                st = r.get("state", "")
                add(st, r.get("district_name", ""), "LGD",
                    lgd_code=r.get("lgd_district_code", ""), lgd_name=r.get("district_name", ""))
                for alt in (r.get("alternate_official_names") or "").split(";"):
                    alt_name = alt.split("[")[0].strip()
                    if alt_name:
                        add(st, alt_name, "LGD_ALT",
                            lgd_code=r.get("lgd_district_code", ""), lgd_name=r.get("district_name", ""))

    # States outside the four pilot states are absent from the files above. They get their candidates from the
    # nationwide LGD list and from the India-WRIS groundwater registry (read-only; district names and IDs as the
    # source lists them). Nothing changes for a state that the files above already cover.
    for st in target_states:
        if buckets[st]:
            continue
        nat = root / "data/processed/geography/nationwide/lgd_districts.csv"
        if nat.exists():
            with nat.open(encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    if r.get("state", "") == st:
                        add(st, r.get("district_name", ""), "LGD_NATIONWIDE",
                            lgd_code=r.get("lgd_district_code", ""), lgd_name=r.get("district_name", ""))
        gw_db = root / "data/checkpoints/groundwater.sqlite"
        if gw_db.exists():
            con = sqlite3.connect(f"file:{gw_db}?mode=ro", uri=True, timeout=30)
            try:
                for sc, did, dn in con.execute(
                        "SELECT d.state_code, d.district_id, d.district_name_source FROM geo_districts d "
                        "JOIN geo_states s USING(state_code) WHERE s.state_name_source=?", (st,)):
                    add(st, dn, "WRIS_GW_REGISTRY", wris_id=str(did or ""), wris_statecode=str(sc or ""),
                        prefer_canonical=True)
            finally:
                con.close()

    out: dict[str, list[dict]] = {}
    for st in target_states:
        items = list(buckets[st].values())
        items.sort(key=lambda x: x["district_name"].casefold())
        out[st] = items
    return out


def _probe_one(
    transport: HttpsTransport,
    pacer,
    state: str,
    district: str,
    agency: str,
    start: str,
    end: str,
    cache_path: Path,
) -> dict:
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("kind") in (ec.OK, ec.NO_DATA_ET, ec.EMPTY):
                return cached
        except (OSError, ValueError):
            pass

    pacer.acquire()
    q = ec.data_params(state, district, agency, start, end, 0, 1000, False)
    url = build_url("https://indiawris.gov.in", "/Dataset/Evapo Transpiration", q)
    headers = {"Accept": "application/json", "User-Agent": "AquaViz-Model3-et-collector/1.0"}
    raw = transport("POST", url, None, headers)
    cls = ec.classify(raw.http_status, raw.body, raw.error_detail)
    recs = cls.records or []
    states_seen = sorted({str(r.get("stateName", "")) for r in recs if r.get("stateName")})
    dists_seen = sorted({str(r.get("districtName", "")) for r in recs if r.get("districtName")})
    state_codes = sorted({str(r.get("stateCode", "")) for r in recs if r.get("stateCode")})
    rec = {
        "state": state,
        "district": district,
        "agency": agency,
        "window": [start, end],
        "url": url,
        "http_status": raw.http_status,
        "kind": cls.kind,
        "api_status": cls.api_status_code,
        "api_message": cls.api_message,
        "detail": cls.detail,
        "rows": len(recs),
        "states_in_rows": states_seen,
        "districts_in_rows": dists_seen,
        "state_codes_in_rows": state_codes,
        "sample_row": recs[0] if recs else None,
        "utc": datetime.now(timezone.utc).isoformat(),
    }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    return rec


def run_discovery(
    root: Path,
    pacer,
    transport: HttpsTransport,
    *,
    states: list[str] | None = None,
    agency: str = DEFAULT_AGENCY,
    log: Callable[[str], None] = print,
    registry_path: Path | None = None,
    report_path: Path | None = None,
) -> tuple[list[dict], dict]:
    """Validate all candidate districts and write et_source_registry.csv + et_source_discovery_report.json."""
    cands_by_state = build_candidate_districts(root, states)
    probe_dir = root / "data/raw/evapotranspiration/discovery_probes/candidates"
    registry_rows: list[dict] = []
    summary_by_state: dict[str, dict] = {}

    for st, items in cands_by_state.items():
        log(f"Discovering {st}: {len(items)} candidates...")
        st_counts: dict[str, int] = defaultdict(int)
        verified_lgd_codes: set[str] = set()
        pending_fallback: list[tuple[dict, dict, Path]] = []

        # Pass 1: primary window for all candidates
        for item in items:
            dname = item["district_name"]
            p1_path = probe_dir / _slug(st) / f"{_slug(dname)}_202402.json"
            res = _probe_one(transport, pacer, st, dname, agency, *PROBE_WINDOW_PRIMARY, p1_path)
            rel_ref = str(p1_path.relative_to(root)).replace("\\", "/")

            if res["kind"] == ec.OK and res["rows"] > 0:
                if res["states_in_rows"] != [st]:
                    status = "CROSS_STATE_MISMATCH"
                    may_proceed = False
                    reason = f"returned states {res['states_in_rows']} != {st!r}"
                    src_dname = (res["districts_in_rows"] or [""])[0]
                else:
                    status = "VERIFIED_WITH_DATA"
                    may_proceed = True
                    reason = ""
                    src_dname = (res["districts_in_rows"] or [dname])[0]
                    if item["lgd_district_code"]:
                        verified_lgd_codes.add(item["lgd_district_code"])
                st_counts[status] += 1
                registry_rows.append({
                    "state": st,
                    "state_id": (res["state_codes_in_rows"] or [item["state_id"]])[0],
                    "district_name": dname,
                    "source_district_name": src_dname,
                    "district_source_id": item["district_source_id"],
                    "lgd_district_code": item["lgd_district_code"],
                    "lgd_district_name": item["lgd_district_name"],
                    "alternative_district_names": "; ".join(sorted(item["variants"] - {dname})),
                    "agency": agency,
                    "product_source_identity": PRODUCT_IDENTITY,
                    "validation_status": status,
                    "evidence_type": "LIVE_ET_API_PROBE",
                    "evidence_ref": rel_ref,
                    "last_attempted_utc": res["utc"],
                    "supported_historical_dates": f"{PROBE_WINDOW_PRIMARY[0]}..{PROBE_WINDOW_PRIMARY[1]} ({res['rows']} rows)",
                    "may_proceed": "true" if may_proceed else "false",
                    "unresolved_reason": reason,
                })
            else:
                pending_fallback.append((item, res, p1_path))

        # Pass 2: for candidates that returned NO_DATA_ET in 2024-02, check 2021-02 only if their LGD district isn't already verified
        for item, res1, p1_path in pending_fallback:
            dname = item["district_name"]
            lgd_code = item["lgd_district_code"]
            if lgd_code and lgd_code in verified_lgd_codes:
                status = "ALIAS_SUPERSEDED"
                st_counts[status] += 1
                registry_rows.append({
                    "state": st,
                    "state_id": item["state_id"],
                    "district_name": dname,
                    "source_district_name": "",
                    "district_source_id": item["district_source_id"],
                    "lgd_district_code": lgd_code,
                    "lgd_district_name": item["lgd_district_name"],
                    "alternative_district_names": "; ".join(sorted(item["variants"] - {dname})),
                    "agency": agency,
                    "product_source_identity": PRODUCT_IDENTITY,
                    "validation_status": status,
                    "evidence_type": "LIVE_ET_API_PROBE",
                    "evidence_ref": str(p1_path.relative_to(root)).replace("\\", "/"),
                    "last_attempted_utc": res1["utc"],
                    "supported_historical_dates": "",
                    "may_proceed": "false",
                    "unresolved_reason": f"2024-02 returned {res1['kind']}; another spelling for LGD {lgd_code} ({item['lgd_district_name']}) is already verified",
                })
                continue

            if res1["kind"] in ec.NO_DATA_KINDS:
                p2_path = probe_dir / _slug(st) / f"{_slug(dname)}_202102.json"
                res2 = _probe_one(transport, pacer, st, dname, agency, *PROBE_WINDOW_FALLBACK, p2_path)
                if res2["kind"] == ec.OK and res2["rows"] > 0 and res2["states_in_rows"] == [st]:
                    status = "VERIFIED_WITH_DATA"
                    src_dname = (res2["districts_in_rows"] or [dname])[0]
                    if lgd_code:
                        verified_lgd_codes.add(lgd_code)
                    st_counts[status] += 1
                    registry_rows.append({
                        "state": st,
                        "state_id": (res2["state_codes_in_rows"] or [item["state_id"]])[0],
                        "district_name": dname,
                        "source_district_name": src_dname,
                        "district_source_id": item["district_source_id"],
                        "lgd_district_code": lgd_code,
                        "lgd_district_name": item["lgd_district_name"],
                        "alternative_district_names": "; ".join(sorted(item["variants"] - {dname})),
                        "agency": agency,
                        "product_source_identity": PRODUCT_IDENTITY,
                        "validation_status": status,
                        "evidence_type": "LIVE_ET_API_PROBE",
                        "evidence_ref": str(p2_path.relative_to(root)).replace("\\", "/"),
                        "last_attempted_utc": res2["utc"],
                        "supported_historical_dates": f"{PROBE_WINDOW_FALLBACK[0]}..{PROBE_WINDOW_FALLBACK[1]} ({res2['rows']} rows)",
                        "may_proceed": "true",
                        "unresolved_reason": "",
                    })
                    continue
                status = "UNRESOLVED_NO_DATA"
                reason = f"Data NOT Fetch on both {PROBE_WINDOW_PRIMARY} and {PROBE_WINDOW_FALLBACK}; district spelling or historical coverage unverified"
                ref = str(p2_path.relative_to(root)).replace("\\", "/")
                utc = res2["utc"]
            else:
                status = "SOURCE_UNAVAILABLE" if ec.is_retryable(ec.Classified(res1["kind"])) else f"AMBIGUOUS_{res1['kind']}"
                reason = res1.get("detail") or res1.get("api_message") or res1["kind"]
                ref = str(p1_path.relative_to(root)).replace("\\", "/")
                utc = res1["utc"]

            st_counts[status] += 1
            registry_rows.append({
                "state": st,
                "state_id": item["state_id"],
                "district_name": dname,
                "source_district_name": "",
                "district_source_id": item["district_source_id"],
                "lgd_district_code": lgd_code,
                "lgd_district_name": item["lgd_district_name"],
                "alternative_district_names": "; ".join(sorted(item["variants"] - {dname})),
                "agency": agency,
                "product_source_identity": PRODUCT_IDENTITY,
                "validation_status": status,
                "evidence_type": "LIVE_ET_API_PROBE",
                "evidence_ref": ref,
                "last_attempted_utc": utc,
                "supported_historical_dates": "",
                "may_proceed": "false",
                "unresolved_reason": reason,
            })

        summary_by_state[st] = {
            "candidates_considered": len(items),
            "counts_by_status": dict(sorted(st_counts.items())),
            "verified_with_data": st_counts.get("VERIFIED_WITH_DATA", 0),
            "may_proceed_count": sum(1 for r in registry_rows if r["state"] == st and r["may_proceed"] == "true"),
        }
        log(f"  {st}: {summary_by_state[st]}")

    reg_path = registry_path or root / "data/processed/evapotranspiration/et_source_registry.csv"
    reg_path.parent.mkdir(parents=True, exist_ok=True)
    with reg_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REGISTRY_COLUMNS)
        w.writeheader()
        w.writerows(registry_rows)

    report = {
        "schema": "aquaviz.et.source_discovery_report.v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "endpoint": "POST https://indiawris.gov.in/Dataset/Evapo Transpiration",
        "agency_verified": agency,
        "method_a_master_endpoints_without_datasetcode": {
            "supported": False,
            "evidence": [
                "data/raw/evapotranspiration/discovery_probes/StateList_empty.json",
                "data/raw/evapotranspiration/discovery_probes/StateList_null.json",
                "data/raw/evapotranspiration/discovery_probes/District_TN_nods.json",
                "data/raw/evapotranspiration/discovery_probes/Agency_Chennai_nods.json",
            ],
            "summary": "StateList and getDistrictbyState return statusCode 500 'Data NOT Fetch'; AgencyListInAnyCase returns HTTP 500 SQLGrammarException.",
        },
        "method_b_c_crosswalk_and_live_validation": {
            "candidate_sources": [
                "data/processed/geography/crosswalks/india_wris_district_crosswalk_corrected.csv",
                "data/checkpoints/rainfall.sqlite (districts table, read-only)",
                "data/processed/geography/crosswalks/lgd_districts.csv",
            ],
            "probe_windows": [list(PROBE_WINDOW_PRIMARY), list(PROBE_WINDOW_FALLBACK)],
            "states": summary_by_state,
            "total_candidates": len(registry_rows),
            "total_verified_may_proceed": sum(1 for r in registry_rows if r["may_proceed"] == "true"),
        },
    }
    rep_path = report_path or root / "data/audit/m5/et_source_discovery_report.json"
    rep_path.parent.mkdir(parents=True, exist_ok=True)
    rep_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return registry_rows, report
