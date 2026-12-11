"""Step 4 H12 tests on a synthetic fixture project (temporary directory; no live data, checkpoint or network)."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import shutil
import tempfile
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from offline_followup import step3_v3_corrections as v3
from offline_followup import step4_h12_dataset as s4

GWL_HEADER = ["state", "district_source", "district_canonical", "agency", "station_code", "station_name", "latitude",
              "longitude", "data_time", "data_value", "unit", "datatype_code", "description", "acquisition_mode",
              "source_dataset", "source_checkpoint", "source_window_id", "verification_status",
              "reconciliation_status", "quality_flags"]
RF_HEADER = ["state", "agency", "acquisition_mode", "station_code", "rain_day", "period_start_exclusive",
             "period_end_inclusive", "daily_mm", "aggregation_tier", "primary_eligible", "regime", "verified_zero",
             "n_readings", "reading_times", "identical_copies_total", "latitude", "longitude", "source_refs"]
LABEL_HEADER = ["source_record_id", "official_report", "assessment_year", "state", "district", "unit_name",
                "unit_type", "official_category", "label_publication_date", "source_page", "correction_status",
                "conflict_status", "training_eligibility", "exclusion_reason", "label_publication_date_v1",
                "publication_date_source", "publication_date_status", "source_document_sha256", "district_lgd_code",
                "unit_identity", "unit_identity_system", "polygon_vintage", "earliest_witness_document",
                "earliest_witness_posted", "accepted_witness_record_ids", "earliest_verified_availability"]
STATES2 = ("Madhya Pradesh", "Rajasthan")


def sq(x0, y0, x1, y1):
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def write_geojson(path: Path, feats):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"type":"FeatureCollection","name":"x","features":[\n')
        for i, (props, geom) in enumerate(feats):
            f.write(("," if i else "") + json.dumps({"type": "Feature", "properties": props, "geometry": geom}) + "\n")
        f.write("]}\n")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def gwl_row(state, agency, code, mode, lat, lon, dt, val, dc="HGZ", flags="", district="DIST"):
    return [state, district, district.lower(), agency, code, code, lat, lon, dt, val, "m", dc, "", mode, "GWATERLVL",
            "MAIN", "w", "VERIFIED_COMPLETE", "MAIN_VERIFIED", flags]


class Fixture:
    """MP = lon 75-80 / lat 21-26 (blocks 1001 west, 1002 east); RJ = lon 70-75 / lat 24-30 (block 2001).
    Target year 2023: window 2021-04-01 .. 2022-03-31."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="s4_fixture_")).resolve()
        r = self.root
        write_geojson(r / "geo/states.geojson", [
            ({"aquaviz_state": "Madhya Pradesh"}, sq(75, 21, 80, 26)),
            ({"aquaviz_state": "Rajasthan"}, sq(70, 24, 75, 30))])
        write_geojson(r / "geo/blocks.geojson", [
            ({"aquaviz_state": "Madhya Pradesh", "block_lgd": 1001, "district": "Westdist", "block_name": "W"},
             sq(75, 21, 77.5, 26)),
            ({"aquaviz_state": "Madhya Pradesh", "block_lgd": 1002, "district": "Eastdist", "block_name": "E"},
             sq(77.5, 21, 80, 26)),
            ({"aquaviz_state": "Rajasthan", "block_lgd": 2001, "district": "Rdist", "block_name": "R"},
             sq(70, 24, 75, 30))])
        # ---------------- GWL partitions
        rows = []
        A = ("Madhya Pradesh", "Madhya Pradesh GW", "A_OK", "Manual", "23.0", "76.0")
        for dt, v in (("2021-04-15", 5.0), ("2021-05-10", 6.0), ("2021-10-15", 2.0), ("2021-11-20", 3.0),
                      ("2022-03-31T23:00:00", 7.0),                  # cutoff day counts (any hour)
                      ("2022-04-01T00:00:00", 9.0)):                 # after C(2023): T=2024 window only
            rows.append(gwl_row(*A, dt, v))
        B = ("Madhya Pradesh", "Madhya Pradesh GW", "B_ZERO", "Telemetric", "0", "0")
        for dt in ("2021-04-15", "2021-05-10", "2021-10-15", "2021-11-20"):
            rows.append(gwl_row(*B, dt, -4.0, dc="GGZ"))
        D = ("Madhya Pradesh", "Madhya Pradesh GW", "D_FLAG", "Manual", "23.0", "78.0")
        for dt in ("2021-04-15", "2021-10-15", "2021-11-20"):
            rows.append(gwl_row(*D, dt, 4.0))
        rows.append(gwl_row(*D, "2021-05-20", 4.5, flags="CONFLICT_FLAGGED"))        # would make 4 readings
        rows.append(gwl_row(*D, "2026-01-15", 4.5, flags="CONFLICT_FLAGGED"))        # outside every window
        E = ("Madhya Pradesh", "Madhya Pradesh GW", "E_MS4", "Telemetric", "23.5", "76.5")
        for dt in ("2021-04-15", "2021-05-10", "2021-10-15", "2021-11-20"):
            rows.append(gwl_row(*E, dt, 400.0, dc="MS4"))
        S = ("Madhya Pradesh", "Madhya Pradesh GW", "S_SWAP", "Manual", "76.2", "22.0")    # swapped lat/lon
        for dt in ("2021-04-15", "2021-05-10", "2021-10-15", "2021-11-20"):
            rows.append(gwl_row(*S, dt, 5.0, district="Westdist"))
        X = ("Rajasthan", "Rajasthan GW", "X_IN_MP", "Manual", "23.0", "76.1")       # RJ-filed, located in MP
        for dt in ("2021-04-15", "2021-05-10", "2021-10-15", "2021-11-20"):
            rows.append(gwl_row(*X, dt, 5.0))
        parts = []
        for st in STATES2:
            p = r / "gwl/partitions" / st.lower().replace(" ", "_") / f"{st.lower().replace(' ', '_')}_all.csv.gz"
            p.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(p, "wt", encoding="utf-8", newline="") as f:
                w = csv.writer(f); w.writerow(GWL_HEADER); w.writerows([x for x in rows if x[0] == st])
            parts.append({"path": str(p.relative_to(r)).replace("\\", "/"), "sha256": sha(p)})
        (r / "gwl/export_manifest.json").write_text(json.dumps({"partition_files": parts}), encoding="utf-8")
        (r / "gwlv3").mkdir()
        with gzip.open(r / "gwlv3/gwl_station_window_eligibility_v3.csv.gz", "wt", encoding="utf-8") as f:
            f.write("state,target_year,acquisition_mode,agency,station_code,datatype_codes,n_readings,"
                    "primary_eligible_ge4_same_cycle,station_sign_class,sign_class_restricted_primary\n")
        # ---------------- rainfall daily partitions
        rf = []

        def add_days(state, agency, code, lat, lon, start, n, tier="A", mm=lambda i: float(i % 5)):
            for i in range(n):
                d = start + timedelta(days=i)
                v = mm(i)
                rf.append({"state": state, "agency": agency, "acquisition_mode": "Manual", "station_code": code,
                           "rain_day": d.isoformat(), "period_start_exclusive": f"{d - timedelta(days=1)}T08:30:00",
                           "period_end_inclusive": f"{d}T08:30:00", "daily_mm": v, "aggregation_tier": tier,
                           "primary_eligible": tier == "A", "regime": "SINGLE_DAILY_REPORT",
                           "verified_zero": tier == "A" and v == 0.0, "n_readings": 1, "reading_times": "",
                           "identical_copies_total": 1, "latitude": lat, "longitude": lon,
                           "source_refs": f"rainfall/{state.replace(' ', '_')}/Q_1/{agency}/2021/w/p.json.gz#{i}"})
        ws = date(2021, 4, 1)
        add_days("Madhya Pradesh", "Madhya Pradesh SW", "R1_FULL", "23.0", "76.0", ws, 365)
        add_days("Madhya Pradesh", "Madhya Pradesh SW", "R3_82PCT", "23.0", "78.0", ws, 300)
        add_days("Madhya Pradesh", "Rajasthan SW", "R2_IN_RJ", "26.0", "72.0", ws, 365)       # filed MP, sits in RJ
        add_days("Madhya Pradesh", "CWC", "R4_TIERB", "23.0", "78.1", ws, 365, tier="B")
        files = {}
        for st in STATES2:
            for yr in ("2021", "2022"):
                sel = [x for x in rf if x["state"] == st and x["rain_day"][:4] == yr]
                rel = f"state={st.replace(' ', '_')}/year={yr}/mps_daily_{st.replace(' ', '_')}_{yr}.csv.gz"
                p = r / "rf" / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(p, "wt", encoding="utf-8", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=RF_HEADER); w.writeheader(); w.writerows(sel)
                files[rel] = {"rows": len(sel), "sha256": sha(p)}
        (r / "rf/manifest.json").write_text(json.dumps({"files": files}), encoding="utf-8")
        with open(r / "rf/rainfall_station_window_missing_day_manifest.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["state", "agency", "station_code", "target_year", "accepted_tier_A_days",
                        "accepted_tier_A_or_B_days"])
            for code, ag, a, ab in (("R1_FULL", "Madhya Pradesh SW", 365, 365), ("R3_82PCT", "Madhya Pradesh SW",
                                    300, 300), ("R2_IN_RJ", "Rajasthan SW", 365, 365), ("R4_TIERB", "CWC", 0, 365)):
                w.writerow(["Madhya Pradesh", ag, code, 2023, a, ab])
        # ---------------- labels
        lab = []

        def label(rid, year, unit, cat, elig="YES", reason="", avail="2022-06-01", system="LGD_BLOCK", vint="2017"):
            lab.append({"source_record_id": rid, "official_report": "DOC", "assessment_year": str(year),
                        "state": "Madhya Pradesh", "district": "Westdist" if unit == "1001" else "Eastdist",
                        "unit_name": f"U{unit}", "unit_type": "BLOCK", "official_category": cat,
                        "label_publication_date": avail, "source_page": "p1", "correction_status": "UNCHANGED",
                        "conflict_status": "NONE", "training_eligibility": elig, "exclusion_reason": reason,
                        "label_publication_date_v1": avail, "publication_date_source": "inv",
                        "publication_date_status": "VERIFIED_DOCUMENT_POSTING", "source_document_sha256": "abc",
                        "district_lgd_code": "11" if unit == "1001" else "12", "unit_identity": unit,
                        "unit_identity_system": system, "polygon_vintage": vint, "earliest_witness_document": "",
                        "earliest_witness_posted": "", "accepted_witness_record_ids": "",
                        "earliest_verified_availability": avail})
        label("L2023a", 2023, "1001", "Safe", avail="2024-02-01")
        label("L2023b", 2023, "1002", "Critical", avail="2024-02-01")
        label("L2022a", 2022, "1001", "Over-Exploited", avail="2021-06-01")      # available before C(2023)
        label("L2024late", 2024, "1001", "Safe", avail="")                       # unknown date: never available
        label("Lgeo", 2023, "", "Safe", elig="NO", reason="BOUNDARY_NOT_VINTAGE_VERIFIED(HISTORICAL)", system="",
              vint="")
        label("Lsal", 2023, "1002", "Saline", elig="NO", reason="LABEL_NOT_VERIFIED_FOUR_CLASS(VERIFIED_SALINE)")
        (r / "labels").mkdir()
        with open(r / "labels/labels.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=LABEL_HEADER); w.writeheader(); w.writerows(lab)
        pins = {"labels/labels.csv": sha(r / "labels/labels.csv"), "rf/manifest.json": sha(r / "rf/manifest.json")}
        self.inp = s4.Inputs(root=r, gwl_export="gwl", gwl_v3="gwlv3", mps_v3="rf", labels="labels/labels.csv",
                             blocks="geo/blocks.geojson", states="geo/states.geojson", raw_rainfall="raw",
                             pins=pins, pilot_states=STATES2)

    def approvals(self, approve=True, variants=False, name="decisions.json") -> Path:
        opts = dict(s4.IMPLEMENTED_OPTIONS)
        if variants:
            opts.update({k: v for k, v in s4.VARIANT_OPTIONS.values()})
        dec = {"decisions": {k: ({"status": "APPROVED", "approved_option": v, "approved_by": "fixture operator",
                                  "approved_on": "2026-12-10T12:00:00+05:30"} if approve else {"status": "PENDING"})
                             for k, v in opts.items()}}
        p = self.root / name
        p.write_text(json.dumps(dec), encoding="utf-8")
        return p

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


def read_csv(p: Path):
    op = gzip.open if p.suffix == ".gz" else open
    with op(p, "rt", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class CoordinateAndLocationTests(unittest.TestCase):
    def test_zero_zero_lat_eq_lon_out_of_range_and_swap_classes(self):
        self.assertEqual(s4.coordinate_class("0", "0")[0], "INVALID_ZERO_ZERO")
        self.assertEqual(s4.coordinate_class("0.0", "0.000")[0], "INVALID_ZERO_ZERO")
        self.assertEqual(s4.coordinate_class("24.9575", "24.9575")[0], "INVALID_LAT_EQUALS_LON")
        self.assertEqual(s4.coordinate_class("83.334", "21.244")[0], "SWAP_CANDIDATE")
        self.assertEqual(s4.coordinate_class("", "80")[0], "INVALID_MISSING_OR_NONNUMERIC")
        self.assertEqual(s4.coordinate_class("50", "10")[0], "INVALID_OUT_OF_RANGE")
        self.assertEqual(s4.coordinate_class("21.2", "83.3")[0], "IN_RANGE")

    def test_swap_is_proposed_never_applied(self):
        d = s4.decide_location("Odisha", "SWAP_CANDIDATE", None, "Odisha", None, "Odisha", True, None, 0.0)
        self.assertEqual(d["location_status"], "QUARANTINED_SWAP_CORRECTION_PROPOSED")
        self.assertEqual(d["correction_confidence"], "HIGH")
        self.assertFalse(d["usable_for_block_matching"])
        d = s4.decide_location("Odisha", "SWAP_CANDIDATE", None, None, None, "Madhya Pradesh", False, None, 0.0)
        self.assertEqual(d["location_status"], "QUARANTINED_SWAP_UNSUPPORTED")
        self.assertFalse(d["usable_for_block_matching"])

    def test_invalid_coordinates_never_usable(self):
        for cls in ("INVALID_ZERO_ZERO", "INVALID_LAT_EQUALS_LON", "INVALID_OUT_OF_RANGE",
                    "INVALID_MISSING_OR_NONNUMERIC"):
            d = s4.decide_location("Rajasthan", cls, None, "Rajasthan", None, None, False, None, 0.0)
            self.assertEqual(d["location_status"], cls)
            self.assertFalse(d["usable_for_block_matching"])

    def test_cross_state_rainfall_station_is_never_assigned_by_query_state(self):
        # filed under Odisha (query state) but the coordinates are in MP and the agency is MP's
        d = s4.decide_location("Odisha", "IN_RANGE", "Madhya Pradesh", "Madhya Pradesh", None, None, False, None, 0)
        self.assertEqual(d["location_status"], "QUARANTINED_CROSS_STATE_RELOCATION_PROPOSED")
        self.assertEqual(d["proposed_state"], "Madhya Pradesh")
        self.assertFalse(d["usable_for_block_matching"])
        # no corroboration -> evidence conflict
        d = s4.decide_location("Odisha", "IN_RANGE", "Madhya Pradesh", None, None, None, False, None, 0)
        self.assertEqual(d["location_status"], "QUARANTINED_EVIDENCE_CONFLICT")
        # located in the filed state but operated by another state's agency -> conflict
        d = s4.decide_location("Madhya Pradesh", "IN_RANGE", "Madhya Pradesh", "Rajasthan", None, None, False, None, 0)
        self.assertEqual(d["location_status"], "QUARANTINED_EVIDENCE_CONFLICT")
        # outside every pilot polygon
        d = s4.decide_location("Rajasthan", "IN_RANGE", None, None, None, None, False, 340.0, 0)
        self.assertEqual(d["location_status"], "OUTSIDE_PILOT_STATE_POLYGONS")
        d = s4.decide_location("Madhya Pradesh", "IN_RANGE", None, None, None, None, False, 1.2, 0)
        self.assertEqual(d["location_status"], "OUTSIDE_FILED_STATE_POLYGON_NEAR_BOUNDARY")
        self.assertFalse(d["usable_for_block_matching"])

    def test_inconsistent_coordinates_quarantined(self):
        self.assertGreater(s4.spread_km([("23.0", "76.0"), ("23.1", "76.0")]), 10)
        d = s4.decide_location("Madhya Pradesh", "IN_RANGE", "Madhya Pradesh", None, None, None, False, None, 11.0)
        self.assertEqual(d["location_status"], "QUARANTINED_COORDINATE_INCONSISTENT")

    def test_code_namespace_corroborates_relocation(self):
        self.assertEqual(s4.code_namespace_state("RJBLR0675"), "Rajasthan")
        self.assertEqual(s4.code_namespace_state("026MP31Rjngr"), "Madhya Pradesh")
        self.assertIsNone(s4.code_namespace_state("040-lgdhyd"))
        d = s4.decide_location("Odisha", "IN_RANGE", "Madhya Pradesh", "Madhya Pradesh", None, None, False, None, 0,
                               namespace_st="Madhya Pradesh")
        self.assertEqual((d["location_status"], d["correction_confidence"]),
                         ("QUARANTINED_CROSS_STATE_RELOCATION_PROPOSED", "HIGH"))
        # agency and namespace agree with each other but contradict the coordinates -> conflict, not relocation
        d = s4.decide_location("Rajasthan", "IN_RANGE", "Madhya Pradesh", "Rajasthan", None, None, False, None, 0,
                               namespace_st="Rajasthan")
        self.assertEqual(d["location_status"], "QUARANTINED_EVIDENCE_CONFLICT")

    def test_cgwb_code_location(self):
        lat, lon = s4.cgwb_code_location("210139081065001")
        self.assertAlmostEqual(lat, 21 + 1 / 60 + 39 / 3600, places=6)
        self.assertAlmostEqual(lon, 81 + 6 / 60 + 50 / 3600, places=6)
        self.assertIsNone(s4.cgwb_code_location("CGWBHU2247"))
        self.assertIsNone(s4.cgwb_code_location("219939081065001"))      # minutes >= 60
        self.assertEqual(s4.agency_state("Rajasthan SW"), "Rajasthan")
        self.assertEqual(s4.agency_state("Madhya Pradesh GW"), "Madhya Pradesh")
        self.assertIsNone(s4.agency_state("CWC"))


class PolygonMatchingTests(unittest.TestCase):
    def setUp(self):
        self.lay = s4.PolygonLayer()
        self.lay.add("A", {"state": "S"}, sq(0, 0, 10, 10))
        self.lay.add("B", {"state": "S"}, sq(10, 0, 20, 10))
        hole = {"type": "Polygon", "coordinates": [[[30, 0], [40, 0], [40, 10], [30, 10], [30, 0]],
                                                   [[33, 3], [37, 3], [37, 7], [33, 7], [33, 3]]]}
        self.lay.add("H", {"state": "S"}, hole)
        self.lay.add("O", {"state": "T"}, sq(50, 0, 60, 10))
        self.lay.add("O2", {"state": "T"}, sq(55, 0, 65, 10))            # overlaps O

    def test_station_to_block_matching(self):
        self.assertEqual(s4.assign_block(self.lay, "S", 5, 5), ("ASSIGNED", "A"))
        self.assertEqual(s4.assign_block(self.lay, "S", 15, 5), ("ASSIGNED", "B"))
        self.assertEqual(s4.assign_block(self.lay, "S", 35, 5)[0], "NO_BLOCK_POLYGON_CONTAINS_POINT")   # in hole
        self.assertEqual(s4.assign_block(self.lay, "S", 31, 5), ("ASSIGNED", "H"))
        self.assertEqual(s4.assign_block(self.lay, "S", 25, 5)[0], "NO_BLOCK_POLYGON_CONTAINS_POINT")
        self.assertEqual(s4.assign_block(self.lay, "T", 57, 5)[0], "QUARANTINED_MULTIPLE_BLOCK_POLYGONS")
        self.assertEqual(s4.assign_block(self.lay, "S", 52, 5)[0], "QUARANTINED_STATE_AND_BLOCK_LAYER_DISAGREE")

    def test_boundary_distance(self):
        self.assertAlmostEqual(self.lay.distance_km("A", 11.0, 5.0), 111.32 * 1.0, delta=1.0)
        self.assertLess(self.lay.distance_km("A", 5.0, 5.0), 600)
        with self.assertRaises(ValueError):
            self.lay.add("A", {}, sq(0, 0, 1, 1))


class GroundwaterQualityTests(unittest.TestCase):
    def test_conflict_flag_and_forbidden_codes_rejected(self):
        self.assertEqual(s4.gwl_row_admissible("CONFLICT_FLAGGED", "HGZ"), "EXCLUDED_CONFLICT_FLAGGED")
        self.assertEqual(s4.gwl_row_admissible("SOMETHING", "GGZ"), "EXCLUDED_OTHER_QUALITY_FLAG")
        self.assertEqual(s4.gwl_row_admissible("", "MS4"), "EXCLUDED_CODE_DERIVED_FROM_GGZ_RESTRICTED")
        self.assertEqual(s4.gwl_row_admissible("", "MSL"), "EXCLUDED_CODE_DATUM_UNVERIFIED_RESTRICTED")
        self.assertEqual(s4.gwl_row_admissible("", "XYZ"), "EXCLUDED_CODE_UNKNOWN_DATATYPE_RESTRICTED")
        self.assertEqual(s4.gwl_row_admissible("", "GGZ"), "OK")
        with self.assertRaises(ValueError):
            v3.check_feature_codes({"GGZ", "MS4"})

    def test_ms4_cannot_enter_through_predictor_names(self):
        for bad in ("gwl_ms4_depth_m", "gwl_msl_level", "official_category", "label_publication_date",
                    "stage_of_extraction", "baseline_persistence_prior_category", "future_rain",
                    "earliest_verified_availability", "scenario_joint_gwl_rf_eligible", "unknown_column"):
            with self.assertRaises(ValueError, msg=bad):
                s4.check_predictor_columns([bad])
        s4.check_predictor_columns(["gwl_manual_pre_monsoon_depth_m", "rf_mean_daily_mm"])

    def test_split_step2_reasons(self):
        lab, geo, unk = s4.split_step2_reasons("URBAN_UNIT_EXCLUDED_FROM_BLOCK_PILOT;BOUNDARY_NOT_VINTAGE_VERIFIED(X)")
        self.assertEqual((len(lab), len(geo), unk), (1, 1, []))
        self.assertEqual(s4.split_step2_reasons("NEW_REASON(Y)")[2], ["NEW_REASON(Y)"])


class LabelTimingTests(unittest.TestCase):
    def test_exact_cutoff_and_publication_gating(self):
        self.assertEqual(s4.cutoff(2025), date(2024, 3, 31))
        r = {"earliest_verified_availability": "2024-03-31"}
        self.assertTrue(s4.label_available_by(r, s4.cutoff(2025)))
        self.assertFalse(s4.label_available_by({"earliest_verified_availability": "2024-04-01"}, s4.cutoff(2025)))
        self.assertFalse(s4.label_available_by({"earliest_verified_availability": ""}, s4.cutoff(2025)))

    def test_persistence_prior_respects_availability(self):
        rows = [{"unit_identity": "1", "assessment_year": "2022", "official_category": "Safe",
                 "earliest_verified_availability": "2023-06-07"},
                {"unit_identity": "1", "assessment_year": "2023", "official_category": "Critical",
                 "earliest_verified_availability": "2025-01-10"}]
        self.assertEqual(s4.persistence_prior(rows, "1", 2025), ("Safe", "2022"))      # 2023 posted after C(2025)
        self.assertEqual(s4.persistence_prior(rows, "1", 2024), ("", ""))              # 2022 posted after C(2024)


class RainfallCoverageTests(unittest.TestCase):
    def test_coverage_threshold_and_missing_days_not_zero(self):
        self.assertEqual(s4.window_days(2025), 366)
        self.assertEqual(s4.coverage_days(366, 0.90), 330)
        self.assertEqual(s4.coverage_days(365, 0.90), 329)
        days = [(date(2021, 4, 1) + timedelta(days=i), 10.0) for i in range(328)]
        self.assertIsNone(s4.rain_station_features(days, 2023))                         # 328 < 329
        days.append((date(2022, 3, 31), 0.0))
        f = s4.rain_station_features(days, 2023)
        self.assertAlmostEqual(f["mean"], 328 * 10.0 / 329)                             # rate over accepted days
        self.assertAlmostEqual(f["completeness"], 329 / 365)


class ApprovalGateTests(unittest.TestCase):
    def test_pending_or_wrong_option_refused(self):
        self.assertTrue(s4.check_approvals({}))
        dec = {"decisions": {k: {"status": "APPROVED", "approved_option": v, "approved_by": "op",
                                 "approved_on": "2026-12-10T10:00:00+05:30"} for k, v in s4.IMPLEMENTED_OPTIONS.items()}}
        self.assertEqual(s4.check_approvals(dec), [])
        dec["decisions"]["V3-D5"]["approved_option"] = "TIER_A_GE80"
        self.assertTrue(any("V3-D5" in p for p in s4.check_approvals(dec)))
        dec["decisions"]["V3-D5"]["approved_option"] = s4.IMPLEMENTED_OPTIONS["V3-D5"]
        dec["decisions"]["V3-D1"]["approved_by"] = ""
        self.assertTrue(any("V3-D1" in p for p in s4.check_approvals(dec)))

    def test_live_decision_file_records_the_level1_operator_approvals(self):
        # Level 1 (2026-12-10): the operator approved the mandatory decisions plus V3-D4 and S4-D4; V3-D2, S4-D1 and
        # V3-D8 were not decided. Read only. Was test_live_decision_file_is_pending_and_blocks_the_build (Step 4).
        p = Path(__file__).resolve().parents[2] / "config" / "step4_h12_operator_decisions.json"
        dec = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(s4.check_approvals(dec), [])
        self.assertEqual(dec["approval_record"]["approved_by"], "Jaswanth (operator)")
        for k in s4.MANDATORY_FOR_BUILD:
            rec = dec["decisions"][k]
            self.assertTrue(rec["mandatory_for_build"])
            self.assertEqual(rec["approved_option"], s4.IMPLEMENTED_OPTIONS[k])
            self.assertEqual(rec["approved_option"], rec["recommended_option"])
            self.assertEqual(rec["approved_by"], "Jaswanth (operator)")
            self.assertTrue(rec["approved_on"].endswith("+05:30"))
        self.assertEqual(dec["decisions"]["V3-D4"]["approved_option"], "GE4_PRIMARY_PLUS_SEPARATE_GE2_MANUAL_VARIANT")
        self.assertEqual(dec["decisions"]["S4-D4"]["approved_option"], "AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY")
        for k in ("V3-D2", "S4-D1", "V3-D8"):
            self.assertEqual(dec["decisions"][k]["status"], "PENDING")
        broken = json.loads(json.dumps(dec))
        broken["decisions"]["V3-D3"]["status"] = "PENDING"
        self.assertTrue(any("V3-D3" in x for x in s4.check_approvals(broken)))


class FixtureEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = Fixture()
        cls.out1 = cls.fx.root / "out1"
        cls.out2 = cls.fx.root / "out2"
        quiet = lambda *a, **k: None
        cls.summary = s4.run_qa(cls.fx.inp, cls.out1, log=quiet)
        s4.run_qa(cls.fx.inp, cls.out2, log=quiet)
        cls.cands = {r["source_record_id"]: r for r in read_csv(cls.out1 / "h12_candidate_abstention_manifest_DRY_RUN.csv")}
        cls.qa = {(r["kind"], r["station_code"]): r for r in read_csv(cls.out1 / "geographic_station_qa_manifest.csv")}
        cls.gwe = {(r["station_code"], r["target_year"]): r
                   for r in read_csv(cls.out1 / "gwl_quality_eligibility_manifest.csv.gz")}

    @classmethod
    def tearDownClass(cls):
        cls.fx.cleanup()

    def test_conflict_flagged_excluded_inside_and_outside_windows(self):
        self.assertEqual(self.summary["gwl_conflict_flagged_rows"], 2)
        self.assertEqual(self.summary["gwl_conflict_flagged_rows_inside_2022_2025_windows"], 1)
        d = self.gwe[("D_FLAG", "2023")]
        self.assertEqual(d["n_readings"], "3")                       # the flagged 4th reading is not counted
        self.assertEqual(d["primary_ge4_same_cycle"], "False")

    def test_ms4_station_never_in_eligibility(self):
        self.assertNotIn(("E_MS4", "2023"), self.gwe)
        st = self.summary["gwl_rows_by_state_and_status"]
        self.assertEqual(st.get("Madhya Pradesh|EXCLUDED_CODE_DERIVED_FROM_GGZ_RESTRICTED"), 4)   # first guard
        self.assertFalse([k for k in st if k.startswith("Madhya Pradesh|MS4:")])                 # never depth-tested
        for r in self.gwe.values():
            self.assertTrue(set(r["datatype_codes"].split("+")) <= {"GGZ", "HGZ"})

    def test_exact_h12_cutoff(self):
        a = self.gwe[("A_OK", "2023")]
        self.assertEqual(a["n_readings"], "5")                       # 31 Mar 2022 23:00 counted; 1 Apr 2022 not
        self.assertEqual(self.gwe[("A_OK", "2024")]["n_readings"], "1")   # only 2022-04-01 is in T=2024's window

    def test_coordinate_defects_excluded(self):
        self.assertEqual(self.qa[("GWL", "B_ZERO")]["location_status"], "INVALID_ZERO_ZERO")
        s = self.qa[("GWL", "S_SWAP")]
        self.assertEqual(s["location_status"], "QUARANTINED_SWAP_CORRECTION_PROPOSED")
        self.assertEqual((s["latitude_proposed"], s["longitude_proposed"]), ("22.0", "76.2"))
        self.assertEqual(s["proposed_block"], "1001")
        self.assertEqual(s["correction_applied_in_primary"], "False")
        self.assertEqual(self.qa[("GWL", "X_IN_MP")]["location_status"], "QUARANTINED_EVIDENCE_CONFLICT")
        self.assertEqual(self.qa[("RAINFALL", "R2_IN_RJ")]["location_status"],
                         "QUARANTINED_CROSS_STATE_RELOCATION_PROPOSED")
        self.assertEqual(self.qa[("GWL", "A_OK")]["block_lgd"], "1001")
        excl = {r["station_code"] for r in read_csv(self.out1 / "geographic_exclusion_manifest.csv")}
        self.assertTrue({"B_ZERO", "S_SWAP", "X_IN_MP", "R2_IN_RJ"} <= excl)
        self.assertNotIn("A_OK", excl)

    def test_block_eligibility_joint_and_abstention(self):
        c = self.cands["L2023a"]
        self.assertEqual(c["scenario_joint_gwl_rf_eligible"], "True")
        self.assertEqual(c["gwl_manual_stations_primary_gate_sign_restricted"], "1")
        self.assertEqual(c["rf_tier_A_ge90"], "1")
        self.assertEqual(c["baseline_persistence_prior_category"], "Over-Exploited")
        e = self.cands["L2023b"]
        self.assertEqual(e["scenario_joint_gwl_rf_eligible"], "False")
        self.assertEqual(e["scenario_all_abstention_reasons"],
                         "GWL_STATIONS_FAIL_FOUR_READING_SEASONAL_GATE;RF_TIER_A_COVERAGE_BELOW_90")
        self.assertEqual(e["rf_tier_A_ge80"], "1")
        self.assertEqual(e["rf_tier_AB_ge90_SENSITIVITY_ONLY"], "1")        # Tier B station only in sensitivity
        self.assertEqual(e["rf_tier_A_ge90"], "0")
        g = self.cands["Lgeo"]
        self.assertEqual((g["label_eligible"], g["geography_eligible"]), ("True", "False"))
        self.assertEqual(self.cands["L2024late"]["label_available_at_cutoff_of_own_year"], "False")

    def test_label_timing_flags(self):
        self.assertEqual(self.cands["L2022a"]["fit_eligible_when_heldout_2023"], "True")
        self.assertEqual(self.cands["L2023a"]["fit_eligible_when_heldout_2024"], "False")    # posted 2024-02-01
        self.assertEqual(self.cands["L2023a"]["fit_eligible_when_heldout_2025"], "True")

    def test_class_support_report(self):
        attr = {(r["state"], r["target_year"]): r
                for r in read_csv(self.out1 / "h12_block_attrition_by_state_year_DRY_RUN.csv")}
        a = attr[("Madhya Pradesh", "2023")]
        self.assertEqual((a["original_block_candidates"], a["valid_label"], a["valid_geography"],
                          a["gwl_eligible"], a["rf_eligible"], a["joint_gwl_rf_eligible"]),
                         ("4", "3", "2", "1", "1", "1"))
        cls = [r for r in read_csv(self.out1 / "h12_class_distribution_by_state_year_DRY_RUN.csv")
               if r["state"] == "Madhya Pradesh" and r["target_year"] == "2023"]
        joint = [r for r in cls if r["stage"] == "joint_gwl_rf_eligible"][0]
        self.assertEqual((joint["Safe"], joint["Critical"], joint["total"]), ("1", "0", "1"))
        self.assertIn("Critical", self.summary["chronological_populations_DRY_RUN"]["2023"][
            "classes_with_fewer_than_10_test_rows"])

    def test_rainfall_cross_checks(self):
        self.assertEqual(self.summary["rain_vs_missing_day_manifest"]["differences"],
                         {"tier_A_days": 0, "tier_A_or_B_days": 0})
        cov = [r for r in read_csv(self.out1 / "rainfall_temporal_coverage_audit.csv")
               if r["state"] == "Madhya Pradesh" and r["target_year"] == "2023"]
        by = {r["basis"]: r for r in cov}
        self.assertEqual(by["filed_under_state_v3_basis"]["tier_A_ge90"], "2")        # R1 + the RJ-sited R2
        self.assertEqual(by["located_and_block_assigned_PRIMARY_BASIS"]["tier_A_ge90"], "1")
        self.assertEqual(by["located_and_block_assigned_PRIMARY_BASIS"]["tier_AB_ge90_SENSITIVITY_ONLY"], "2")

    def test_qa_reproducible(self):
        for name in ("geographic_station_qa_manifest.csv", "gwl_quality_eligibility_manifest.csv.gz",
                     "h12_candidate_abstention_manifest_DRY_RUN.csv", "rainfall_temporal_coverage_audit.csv",
                     "h12_block_attrition_by_state_year_DRY_RUN.csv", "h12_feature_dictionary.csv"):
            self.assertEqual(sha(self.out1 / name), sha(self.out2 / name), name)

    def test_never_overwrites_a_published_release(self):
        with self.assertRaises(RuntimeError):
            s4.run_qa(self.fx.inp, self.out1, log=lambda *a: None)

    def test_pin_mismatch_refused(self):
        inp = s4.Inputs(**{**self.fx.inp.__dict__, "pins": {**self.fx.inp.pins, "labels/labels.csv": "0" * 64}})
        with self.assertRaises(RuntimeError):
            s4.verify_inputs(inp)

    def test_build_refused_without_approvals_and_writes_nothing(self):
        out = self.fx.root / "feat_refused"
        with self.assertRaises(s4.ApprovalMissing):
            s4.build_feature_table(self.fx.inp, out, self.fx.approvals(approve=False), log=lambda *a: None)
        self.assertFalse(out.exists())
        self.assertFalse(out.with_name(out.name + ".__building__").exists())

    def test_build_with_approvals_is_reproducible_and_leakage_safe(self):
        dec = self.fx.approvals(approve=True)
        m1 = s4.build_feature_table(self.fx.inp, self.fx.root / "feat1", dec, log=lambda *a: None)
        m2 = s4.build_feature_table(self.fx.inp, self.fx.root / "feat2", dec, log=lambda *a: None)
        self.assertEqual(m1["datasets"]["PRIMARY"]["sha256"], m2["datasets"]["PRIMARY"]["sha256"])
        self.assertTrue(m1["inputs_unchanged"])
        rows = read_csv(self.fx.root / "feat1" / "PRIMARY" / "h12_feature_table_gwl_rf_primary.csv.gz")
        self.assertEqual([(r["block_lgd"], r["target_year"]) for r in rows], [("1001", "2023")])
        r = rows[0]
        self.assertEqual(r["gwl_manual_n_stations"], "1")
        self.assertEqual(r["gwl_manual_pre_monsoon_depth_m"], "5.5000")      # median(5, 6)
        self.assertEqual(r["gwl_manual_post_monsoon_depth_m"], "2.5000")     # median(2, 3)
        self.assertEqual(r["gwl_manual_fluctuation_m"], "3.0000")
        self.assertEqual(r["gwl_manual_march_recession_depth_m"], "7.0000")
        self.assertEqual(r["gwl_telemetric_n_stations"], "0")               # the (0,0) and MS4 stations are out
        self.assertEqual(r["rf_n_stations"], "1")
        self.assertEqual(r["polygon_vintage"], "2017")
        self.assertEqual(r["assembly"], s4.RETROSPECTIVE)
        feats = [c["column"] for c in s4.feature_dictionary() if c["role"] == "FEATURE"]
        s4.check_predictor_columns(feats)
        self.assertNotIn("official_category", feats)

    # ---------------------------------------------------------------- Level 2: separate variant datasets
    def test_variants_not_built_without_their_own_decisions(self):
        m = s4.build_feature_table(self.fx.inp, self.fx.root / "feat_novar", self.fx.approvals(approve=True),
                                   log=lambda *a: None)
        self.assertEqual(m["datasets"]["PRIMARY"]["status"], "BUILT_PENDING_INDEPENDENT_VERIFICATION")
        for name in ("GWL_ONLY", "MANUAL_GE2"):
            self.assertEqual(m["datasets"][name]["status"], "NOT_AUTHORIZED")
            self.assertFalse((self.fx.root / "feat_novar" / name).exists())

    def test_three_datasets_are_separate_files_with_own_manifests(self):
        dec = self.fx.approvals(approve=True, variants=True, name="decisions_var.json")
        out = self.fx.root / "feat_var"
        m = s4.build_feature_table(self.fx.inp, out, dec, log=lambda *a: None)
        self.assertTrue(m["inputs_unchanged"])
        feats = [c["column"] for c in s4.feature_dictionary() if c["role"] == "FEATURE"]
        self.assertEqual(len(feats), 16)
        for name, spec in s4.DATASETS.items():
            d = out / name
            dm = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(dm["dataset"], name)
            self.assertEqual(sorted(dm["never_pool_with"]), sorted(k for k in s4.DATASETS if k != name))
            self.assertEqual(dm["sha256"], sha(d / spec["file"]))
            self.assertEqual(sorted(p.name for p in d.iterdir()),
                             sorted([spec["file"], "manifest.json", "feature_observation_dates.csv"]))
            rows = read_csv(d / spec["file"])
            self.assertEqual(len(rows), dm["rows"])
            for col in ("block_lgd", "district_lgd_code", "state", "target_year", "official_category",
                        "baseline_persistence_prior_category", *feats):
                self.assertIn(col, rows[0])
            for o in read_csv(d / "feature_observation_dates.csv"):
                for k in ("gwl_obs_last_date", "rf_obs_last_date"):
                    if o[k]:
                        self.assertLessEqual(o[k], o["prediction_cutoff"])
        self.assertEqual(m["datasets"]["GWL_ONLY"]["rows"], 1)
        self.assertEqual(m["datasets"]["MANUAL_GE2"]["rows"], 1)
        dm = json.loads((out / "GWL_ONLY" / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(all(c.startswith("gwl_") for c in dm["design_predictors"]))
        self.assertEqual(len(dm["design_predictors"]), 12)


def _cand(block="9", t=2023, cat="Safe"):
    c = {k: "" for k in ("state", "district_lgd_code", "label_publication_date", "earliest_verified_availability",
                         "prediction_cutoff", "fit_eligible_when_heldout_2023", "fit_eligible_when_heldout_2024",
                         "fit_eligible_when_heldout_2025", "baseline_persistence_prior_category",
                         "baseline_persistence_prior_year", "source_record_id", "source_document_sha256")}
    c.update({"candidate_id": f"{block}|{t}|x", "block_lgd": block, "target_year": t, "official_category": cat})
    return c


def _gwf(pre, post, dmin=date(2021, 4, 10), dmax=date(2021, 11, 20)):
    return {"pre": pre, "post": post, "fluct": pre - post, "window": (pre + post) / 2, "march": None,
            "dmin": dmin, "dmax": dmax}


class Level2FeatureRowTests(unittest.TestCase):
    ID_COLS = list(_cand().keys())
    FEATS = [c["column"] for c in s4.feature_dictionary() if c["role"] == "FEATURE"]
    RF = {"mean": 2.0, "jjas": 5.0, "wet": 0.2, "completeness": 0.95, "dmin": date(2021, 4, 1),
          "dmax": date(2022, 3, 31)}

    def _gw(self, primary=(), ge2=()):
        return {"primary": {("9", 2023, "Manual"): list(primary)} if primary else {},
                "ge2": {("9", 2023, "Manual"): list(ge2)} if ge2 else {}}

    def test_ge2_gate_uses_two_reading_manual_stations(self):
        gw = self._gw(primary=[_gwf(6, 2)], ge2=[_gwf(6, 2), _gwf(10, 4)])
        rf = {("9", 2023): [self.RF]}
        p, _ = s4._feature_row(_cand(), self.ID_COLS, gw, rf, "primary", True, self.FEATS)
        g, _ = s4._feature_row(_cand(), self.ID_COLS, gw, rf, "ge2", True, self.FEATS)
        self.assertEqual((p["gwl_manual_n_stations"], p["gwl_manual_pre_monsoon_depth_m"]), (1, "6.0000"))
        self.assertEqual((g["gwl_manual_n_stations"], g["gwl_manual_pre_monsoon_depth_m"]), (2, "8.0000"))

    def test_observation_after_cutoff_refused(self):
        gw = self._gw(primary=[_gwf(6, 2, dmax=date(2022, 4, 1))])           # one day after C(2023)
        with self.assertRaises(ValueError):
            s4._feature_row(_cand(), self.ID_COLS, gw, {("9", 2023): [self.RF]}, "primary", True, self.FEATS)

    def test_observation_before_window_refused(self):
        gw = self._gw(primary=[_gwf(6, 2, dmin=date(2021, 3, 31))])
        with self.assertRaises(RuntimeError):
            s4._feature_row(_cand(), self.ID_COLS, gw, {("9", 2023): [self.RF]}, "primary", True, self.FEATS)

    def test_gwl_only_rainfall_missing_is_never_zero_filled(self):
        gw = self._gw(primary=[_gwf(6, 2)])
        r, o = s4._feature_row(_cand(), self.ID_COLS, gw, {}, "primary", False, self.FEATS)
        self.assertEqual(r["rf_n_stations"], 0)
        for c in ("rf_mean_daily_mm", "rf_monsoon_jjas_mean_daily_mm", "rf_wet_day_fraction"):
            self.assertEqual(r[c], "")
        self.assertEqual(o["rf_obs_last_date"], "")
        with self.assertRaises(RuntimeError):                                  # PRIMARY needs rainfall
            s4._feature_row(_cand(), self.ID_COLS, gw, {}, "primary", True, self.FEATS)

    def test_variant_authorization_requires_exact_option(self):
        ok = {"status": "APPROVED", "approved_by": "op", "approved_on": "2026-12-10T12:00:00+05:30"}
        dec = {"decisions": {"V3-D4": dict(ok, approved_option="GE4_PRIMARY_ONLY"),
                             "S4-D4": dict(ok, approved_option="AUTHORIZE_SEPARATE_GWL_ONLY_SENSITIVITY")}}
        v = s4.authorized_variants(dec)
        self.assertTrue(v["MANUAL_GE2"])
        self.assertEqual(v["GWL_ONLY"], [])


if __name__ == "__main__":
    unittest.main()
