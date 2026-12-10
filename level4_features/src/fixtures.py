"""SYNTHETIC offline fixtures for M8 (clearly labelled; never real observations, never mixed with real data).

The tree mirrors the real relative layout under <offline_root>/root so the same pipeline code runs on it. Two
fictional states ("Alpha State", "Beta State") with square polygons; values chosen so the expected features can
be written down by hand (see tests/test_feature_pipeline.py).

Geography (lon, lat):
  Alpha State lon 70-72, Beta State lon 72-74, all lat 20-22.
  Districts: 9001 Westpur (70-71), 9002 Northpur (71-72) in Alpha; 9003 Northpur (72-73), 9004 Eastpur (73-74) in Beta.
  Blocks: 5001 (70-70.5), 5002 (70.5-71) in 9001; 5003 (71-72) in 9002; 5004 (72-73) in 9003; 5005 (73-74) in 9004.
Groundwater stations: S1 manual in 5001 (quarterly; depth = 10 + (year-2020) + {Jan 0, May +2, Aug -2, Nov -3});
  S2 telemetric in 5001 (6-hourly, source value -20 in 2022, -21 in 2023, -500 after the 2023 cutoff; one exact
  duplicate and one conflicting reading); S3 manual without coordinates requested under Alpha/WESTPUR (value 30);
  S4 manual without coordinates under Beta/Northpur (value 50); S5 telemetric 11 m from the 5001/5002 edge;
  S6 manual outside every polygon; S7 manual at 0,0 requested under Alpha/Northpur (value 40);
  S8 manual in 5003 (5 + (year-2020) + seasonal); an S1 reading of 99 m on 2023-04-15 (after the 2023 cutoff).
Rainfall: R1 MPS in 5001 (10 mm/day Jun-Sep, 1 mm otherwise, 999 after the 2023 cutoff); R2 MPS in 5002 missing
  every 5th day (value 3); R3 'TST' accumulated in 5001 (3 days in Jan 2022, one with a counter decrease);
  R4 MPS in 5003 (2 mm/day); R5 MPM (unknown interval) in 5001.
ET: district 9001 4.0/day (100 after the 2023 cutoff; 2022-07-01 served twice with 4.0 and 5.0), 9002 3.0/day.
"""
from __future__ import annotations

import copy
import csv
import gzip
import io
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from .io_utils import atomic_write_text

SYN = "SYNTHETIC_FIXTURE"


def _sq(x0, y0, x1, y1):
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def _fc(features):
    return {"type": "FeatureCollection", "aquaviz_note": SYN, "features": features}


def _days(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def _write_csv(path: Path, cols: list[str], rows: list[dict]):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in cols})
    atomic_write_text(path, buf.getvalue())


def _write_jsonl_gz(path: Path, lines: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for l in lines:
            fh.write(json.dumps(l, sort_keys=True) + "\n")


SEASON = {1: 0.0, 5: 2.0, 8: -2.0, 11: -3.0}


def manual_depth(base0: float, y: int, m: int) -> float:
    return base0 + (y - 2020) + SEASON[m]


READINESS_COLS = ["mapping_record_id", "label_record_id", "unit_ref_id", "state", "district_as_published",
                  "district_normalized", "official_district_id_lgd", "official_district_name_lgd",
                  "india_wris_district_ids_certified", "assessment_unit_name", "assessment_unit_name_normalized",
                  "official_unit_id", "official_unit_id_type", "unit_type_published", "unit_level_inferred",
                  "unit_level_evidence", "assessment_year", "source_family", "unit_series", "official_category",
                  "category_original", "label_source_reference", "label_corrected_in_m6_correction",
                  "label_review_result", "verified_parent_status", "geometry_identity", "geometry_source",
                  "geometry_source_year", "geometry_validity", "identity_status", "geometry_status",
                  "historical_compatibility", "overall_status", "exact_unresolved_reason"]


def label_rows() -> list[dict]:
    def L(mr, lr, ref, dist, lgd, unit, uid, year, fam, series, cat, overall, identity="UNIT_ID_CERTIFIED",
          review="", parent="VERIFIED", state="Alpha State", geom=True):
        return {"mapping_record_id": mr, "label_record_id": lr, "unit_ref_id": ref, "state": state,
                "district_as_published": dist, "district_normalized": dist.upper(), "official_district_id_lgd": lgd,
                "assessment_unit_name": unit, "assessment_unit_name_normalized": unit.upper(),
                "official_unit_id": uid, "official_unit_id_type": "LGD_BLOCK" if uid else "",
                "assessment_year": str(year), "source_family": fam, "unit_series": series, "official_category": cat,
                "category_original": cat, "label_source_reference": f"{SYN} {lr}", "label_review_result": review,
                "verified_parent_status": parent, "geometry_source": "BM_BLOCK_2017" if (geom and uid) else "",
                "geometry_source_year": "2017" if (geom and uid) else "", "identity_status": identity,
                "overall_status": overall}
    NAT, ST = "CGWB_NATIONAL_LIST", "STATE_GWRA_REPORT"
    C, H = "CERTIFIED_IDENTITY_AND_GEOMETRY", "HISTORICAL_GEOMETRY_REVIEW"
    return [
        L("MR-L1", "N-2023-1", "AU-B1N", "WESTPUR", "9001", "BLOCKONE", "5001", 2023, NAT, "NAT[2020-2023]", "Safe", C),
        L("MR-L2", "N-2022-1", "AU-B1N", "WESTPUR", "9001", "BLOCKONE", "5001", 2022, NAT, "NAT[2020-2023]", "Safe", C),
        L("MR-L3", "N-2020-1", "AU-B1N", "WESTPUR", "9001", "BLOCKONE", "5001", 2020, NAT, "NAT[2020-2023]", "Critical", C),
        L("MR-L13", "S-2023-1", "AU-B1S", "WESTPUR", "9001", "BLOCKONE", "5001", 2023, ST, "STATE[2023]", "Safe", C),
        L("MR-L4", "N-2023-2", "AU-B2N", "WESTPUR", "9001", "BLOCKTWO", "5002", 2023, NAT, "NAT[2020-2023]", "Semi-Critical", H),
        L("MR-L5", "N-2023-4", "AU-B4N", "Northpur", "9003", "BLOCKFOUR", "", 2023, NAT, "NAT[2020-2023]", "Critical",
          "CANDIDATE_ONLY", identity="CANDIDATE", state="Beta State"),
        L("MR-L6", "S-2023-6", "AU-SAL", "WESTPUR", "9001", "SALTY", "", 2023, ST, "STATE[2023]", "Saline",
          "CERTIFIED_IDENTITY_NO_GEOMETRY", identity="PARENT_CERTIFIED_UNIT_AS_PUBLISHED"),
        L("MR-L7", "S-2023-3", "AU-B3S", "Northpur", "9002", "CENTRAL", "5003", 2023, ST, "STATE[2023]", "Semi-Critical",
          "LABEL_REVIEW_REQUIRED", review="OFFICIAL_SOURCES_DISAGREE"),
        L("MR-L8", "N-2023-3", "AU-B3N", "Northpur", "9002", "CENTRAL", "5003", 2023, NAT, "NAT[2020-2023]", "Over-Exploited", C),
        L("MR-L9", "N-2022-3", "AU-B3N", "Northpur", "9002", "CENTRAL", "5003", 2022, NAT, "NAT[2020-2023]", "Over-Exploited", C),
        L("MR-L10", "S-2022-10", "AU-CF", "Northpur", "9002", "CENTRAL", "", 2022, ST, "STATE[2022]", "Safe",
          "CERTIFIED_IDENTITY_NO_GEOMETRY", identity="PARENT_CERTIFIED_UNIT_AS_PUBLISHED"),
        L("MR-L11", "S-2023-11", "AU-TN", "Northpur", "9002", "TRICHY NORTH", "", 2023, ST, "STATE[2023]", "Safe",
          "UNRESOLVED", identity="UNRESOLVED_CONFLATED"),
        L("MR-L12", "S-2023-12", "AU-TN", "Northpur", "9002", "TRICHY-NORTH", "", 2023, ST, "STATE[2023]", "Safe",
          "UNRESOLVED", identity="UNRESOLVED_CONFLATED"),
    ]


def _gw_row(cfg, st, t: datetime, value: float, extra=None):
    r = {"request_state": st["rs"], "request_district": st["rd"], "request_agency": "CGWB",
         "obs_key": f"{st['code']}|{t.isoformat()}", "record_fingerprint": f"{st['code']}|{t.isoformat()}|{value}",
         "identity_status": "STATION_CODE", "source_station_code": st["code"], "station_name": f"{SYN} {st['code']}",
         "agency": "CGWB", "acquisition_mode": st["mode"], "mode_dataset": st["mode"], "datatype_code": st["dt"],
         "description": SYN, "state": st["rs"], "district": st["rd"], "latitude_text": st["lat"],
         "longitude_text": st["lon"], "data_time_original": t.strftime("%Y-%m-%d %H:%M:%S"),
         "data_time_parsed": t.isoformat(), "data_time_tz": "IST_ASSUMED", "value_text": repr(value),
         "value_numeric": repr(value), "unit": "m", "qc_flags": "", "source_window_id": SYN, "source_page": "0",
         "parser_version": cfg["input_schemas"]["groundwater_parser_versions"][0]}
    r.update(extra or {})
    return r


def build_fixture_tree(root: Path, cfg: dict) -> dict:
    """Write the synthetic tree; return {'partitions': {...}, 'expected_partitions': n}."""
    P = cfg["paths"]
    # --- geography
    blocks = [("5001", 70.0, 70.5, "9001", "Alpha State"), ("5002", 70.5, 71.0, "9001", "Alpha State"),
              ("5003", 71.0, 72.0, "9002", "Alpha State"), ("5004", 72.0, 73.0, "9003", "Beta State"),
              ("5005", 73.0, 74.0, "9004", "Beta State")]
    feats = [{"type": "Feature", "properties": {"block_lgd": int(c), "Dist_LGD": int(d), "aquaviz_state": s,
                                                "block_name": f"{SYN} {c}"}, "geometry": _sq(x0, 20.0, x1, 22.0)}
             for c, x0, x1, d, s in blocks]
    for rel, obj in (
            (P["block_polygons"], _fc(feats)),
            (P["block_polygons_repaired"], _fc([feats[1]])),            # 5002 "repaired" (same square)
            (P["district_polygons"], _fc([
                {"type": "Feature", "properties": {"dist_lgd": int(c), "aquaviz_state": s, "dtname": n},
                 "geometry": _sq(x0, 20.0, x1, 22.0)}
                for c, x0, x1, s, n in (("9001", 70, 71, "Alpha State", "Westpur"), ("9002", 71, 72, "Alpha State", "Northpur"),
                                        ("9003", 72, 73, "Beta State", "Northpur"), ("9004", 73, 74, "Beta State", "Eastpur"))])),
            (P["state_polygons"], _fc([
                {"type": "Feature", "properties": {"aquaviz_state": "Alpha State"}, "geometry": _sq(70, 20, 72, 22)},
                {"type": "Feature", "properties": {"aquaviz_state": "Beta State"}, "geometry": _sq(72, 20, 74, 22)}]))):
        atomic_write_text(root / rel, json.dumps(obj))
    _write_csv(root / P["india_wris_crosswalk"],
               ["state", "india_wris_district_id", "india_wris_district_name", "corrected_match_status",
                "corrected_lgd_district_code", "note"],
               [{"state": "Alpha State", "india_wris_district_id": "101", "india_wris_district_name": "WESTPUR",
                 "corrected_match_status": "CERTIFIED", "corrected_lgd_district_code": "9001", "note": SYN},
                {"state": "Alpha State", "india_wris_district_id": "102", "india_wris_district_name": "Northpur",
                 "corrected_match_status": "CERTIFIED", "corrected_lgd_district_code": "9002", "note": SYN},
                {"state": "Beta State", "india_wris_district_id": "201", "india_wris_district_name": "Northpur",
                 "corrected_match_status": "CERTIFIED", "corrected_lgd_district_code": "9003", "note": SYN},
                {"state": "Beta State", "india_wris_district_id": "202", "india_wris_district_name": "Eastpur",
                 "corrected_match_status": "CERTIFIED", "corrected_lgd_district_code": "9004", "note": SYN}])
    _write_csv(root / P["lgd_districts"], ["state", "lgd_district_code", "district_name", "alternate_official_names"],
               [{"state": s, "lgd_district_code": c, "district_name": n} for s, c, n in
                (("Alpha State", "9001", "Westpur"), ("Alpha State", "9002", "Northpur"),
                 ("Beta State", "9003", "Northpur"), ("Beta State", "9004", "Eastpur"))])
    _write_csv(root / P["mapping_readiness"], READINESS_COLS, label_rows())
    _write_csv(root / P["unit_series_links"],
               ["state", "unit_ref_id_a", "series_a", "unit_ref_id_b", "series_b", "district_key", "unit_key", "relation",
                "label_transfer"],
               [{"state": "Alpha State", "unit_ref_id_a": "AU-B1N", "unit_ref_id_b": "AU-B1S",
                 "relation": "SAME_UNIT_EXACT_KEY_COMPATIBLE_SERIES", "label_transfer": "NOT_ALLOWED"},
                {"state": "Alpha State", "unit_ref_id_a": "AU-B3N", "unit_ref_id_b": "AU-B3S",
                 "relation": "SAME_UNIT_EXACT_KEY_COMPATIBLE_SERIES", "label_transfer": "NOT_ALLOWED"},
                {"state": "Alpha State", "unit_ref_id_a": "AU-B3N", "unit_ref_id_b": "AU-CF",
                 "relation": "SAME_NAME_DIFFERENT_UNIT_SYSTEM_NOT_THE_SAME_AREA", "label_transfer": "NOT_ALLOWED"}])

    # --- groundwater partitions (one file per request state and year)
    gw = {}

    def add(st, t, v, extra=None):
        gw.setdefault((st["rs"], t.year), []).append(_gw_row(cfg, st, t, v, extra))

    S = {k: dict(code=k, **v) for k, v in {
        "S1": dict(rs="Alpha State", rd="WESTPUR", mode="manual", dt="MAN", lat="21.0", lon="70.25"),
        "S2": dict(rs="Alpha State", rd="WESTPUR", mode="telemetric", dt="GGZ", lat="21.2", lon="70.3"),
        "S3": dict(rs="Alpha State", rd="WESTPUR", mode="manual", dt="MAN", lat="", lon=""),
        "S4": dict(rs="Beta State", rd="Northpur", mode="manual", dt="MAN", lat="", lon=""),
        "S5": dict(rs="Alpha State", rd="WESTPUR", mode="telemetric", dt="GGZ", lat="21.0", lon="70.5001"),
        "S6": dict(rs="Alpha State", rd="WESTPUR", mode="manual", dt="MAN", lat="21.0", lon="69.0"),
        "S7": dict(rs="Alpha State", rd="Northpur", mode="manual", dt="MAN", lat="0", lon="0"),
        "S8": dict(rs="Alpha State", rd="Northpur", mode="manual", dt="MAN", lat="21.0", lon="71.5"),
    }.items()}
    for y in (2020, 2021, 2022, 2023):
        for m in (1, 5, 8, 11):
            t = datetime(y, m, 15, 10, 0)
            add(S["S1"], t, manual_depth(10.0, y, m))
            add(S["S8"], t, manual_depth(5.0, y, m))
            if (y, m) <= (2023, 1):
                add(S["S3"], t, 30.0)
                add(S["S4"], t, 50.0)
                add(S["S7"], t, 40.0)
                add(S["S6"], t, 7.0)
    add(S["S1"], datetime(2023, 4, 15, 10, 0), 99.0)                    # after the 2023 cutoff
    for d in _days(date(2022, 1, 1), date(2023, 4, 30)):
        v = -500.0 if d > date(2023, 3, 31) else (-21.0 if d.year == 2023 else -20.0)
        for h in (0, 6, 12, 18):
            add(S["S2"], datetime(d.year, d.month, d.day, h), v)
    add(S["S2"], datetime(2022, 6, 10, 6), -20.0)                       # exact duplicate reading
    add(S["S2"], datetime(2022, 6, 10, 12), -25.0)                      # conflicts with the -20.0 at 12:00
    add(S["S5"], datetime(2022, 6, 1, 0), -40.0)
    cols = cfg["input_schemas"]["groundwater_csv_columns"]
    for (s, y), rows in gw.items():
        _write_csv(root / P["groundwater"]["partitions_dir"] / f"state={s.replace(' ', '_')}" / f"year={y}" /
                   "observations.csv", cols, rows)

    # --- rainfall
    rain = {}

    def rline(code, dt, lat, lon, t: datetime, v):
        st = "Alpha State"
        rain.setdefault(t.year, []).append({
            "state_requested": st, "statecode": "AL", "district_requested": "WESTPUR", "district_id": "101",
            "district_alias_ids": [], "agency_requested": "CWC", "agency_id": "1", "dataset_code": "RF",
            "endpoint": SYN, "window_id": SYN, "window_start": "", "window_end": "", "page": 0, "row": 0,
            "raw_file": SYN, "spatial_resolution": "station",
            "record": {"stationCode": code, "stationName": f"{SYN} {code}", "agencyName": "CWC", "datatypeCode": dt,
                       "description": SYN, "dataValue": v, "dataTime": t.strftime("%Y-%m-%d %H:%M:%S"),
                       "unit": "mm", "latitude": lat, "longitude": lon, "state": st, "district": "WESTPUR",
                       "dataAcquisitionMode": "SYNTHETIC"}})
    for i, d in enumerate(_days(date(2020, 1, 1), date(2023, 4, 30))):
        t = datetime(d.year, d.month, d.day, 8, 30)
        rline("R1", "MPS", 20.5, 70.2, t, 999.0 if d > date(2023, 3, 31) else (10.0 if d.month in (6, 7, 8, 9) else 1.0))
        if i % 5 != 0:
            rline("R2", "MPS", 20.5, 70.7, t, 3.0)
        if d <= date(2023, 3, 31):
            rline("R4", "MPS", 21.5, 71.5, t, 2.0)
        if d.year == 2022 and d.month == 5:
            rline("R5", "MPM", 20.6, 70.15, t, 5.0)
    for day, readings in ((1, (1.0, 3.0, 6.0)), (2, (2.0, 1.0, 1.5)), (3, (0.0, 0.0, 4.0))):
        for h, v in zip((6, 12, 18), readings):
            rline("R3", "TST", 20.6, 70.1, datetime(2022, 1, day, h), v)
    for y, lines in rain.items():
        _write_jsonl_gz(root / P["rainfall"]["partitions_dir"] / "state=Alpha_State" / f"year={y}" /
                        f"rainfall_Alpha_State_{y}.jsonl.gz", lines)

    # --- ET
    et = {}

    def eline(did, dname, d: date, v):
        et.setdefault(d.year, []).append({
            "state_requested": "Alpha State", "statecode": "AL", "district_requested": dname, "district_id": did,
            "district_alias_ids": [], "agency_or_product": "SYNTHETIC ET", "agency_id": "1", "dataset_code": "ET",
            "endpoint": SYN, "window_id": SYN, "window_start": "", "window_end": "", "page": 0, "row": 0,
            "raw_file": SYN, "spatial_resolution": "district", "unit_reported_by_source": None,
            "record": {"stateName": "Alpha State", "stateCode": "AL", "districtName": dname,
                       "date": d.isoformat(), "dataValue": v}})
    for d in _days(date(2020, 1, 1), date(2023, 4, 30)):
        eline("101", "WESTPUR", d, 100.0 if d > date(2023, 3, 31) else 4.0)
        if d <= date(2023, 3, 31):
            eline("102", "Northpur", d, 3.0)
    eline("101", "WESTPUR", date(2022, 7, 1), 5.0)                     # conflicting second value
    for y, lines in et.items():
        _write_jsonl_gz(root / P["evapotranspiration"]["partitions_dir"] / "state=Alpha_State" / f"year={y}" /
                        f"et_Alpha_State_{y}.jsonl.gz", lines)
    atomic_write_text(root / "SYNTHETIC_FIXTURE_README.txt",
                      "Synthetic M8 offline-validation fixture. Not real data. Generated by "
                      "level4_features/src/fixtures.py.\n")
    return {"groundwater_partitions": len(gw), "rainfall_partitions": len(rain), "et_partitions": len(et)}


def offline_config(base: dict, verified: bool) -> dict:
    """verified=True: every semantics entry used by the fixture is VERIFIED, ET verified, cutoff approved, 2 folds.
    verified=False: the real config's semantics (manual UNKNOWN, telemetric/MPS PROVISIONAL, ET unverified)."""
    c = copy.deepcopy(base)
    c["splits"]["spatial_folds"] = 2
    c["splits"]["chronological_test_years"] = [2023]
    if not verified:
        return c
    ms = c["measurement_semantics"]
    ms["groundwater"] = [
        {"mode_dataset": "manual", "datatype_code": "*", "unit": "m", "transform_to_depth_bgl_m": "identity",
         "status": "VERIFIED", "evidence": SYN},
        {"mode_dataset": "telemetric", "datatype_code": "GGZ", "unit": "m", "transform_to_depth_bgl_m": "negate",
         "status": "VERIFIED", "evidence": SYN}]
    ms["rainfall"] = [
        {"datatype_code": "MPS", "unit": "mm", "observation_type": "interval_total", "status": "VERIFIED", "evidence": SYN},
        {"datatype_code": "TST", "unit": "mm", "observation_type": "accumulated", "reset_rule": "daily_midnight",
         "status": "VERIFIED", "evidence": SYN},
        {"datatype_code": "MPM", "unit": "mm", "observation_type": "unknown_interval", "status": "UNKNOWN", "evidence": SYN}]
    ms["evapotranspiration"] = {"unit": "mm/day (SYNTHETIC)", "unit_verified": True, "quantity": "SYNTHETIC",
                                "quantity_verified": True}
    c["temporal"]["cutoff_user_approved"] = True
    c["temporal"]["cutoff_status_by_year"] = {str(y): "DOCUMENTED_REFERENCE_DATE" for y in range(2020, 2026)}
    return c
