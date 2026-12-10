"""Test group A: API contract, response classification and record parsing."""
import json
import unittest
from decimal import Decimal

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import observations as ob


def body(obj) -> bytes:
    return json.dumps(obj).encode()


class ClassifyTests(unittest.TestCase):
    def test_valid_response(self):
        c = ac.classify(200, body({"statusCode": 200, "message": "Data fetched successfully",
                                   "data": [{"stationCode": "A", "dataTime": "2024-01-01T00:00:00", "dataValue": 1.5}]}))
        self.assertEqual((c.kind, len(c.records)), (ac.OK, 1))

    def test_documented_empty_envelope(self):
        c = ac.classify(200, body({"statusCode": 500, "message": "No data found for the given criteria.", "data": []}))
        self.assertEqual((c.kind, c.api_status_code), (ac.EMPTY, 500))

    def test_application_error_is_not_empty(self):
        c = ac.classify(200, body({"statusCode": 500, "message": 'An error occurred: For input string: "GGZ"', "data": None}))
        self.assertEqual(c.kind, ac.API_ERROR)

    def test_malformed_json(self):
        self.assertEqual(ac.classify(200, b'{"statusCode": 200, "data": [').kind, ac.SCHEMA_ERROR)
        self.assertEqual(ac.classify(200, b"<html>maintenance</html>").kind, ac.SCHEMA_ERROR)

    def test_unexpected_types(self):
        self.assertEqual(ac.classify(200, body([1, 2])).kind, ac.SCHEMA_ERROR)
        self.assertEqual(ac.classify(200, body({"statusCode": 200, "data": {"a": 1}})).kind, ac.SCHEMA_ERROR)
        self.assertEqual(ac.classify(200, body({"statusCode": 200, "data": [1, 2]})).kind, ac.SCHEMA_ERROR)
        self.assertEqual(ac.classify(200, body({"statusCode": 200, "data": None})).kind, ac.SCHEMA_ERROR)

    def test_http_200_alone_is_not_success(self):
        self.assertNotEqual(ac.classify(200, b"").kind, ac.OK)

    def test_http_statuses(self):
        self.assertEqual(ac.classify(400, b"bad").kind, ac.PERMANENT)
        self.assertEqual(ac.classify(404, b"nf").kind, ac.PERMANENT)
        self.assertEqual(ac.classify(401, b"").kind, ac.AUTH)
        self.assertEqual(ac.classify(403, b"").kind, ac.AUTH)
        for s in (408, 429, 500, 502, 503, 504):
            self.assertEqual(ac.classify(s, b"oops").kind, ac.TRANSIENT, s)
        self.assertEqual(ac.classify(500, b"Text '2024-01-01 00:00' could not be parsed").kind, ac.PERMANENT)
        self.assertEqual(ac.classify(None, None, "TIMEOUT: timed out").kind, ac.TRANSIENT)

    def test_extra_fields_tolerated_and_totals_read(self):
        """M2 correction (Codex defect 5). An unknown *envelope* field ("extra") used to be tolerated as
        OK; it now means the envelope changed, so the response goes to review (UNKNOWN). Integer
        pagination fields remain part of the envelope, and unknown fields inside records are kept."""
        c = ac.classify(200, body({"statusCode": 200, "message": "ok", "totalElements": 5, "extra": "x",
                                   "data": [{"stationCode": "A", "new_field": 1}]}))
        self.assertEqual(c.kind, ac.UNKNOWN)
        c = ac.classify(200, body({"statusCode": 200, "message": "ok", "totalElements": 5,
                                   "data": [{"stationCode": "A", "new_field": 1}]}))
        self.assertEqual(c.kind, ac.OK)
        self.assertEqual(c.records[0]["new_field"], 1)
        self.assertEqual(ac.total_metadata(c.body), {"totalElements": 5})
        self.assertEqual(ac.total_metadata({"statusCode": 200, "data": []}), {})

    def test_openapi_document_classification(self):
        self.assertEqual(ac.classify_openapi(200, body({"openapi": "3.0.1", "paths": {"/a": {}}})).kind, ac.OK)
        self.assertEqual(ac.classify_openapi(200, body({"statusCode": 200, "data": []})).kind, ac.SCHEMA_ERROR)
        self.assertEqual(ac.classify_openapi(503, b"busy").kind, ac.TRANSIENT)


class ParamTests(unittest.TestCase):
    def test_params(self):
        p = ac.data_params("Tamil Nadu", "COIMBATORE", "CGWB", "2024-01-01", "2024-01-31", 0, 1000)
        self.assertEqual(p["startdate"], "2024-01-01")
        self.assertEqual((p["page"], p["size"], p["download"]), ("0", "1000", "false"))

    def test_invalid_params(self):
        with self.assertRaises(ValueError):
            ac.data_params("TN", "X", "CGWB", "2024-01-01 00:00:00", "2024-01-31", 0, 10)
        with self.assertRaises(ValueError):
            ac.data_params("TN", "X", "CGWB", "2024-02-30", "2024-03-01", 0, 10)
        with self.assertRaises(ValueError):
            ac.data_params("TN", "X", "CGWB", "2024-02-01", "2024-01-01", 0, 10)
        with self.assertRaises(ValueError):
            ac.data_params("TN", "X", "CGWB", "2024-01-01", "2024-01-31", -1, 10)
        with self.assertRaises(ValueError):
            ac.data_params("TN", "X", "CGWB", "2024-01-01", "2024-01-31", 0, 1001)
        with self.assertRaises(ValueError):
            ac.data_params("TN", "Tarn Taran ", "CGWB", "2024-01-01", "2024-01-31", 0, 10)


class RecordParsingTests(unittest.TestCase):
    def test_exact_decimal_text_preserved(self):
        obj = ob.parse_body_exact(b'{"data":[{"dataValue": 9.10, "latitude": 11.0800}]}')
        r = obj["data"][0]
        self.assertEqual((str(r["dataValue"]), str(r["latitude"])), ("9.10", "11.0800"))
        n = ob.normalise({"stationCode": "S", "dataValue": r["dataValue"], "dataTime": "2024-01-01T00:00:00"},
                         window_id="w", page=0, attempt_uid="a", body_sha256="x", index=0)
        self.assertEqual((n["value_text"], n["value_numeric"]), ("9.10", "9.10"))

    def test_timestamp_parsing_and_timezone(self):
        self.assertEqual(ob.parse_time("2024-02-29T06:00:00"), ("2024-02-29T06:00:00", "IST_ASSUMED"))
        self.assertEqual(ob.parse_time("2024-02-29T06:00:00Z")[1], "SOURCE_OFFSET")
        self.assertEqual(ob.parse_time("2024-02-29T06:00:00+05:30")[1], "SOURCE_OFFSET")
        self.assertEqual(ob.parse_time("2023-02-29T06:00:00"), ("", "INVALID"))
        self.assertEqual(ob.parse_time(""), ("", "MISSING"))

    def test_missing_measurement_is_missing_not_zero(self):
        for v in (None, "", "-", "NA"):
            n = ob.normalise({"stationCode": "S", "dataValue": v, "dataTime": "2024-01-01T00:00:00"},
                             window_id="w", page=0, attempt_uid="a", body_sha256="x", index=0)
            self.assertEqual(n["value_numeric"], "")
            self.assertIn("VALUE_MISSING", n["qc_flags"])

    def test_missing_fields_and_station_id(self):
        n = ob.normalise({"dataTime": "2024-01-01T00:00:00", "dataValue": Decimal("1.0"), "stationName": "Well A",
                          "latitude": 11, "longitude": 77}, window_id="w", page=0, attempt_uid="a", body_sha256="x", index=0)
        # M2 correction (Codex defect 9): was PROVISIONAL_NO_STATION_CODE (name + coordinates identity)
        self.assertEqual(n["identity_status"], "UNRESOLVED_NO_STATION_CODE")
        self.assertIn("STATION_ID_MISSING", n["qc_flags"])
        self.assertIn("MODE_UNRECOGNISED", n["qc_flags"])
        self.assertIn("UNIT_MISSING", n["qc_flags"])
        self.assertEqual(n["source_station_code"], "")


if __name__ == "__main__":
    unittest.main()
