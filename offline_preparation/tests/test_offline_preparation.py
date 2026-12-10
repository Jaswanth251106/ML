import unittest
from datetime import date

from offline_preparation.features import leakage
from offline_preparation.geography import hierarchy as H
from offline_preparation.integration import schema as S
from offline_preparation.labels import evidence as E
from offline_preparation.modeling import gates, metrics, preprocess, splits


def rec(**k):
    r = {"record_id": "r1", "state": "Odisha", "district": "ANGUL", "assessment_unit_name": "ANUGUL",
         "assessment_unit_type": "BLOCK", "assessment_unit_id": "", "assessment_year": "2023", "official_category": "Safe",
         "stage_of_extraction_pct": "59.67", "annual_extractable_resource": "6965.28", "annual_groundwater_extraction": "4156.29",
         "source_doc_id": "OD-2023", "source_page_or_table": "p302", "source_sha256": "ab", "extraction_status": "EXTRACTED",
         "extraction_method": "xpdf text"}
    r.update(k)
    return r


class Labels(unittest.TestCase):
    def codes(self, r):
        return {f.code for f in E.validate_record(r)}

    def test_clean_record(self):
        self.assertEqual(self.codes(rec()) - {"NO_OFFICIAL_UNIT_ID"}, set())

    def test_missing_and_bad_values(self):
        self.assertIn("MISSING_FIELD", self.codes(rec(source_sha256="")))
        self.assertIn("INVALID_CLASS_NAME", self.codes(rec(official_category="Fine")))
        self.assertIn("BAD_ASSESSMENT_YEAR", self.codes(rec(assessment_year="23")))

    def test_stage_category_and_arithmetic(self):
        self.assertIn("STAGE_CATEGORY_INCONSISTENT", self.codes(rec(stage_of_extraction_pct="95.0", annual_groundwater_extraction="6600")))
        self.assertIn("STAGE_ARITHMETIC_MISMATCH", self.codes(rec(annual_groundwater_extraction="2000")))

    def test_ocr_digit_suspect_and_ocr_flag(self):
        c = self.codes(rec(stage_of_extraction_pct="5O.67", extraction_method="OCR"))
        self.assertTrue({"OCR_DIGIT_SUSPECT", "OCR_SOURCED", "STAGE_NOT_NUMERIC"} <= c)

    def test_thresholds_only_validate(self):
        self.assertEqual([E.gec_class(x) for x in (70, 70.01, 90, 90.01, 100, 100.01)],
                         ["Safe", "Semi-Critical", "Semi-Critical", "Critical", "Critical", "Over-Exploited"])

    def test_duplicates_conflicts_preserved(self):
        a, b = rec(record_id="a"), rec(record_id="b")
        self.assertEqual({f.code for f in E.duplicates_and_conflicts([a, b])}, {"DUPLICATE_RECORD"})
        c = rec(record_id="c", official_category="Critical")
        self.assertIn("CONFLICTING_CATEGORIES", {f.code for f in E.duplicates_and_conflicts([a, c])})

    def test_exceptional_kept_apart(self):
        four, other = E.split_exceptional([rec(), rec(record_id="s", official_category="Saline")])
        self.assertEqual((len(four), len(other)), (1, 1))

    def test_ladder_never_inferred(self):
        r = rec()
        f = E.validate_record(r)
        self.assertEqual(E.rung(r, f), "STRUCTURALLY_PARSED")
        self.assertEqual(E.rung(r, f, {"r1"}), "SOURCE_CHECKED")
        self.assertEqual(E.rung(r, f, {"r1"}, {"r1"}), "INDEPENDENTLY_VERIFIED")
        self.assertEqual(E.rung(r, f, {"r1"}, {"r1"}, {"r1"}), "APPROVED_FOR_TRAINING")
        self.assertEqual(E.rung(rec(official_category="Fine"), E.validate_record(rec(official_category="Fine")), {"r1"}, {"r1"}, {"r1"}), "TRANSCRIBED")


class Geography(unittest.TestCase):
    units = [{"state": "Tamil Nadu", "district": "Salem", "unit_name": "Attur", "unit_type": "TALUK", "unit_id": "T1", "lat": 1, "lon": 2},
             {"state": "Tamil Nadu", "district": "Salem", "unit_name": "Attur", "unit_type": "FIRKA", "unit_id": "F1", "lat": 1, "lon": 2}]

    def test_unit_type_is_identity(self):
        j = H.join_labels_to_units([{"record_id": "x", "state": "Tamil Nadu", "district": "SALEM", "assessment_unit_name": "ATTUR",
                                     "assessment_unit_type": "TALUK"}], self.units)[0]
        self.assertTrue(j["verified_join"] and j["unit"]["unit_id"] == "T1")

    def test_untyped_label_is_not_verified(self):
        j = H.join_labels_to_units([{"record_id": "x", "state": "Tamil Nadu", "district": "Salem", "assessment_unit_name": "Attur"}], self.units)[0]
        self.assertFalse(j["verified_join"])
        self.assertTrue(j["ambiguous"])

    def test_district_only_never_verified(self):
        j = H.join_labels_to_units([{"record_id": "x", "state": "Tamil Nadu", "district": "Salem", "assessment_unit_name": "Nowhere",
                                     "assessment_unit_type": "TALUK"}], self.units)[0]
        self.assertEqual((j["match_level"], j["verified_join"]), ("DISTRICT_ONLY", False))

    def test_audit_findings_and_type_guard(self):
        bad = self.units + [dict(self.units[0]), {"state": "X", "district": "d", "unit_name": "u", "unit_type": "BLOCK"}]
        codes = {f["code"] for f in H.audit_units(bad)}
        self.assertTrue({"DUPLICATE_UNIT_IDENTITY", "UNIT_ID_SHARED", "MISSING_COORDINATES"} <= codes)
        with self.assertRaises(ValueError):
            H.assert_same_unit_type(["TALUK", "FIRKA"])
        with self.assertRaises(ValueError):
            H.UnitKey("a", "b", "c", "VILLAGE")


class Integration(unittest.TestCase):
    def row(self, **k):
        r = {c: None for c in S.COLUMNS}
        r.update(date_range_end="2023-03-31", feature_cutoff_date="2023-03-31", **k)
        return r

    def test_row_rules(self):
        self.assertEqual(S.validate_row(self.row()), [])
        self.assertTrue(S.validate_row(self.row(et_annual_mm=3.0)))
        self.assertTrue(any("future" in p for p in S.validate_row({**self.row(), "date_range_end": "2023-04-01"})))

    def test_et_gate_blocks_until_verified(self):
        self.assertFalse(S.et_gate({"quantity_type": "ACTUAL", "unit": "mm", "source": "x", "coverage_pct": 90})["eligible"])
        self.assertTrue(S.et_gate({"quantity_type": "ACTUAL", "quantity_verified": True, "unit_verified": True, "unit": "mm",
                                   "source": "x", "coverage_pct": 90})["eligible"])

    def test_gwl_reference_not_mixed(self):
        self.assertEqual(S.normalize_gwl(5.0, "DEPTH_BELOW_GROUND_M")["depth_bgl_m"], 5.0)
        self.assertIsNone(S.normalize_gwl(120.0, "WATER_LEVEL_ELEVATION_M_AMSL")["depth_bgl_m"])
        with self.assertRaises(ValueError):
            S.normalize_gwl(1, "metres")

    def test_missing_rain_is_not_zero(self):
        d = {date(2023, 1, 1): 5.0, date(2023, 1, 2): None}
        out = S.rain_window_total(d, date(2023, 1, 1), date(2023, 1, 10))
        self.assertIsNone(out["total_mm"])
        full = {date(2023, 1, i): 1.0 for i in range(1, 11)}
        self.assertEqual(S.rain_window_total(full, date(2023, 1, 1), date(2023, 1, 10))["total_mm"], 10.0)


class Leakage(unittest.TestCase):
    def test_guard(self):
        self.assertEqual(leakage.forbidden_predictors(["gwl_mean_depth_m", "stage_of_extraction_pct", "official_category"]),
                         ["stage_of_extraction_pct", "official_category"])
        leakage.assert_no_leakage(["gwl_mean_depth_m"], [date(2023, 3, 31)], leakage.default_cutoff(2023))
        with self.assertRaises(ValueError):
            leakage.assert_no_leakage(["gwl_mean_depth_m"], [date(2023, 4, 1)], leakage.default_cutoff(2023))
        with self.assertRaises(ValueError):
            leakage.assert_no_leakage(["annual_extractable_resource"], [], leakage.default_cutoff(2023))


class Modeling(unittest.TestCase):
    rows = [{"district": f"d{i % 6}", "unit": f"u{i}", "year": 2022 + (i // 6) % 3, "y": ("Safe", "Critical")[i % 2], "x": i} for i in range(36)]

    def test_metrics(self):
        yt = ["Safe", "Safe", "Critical", "Over-Exploited"]
        yp = ["Safe", "Critical", "Critical", "Safe"]
        m = metrics.summary(yt, yp)
        self.assertAlmostEqual(m["balanced_accuracy"], (0.5 + 1.0 + 0.0) / 3)
        self.assertEqual(m["critical_recall"], 1.0)
        self.assertEqual(m["over_exploited_recall"], 0.0)
        self.assertEqual(m["confusion_matrix"][0], [1, 0, 1, 0])
        self.assertEqual(m["classes_in_truth"], ["Safe", "Critical", "Over-Exploited"])

    def test_grouped_folds_do_not_split_groups(self):
        folds = splits.grouped_folds(self.rows, "district", 3)
        seen = {}
        for f, idx in enumerate(folds):
            for i in idx:
                self.assertEqual(seen.setdefault(self.rows[i]["district"], f), f)
        self.assertEqual(sum(len(f) for f in folds), len(self.rows))
        test = folds[0]
        train = [i for f in folds[1:] for i in f]
        self.assertEqual(splits.check_no_group_overlap(self.rows, train, test, "district"), [])

    def test_temporal_holdout_and_overlap_detected(self):
        tr, te = splits.temporal_holdout(self.rows, "year", 2024)
        self.assertTrue(all(self.rows[i]["year"] < 2024 for i in tr) and all(self.rows[i]["year"] >= 2024 for i in te))
        self.assertTrue(splits.check_no_group_overlap(self.rows, tr, te, "unit") == [])
        self.assertTrue(splits.check_no_group_overlap(self.rows, tr, te, "district"))   # same district in both: flagged

    def test_preprocess_fit_on_train_only(self):
        tr = [{"a": 1.0}, {"a": 3.0}, {"a": 5.0}]
        te = [{"a": 1000.0}, {"a": None}]
        p = preprocess.MedianStandardizer().fit(tr, ["a"])
        med = p.med["a"]
        p.transform(te)
        self.assertEqual(p.med["a"], med)
        self.assertEqual(p.transform(te)[1]["a__missing"], 1.0)

    def test_gates_unknown_blocks(self):
        g = gates.evaluate({"labels_validated": {"state": "PASS"}})
        self.assertFalse(g["training_may_start"])
        self.assertEqual(g["gates"]["gwl_semantics_verified"]["state"], "UNKNOWN")
        allp = gates.evaluate({k: {"state": "PASS"} for k in gates.GATES})
        self.assertTrue(allp["training_may_start"])
        self.assertEqual(gates.class_representation({"Safe": 100, "Critical": 5}, ("Safe", "Critical"))["state"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
