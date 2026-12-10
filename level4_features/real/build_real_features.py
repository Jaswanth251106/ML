"""Real-data M8 baseline: official pilot-state labels joined to NWDP manual groundwater depth.

EXPERIMENTAL. Inputs are only read. Run with the isolated geo environment:
    .venv_geo\\Scripts\\python.exe -B level4_features\\real\\build_real_features.py

Rules (all recorded in real_feature_schema.json):
- Label: only VERIFIED_FOUR_CLASS records of the re-verification overlay, four pilot states.
  Tamil Nadu: taluk series only; firka series are never mixed in.
- Groundwater: NWDP manual readings whose source states the unit 'm'. Positive = depth below ground
  (physically corroborated by monsoon seasonality, no official field definition: PROVISIONAL).
  Negative values and values above 200 m are excluded and counted. Telemetry is not used.
- Time: cutoff 31 March of assessment year Y; window 1 April Y-1 .. 31 March Y. Nothing later is used.
- Rainfall and ET: not used (see the data quality report); no column is fabricated for them.
- Tier A: stations inside the certified block polygon. Tier B: stations inside the district polygon.
"""
from __future__ import annotations

import csv
import glob
import gzip
import hashlib
import json
import statistics as stats
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROC = ROOT / "data" / "processed"
OUT = PROC / "ml_features" / "real"

PILOT = ("Madhya Pradesh", "Odisha", "Rajasthan", "Tamil Nadu")
CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
TN_SERIES = "CGWB_NATIONAL_LIST[2023-2025]"
DATA_START = date(2020, 1, 1)
MAX_DEPTH_M = 200.0
PRE_MONTHS = (4, 5, 6)
POST_MONTHS = (10, 11, 12)
MIN_READINGS = 2

FEATURES = (
    "gwl_depth_median_m", "gwl_depth_pre_monsoon_m", "gwl_depth_post_monsoon_m",
    "gwl_recharge_fluctuation_m", "gwl_depth_latest_m", "gwl_depth_std_m", "gwl_depth_min_m",
    "gwl_depth_max_m", "gwl_change_1y_m", "gwl_station_count", "gwl_reading_count",
    "gwl_change_station_count",
)


def window(year: int) -> tuple[date, date]:
    """Feature window of assessment year `year`; the end is the prediction cutoff."""
    return date(year - 1, 4, 1), date(year, 3, 31)


def has_full_history(year: int) -> bool:
    return window(year)[0] >= DATA_START


def valid_depth(value: float) -> bool:
    return 0.0 <= value <= MAX_DEPTH_M


def dedupe(readings):
    """readings: (station, date, value). Equal repeats collapse; differing values on one station-day are dropped."""
    seen: dict = defaultdict(set)
    for station, day, value in readings:
        seen[(station, day)].add(round(value, 3))
    clean: dict = defaultdict(dict)
    conflicts = 0
    for (station, day), values in seen.items():
        if len(values) == 1:
            clean[station][day] = next(iter(values))
        else:
            conflicts += 1
    return clean, conflicts


def station_summary(series: dict, year: int):
    """One station's summary for the window, or None. Never looks past the cutoff."""
    start, end = window(year)
    values = {d: v for d, v in series.items() if start <= d <= end}
    pre = [v for d, v in values.items() if d.month in PRE_MONTHS]
    post = [v for d, v in values.items() if d.month in POST_MONTHS]
    if len(values) < MIN_READINGS or not pre or not post:
        return None
    out = {
        "median": stats.median(values.values()), "pre": stats.median(pre), "post": stats.median(post),
        "latest": values[max(values)], "std": stats.pstdev(values.values()),
        "min": min(values.values()), "max": max(values.values()), "n": len(values), "last_date": max(values),
        "change_1y": None,
    }
    if has_full_history(year - 1):
        p_start, p_end = window(year - 1)
        previous = {d.month: v for d, v in series.items() if p_start <= d <= p_end}
        current = {d.month: v for d, v in values.items()}
        same = [current[m] - previous[m] for m in current if m in previous]
        if same:
            out["change_1y"] = stats.median(same)
    return out


def unit_features(station_series: list, year: int):
    """Median across stations (each station equal weight). Returns (features, last_date) or (None, None)."""
    if not has_full_history(year):
        return None, None
    rows = [s for s in (station_summary(x, year) for x in station_series) if s]
    if not rows:
        return None, None

    def med(key):
        got = [r[key] for r in rows if r[key] is not None]
        return round(stats.median(got), 4) if got else ""

    features = {
        "gwl_depth_median_m": med("median"), "gwl_depth_pre_monsoon_m": med("pre"),
        "gwl_depth_post_monsoon_m": med("post"),
        "gwl_recharge_fluctuation_m": round(stats.median(r["pre"] - r["post"] for r in rows), 4),
        "gwl_depth_latest_m": med("latest"), "gwl_depth_std_m": med("std"),
        "gwl_depth_min_m": med("min"), "gwl_depth_max_m": med("max"), "gwl_change_1y_m": med("change_1y"),
        "gwl_station_count": len(rows), "gwl_reading_count": sum(r["n"] for r in rows),
        "gwl_change_station_count": sum(r["change_1y"] is not None for r in rows),
    }
    return features, max(r["last_date"] for r in rows)


def label_exclusion(row: dict) -> str:
    """Reason a crosswalk row cannot enter the cohort, or ''."""
    if row["verified_eligibility"] != "VERIFIED_FOUR_CLASS" or row["category"] not in CLASSES:
        return "NOT_VERIFIED_FOUR_CLASS:" + row["verified_eligibility"]
    if row["state"] == "Tamil Nadu" and not (row["assessment_series"] == TN_SERIES
                                             and row["official_unit_type"] == "TALUK"):
        return "TN_NON_TALUK_SERIES"
    if not has_full_history(int(row["assessment_year"])):
        return "INSUFFICIENT_HISTORY_BEFORE_CUTOFF"
    if not row["district_identity_status"].startswith(("IDENTITY_VERIFIED", "VERIFIED")):
        return "DISTRICT_IDENTITY_NOT_VERIFIED"
    return ""


def read_csv(path: Path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        yield from csv.DictReader(fh)


def write_csv(name: str, columns, rows) -> None:
    tmp = OUT / (name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(OUT / name)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_readings():
    """NWDP manual groundwater, unit m. Returns readings per coordinate station, inventory and counters."""
    readings, inventory, counters, coords = [], [], Counter(), {}
    for state in PILOT:
        pattern = PROC / "nwdp" / "groundwater" / "partitions" / f"state={state.replace(' ', '_')}" / "year=*" / "*.csv.gz"
        for name in sorted(glob.glob(str(pattern))):
            path = Path(name)
            with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
                reader = csv.DictReader(fh)
                first = next(reader, None)
                if first is None:
                    continue
                # one file holds one resource, so type and unit are decided from its first row
                if first["observation_type"] != "GWL_MANUAL":
                    reason = "EXCLUDED_NOT_MANUAL"
                elif first["unit"] != "m":
                    reason = "EXCLUDED_UNIT_NOT_STATED"
                else:
                    reason = "USED"
                entry = {"state": state, "file": path.relative_to(ROOT).as_posix(), "resource_id": first["resource_id"],
                         "agency": first["agency"], "observation_type": first["observation_type"],
                         "frequency": first["frequency"], "unit": first["unit"], "decision": reason,
                         "rows_used": "", "sha256": ""}
                inventory.append(entry)
                if reason != "USED":
                    continue
                used, row = 0, first
                while row is not None:
                    counters["rows_read"] += 1
                    try:
                        value = float(row["value"])
                        lat, lon = float(row["latitude"]), float(row["longitude"])
                        day = date.fromisoformat(row["obs_date"])
                    except ValueError:
                        counters["excluded_unparseable_or_no_coordinate"] += 1
                    else:
                        if row["unit"] != "m":
                            counters["excluded_unit"] += 1
                        elif not valid_depth(value):
                            counters["excluded_negative" if value < 0 else "excluded_over_200m"] += 1
                        elif not (6 <= lat <= 38.5 and 68 <= lon <= 98.5):
                            counters["excluded_coordinate_outside_india"] += 1
                        else:
                            station = (round(lat, 4), round(lon, 4))
                            coords[station] = (lon, lat)
                            readings.append((station, day, value))
                            used += 1
                    row = next(reader, None)
            entry["rows_used"], entry["sha256"] = used, sha256(path)
    return readings, inventory, counters, coords


def load_polygons(path: Path, key: str):
    from shapely.geometry import shape
    from shapely.validation import make_valid
    from shapely.ops import unary_union

    parts = defaultdict(list)
    for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
        code = feature["properties"].get(key)
        if code not in (None, "") and feature.get("geometry"):
            geometry = shape(feature["geometry"])
            parts[str(int(code))].append(geometry if geometry.is_valid else make_valid(geometry))
    return {code: unary_union(g) for code, g in parts.items()}


def assign(coords: dict, polygons: dict):
    """station -> polygon code only when exactly one polygon contains it; never the nearest."""
    from shapely import STRtree
    from shapely.geometry import Point

    codes = list(polygons)
    tree = STRtree([polygons[c] for c in codes])
    result, counts = {}, Counter()
    for station, (lon, lat) in coords.items():
        hits = tree.query(Point(lon, lat), predicate="within")
        if len(hits) == 1:
            result[station] = codes[int(hits[0])]
            counts["assigned"] += 1
        else:
            counts["outside_all" if len(hits) == 0 else "multiple_polygons"] += 1
    return result, counts


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    crosswalk_path = PROC / "geography" / "nationwide" / "label_geography_crosswalk.csv"
    readings, inventory, counters, coords = load_readings()
    series, conflicts = dedupe(readings)
    counters["station_day_conflicts_dropped"] = conflicts
    counters["rows_accepted"] = len(readings)
    counters["station_days_used"] = sum(len(v) for v in series.values())
    counters["stations"] = len(series)
    del readings

    blocks = load_polygons(PROC / "geography" / "block_boundaries" / "bm_block_2017_4326.geojson", "block_lgd")
    districts = load_polygons(PROC / "geography" / "district_boundaries" / "bm_district_current_4326.geojson", "dist_lgd")
    station_block, block_counts = assign(coords, blocks)
    station_district, district_counts = assign(coords, districts)
    by_block, by_district = defaultdict(list), defaultdict(list)
    for station, values in series.items():
        if station in station_block:
            by_block[station_block[station]].append(values)
        if station in station_district:
            by_district[station_district[station]].append(values)

    labels = [r for r in read_csv(crosswalk_path) if r["cohort"] == "RECENT" and r["state"] in PILOT]
    units_per_district = Counter((r["state"], r["assessment_year"], r["district_lgd_code"])
                                 for r in labels if not label_exclusion(r))
    base_columns = ["example_id", "record_id", "state", "assessment_year", "district_lgd_code", "district_name",
                    "unit_name", "unit_key", "assessment_series", "unit_type", "official_unit_id"]
    audit_columns = ["feature_start_date", "feature_cutoff_date", "last_observation_used", "linkage_method",
                     "geographic_granularity", "units_sharing_district_features", "geometry_source"]
    unit_rows, district_rows, examples, linkage, eligibility = [], [], [], [], []

    for r in labels:
        year = int(r["assessment_year"])
        reason = label_exclusion(r)
        verified_unit = r["identity_status"] == "IDENTITY_VERIFIED" and r["official_unit_id"]
        unit_key = (f"{r['official_unit_id_type']}:{r['official_unit_id']}" if verified_unit else
                    f"PUBLISHED:{r['state']}:{r['district_lgd_code']}:{r['unit_name_as_published'].upper()}")
        record = {"example_id": r["record_id"], "record_id": r["record_id"], "state": r["state"],
                  "assessment_year": year, "district_lgd_code": r["district_lgd_code"],
                  "district_name": r["district_lgd_name"], "unit_name": r["unit_name_as_published"],
                  "unit_key": unit_key, "assessment_series": r["assessment_series"],
                  "unit_type": r["official_unit_type"], "official_unit_id": r["official_unit_id"],
                  "official_category": r["category"]}
        unit_data = district_data = None
        certified = (r["geometry_status"] == "GEOMETRY_CERTIFIED" and r["geometry_source"] == "BM_BLOCK_2017"
                     and r["identity_status"] == "IDENTITY_VERIFIED")
        unit_reason = district_reason = reason
        if not reason:
            start, end = window(year)
            common = {"feature_start_date": start.isoformat(), "feature_cutoff_date": end.isoformat()}
            if not certified:
                unit_reason = "NO_CERTIFIED_UNIT_POLYGON"
            elif r["official_unit_id"] not in blocks:
                unit_reason = "POLYGON_NOT_FOUND"
            else:
                features, last = unit_features(by_block.get(r["official_unit_id"], []), year)
                if features:
                    unit_data = {**record, **common, **features, "last_observation_used": last.isoformat(),
                                 "linkage_method": "STATION_POINT_IN_BLOCK_POLYGON", "geographic_granularity": "UNIT",
                                 "units_sharing_district_features": "", "geometry_source": "BM_BLOCK_2017"}
                    unit_rows.append(unit_data)
                else:
                    unit_reason = "NO_STATION_WITH_PRE_AND_POST_MONSOON_IN_UNIT"
            code = r["district_lgd_code"]
            if code not in districts:
                district_reason = "DISTRICT_POLYGON_NOT_AVAILABLE"
            else:
                features, last = unit_features(by_district.get(code, []), year)
                if features:
                    district_data = {**record, **common, **features, "last_observation_used": last.isoformat(),
                                     "linkage_method": "STATION_POINT_IN_DISTRICT_POLYGON",
                                     "geographic_granularity": "DISTRICT",
                                     "units_sharing_district_features":
                                         units_per_district[(r["state"], r["assessment_year"], code)],
                                     "geometry_source": "BM_DISTRICT_CURRENT"}
                    district_rows.append(district_data)
                else:
                    district_reason = "NO_STATION_WITH_PRE_AND_POST_MONSOON_IN_DISTRICT"
        tier = "A" if unit_data else "B" if district_data else "C"
        chosen = unit_data or district_data
        if chosen:
            examples.append({**chosen, "tier": tier})
        eligibility.append({**record, "tier": tier,
                            "exclusion_reason": (district_reason or unit_reason) if tier == "C" else "",
                            "why_not_tier_a": "" if tier == "A" else unit_reason,
                            "training_authorized": "NO"})
        linkage.append({**record, "tier": tier,
                        "unit_gwl_linked": "YES" if unit_data else "NO", "unit_gwl_reason": unit_reason,
                        "district_gwl_linked": "YES" if district_data else "NO",
                        "district_gwl_reason": district_reason,
                        "rainfall_linked": "NO", "rainfall_reason": "NO_VERIFIED_RAINFALL_SOURCE",
                        "et_linked": "NO", "et_reason": "UNIT_AND_QUANTITY_UNVERIFIED"})

    data_columns = base_columns + audit_columns + list(FEATURES) + ["official_category"]
    write_csv("unit_level_features.csv", data_columns, unit_rows)
    write_csv("district_approximate_features.csv", data_columns, district_rows)
    write_csv("training_examples.csv", ["tier"] + data_columns, examples)
    write_csv("label_environment_linkage.csv", list(linkage[0]), linkage)
    write_csv("training_eligibility.csv", list(eligibility[0]), eligibility)
    write_csv("feature_source_inventory.csv", list(inventory[0]), inventory)

    quality = []
    for tier in ("A", "B"):
        subset = [e for e in examples if e["tier"] == tier]
        for name in FEATURES:
            got = [float(e[name]) for e in subset if e[name] != ""]
            quality.append({"tier": tier, "feature": name, "rows": len(subset), "missing": len(subset) - len(got),
                            "min": min(got, default=""), "median": round(stats.median(got), 4) if got else "",
                            "max": max(got, default="")})
    write_csv("feature_quality_audit.csv", list(quality[0]), quality)

    def tally(rows, *keys):
        c = Counter(tuple(str(r[k]) for k in keys) for r in rows)
        return {" | ".join(k): v for k, v in sorted(c.items())}

    schema = {
        "status": "EXPERIMENTAL", "data": "REAL (official labels, NWDP observations)",
        "identifier_columns": base_columns, "audit_columns": audit_columns + ["tier"],
        "feature_columns": list(FEATURES), "target_column": "official_category", "classes": list(CLASSES),
        "never_predictors": ["official_category", "stage_of_extraction_pct", "category_original"],
        "cutoff": "31 March of the assessment year (not yet approved by the operator)",
        "window": "1 April of year-1 to 31 March of year",
        "groundwater": "NWDP manual, unit m, positive = depth below ground (PROVISIONAL)",
        "station_rule": "pre-monsoon (Apr-Jun) and post-monsoon (Oct-Dec) reading required in the window",
        "rainfall": "NOT INCLUDED", "evapotranspiration": "NOT INCLUDED",
    }
    (OUT / "real_feature_schema.json").write_text(json.dumps(schema, indent=1), encoding="utf-8")
    passing = sum(not label_exclusion(r) for r in labels)
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "EXPERIMENTAL; training NOT authorized",
        "inputs": {"crosswalk_sha256": sha256(crosswalk_path),
                   "nwdp_files_used": sum(i["decision"] == "USED" for i in inventory)},
        "groundwater_counters": dict(counters),
        "station_assignment": {"block": dict(block_counts), "district": dict(district_counts)},
        "pilot_primary_labels": len(labels), "labels_passing_label_rules": passing,
        "tier_counts": dict(Counter(e["tier"] for e in eligibility)),
        "unit_gwl_linked": len(unit_rows), "district_gwl_linked": len(district_rows),
        "rainfall_linked": 0, "et_linked": 0, "gwl_and_rainfall_linked": 0, "all_three_linked": 0,
        "examples_after_cutoff_violations": sum(e["last_observation_used"] > e["feature_cutoff_date"] for e in examples),
        "unique_units": {t: len({e["unit_key"] for e in examples if e["tier"] == t}) for t in "AB"},
        "districts": {t: len({e["district_lgd_code"] for e in examples if e["tier"] == t}) for t in "AB"},
        "by_tier_year": tally(examples, "tier", "assessment_year"),
        "by_tier_class": tally(examples, "tier", "official_category"),
        "by_tier_state_year_class": tally(examples, "tier", "state", "assessment_year", "official_category"),
        "exclusions": tally([e for e in eligibility if e["tier"] == "C"], "exclusion_reason"),
        "why_not_tier_a": tally([e for e in eligibility if e["tier"] != "A"], "why_not_tier_a"),
        "outputs_sha256": {p.name: sha256(p) for p in sorted(OUT.glob("*.csv"))},
    }
    (OUT / "feature_readiness_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("outputs_sha256", "by_tier_state_year_class")},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
