"""O. Observation identity, geographic alias safety and redirect safety (M2 correction, Codex defects 9-11).

Defect 9: identities without a station code were built from name + coordinates (two wells of the
same name with missing coordinates collapsed), null and "" fingerprinted alike, and an
observation key could be counted as a station.
Defect 10: case variants were merged on a name match everywhere, although the M2 sample proved
equivalence for one district only.
Defect 11: urllib followed redirects on its own, before host checks and without a budget charge.

No network: redirects are served by an in-process HTTPS handler stub.
"""
from __future__ import annotations

import copy
import csv
import http.client
import io
import unittest
import urllib.request
import urllib.response
from collections import deque
from datetime import date

from level1_groundwater.src import collector as col
from level1_groundwater.src import geography as geo
from level1_groundwater.src import observations as ob
from level1_groundwater.src.config import ConfigError, validate_aliases
from level1_groundwater.src.request_planner import AliasMap, Pair, apply_verified_aliases
from level1_groundwater.src.transport import HostNotAllowed, Request, check_destination, urllib_transport

from .fakes import data_calls, rec, series
from .helpers import KEY, TODAY, CollectorMixin
from .test_g_workspace import masters

VERIFIED = {"state": "Tamil Nadu", "agency": "CGWB", "district_variants": ["COIMBATORE", "Coimbatore"],
            "canonical": "Coimbatore", "status": "VERIFIED", "evidence_attempt_uids": ["a19", "a20"],
            "scope": "Tamil Nadu / CGWB / Coimbatore only"}


def norm(r):
    return ob.normalise(r, window_id="w", page=0, attempt_uid="a", body_sha256="x", index=0)


class ObservationIdentityTests(unittest.TestCase):
    def test_same_name_different_coordinates_without_code(self):
        a, b = norm(rec("", "2024-01-01T00:00:00", 1, name="Well A", lat=11.0)), \
            norm(rec("", "2024-01-01T00:00:00", 1, name="Well A", lat=11.5))
        self.assertEqual({a["identity_status"], b["identity_status"]}, {ob.IDENTITY_UNRESOLVED})
        self.assertNotEqual(a["obs_key"], b["obs_key"])
        out, st = ob.dedupe([a, b])
        self.assertEqual((len(out), st.conflicting_keys), (2, 0))

    def test_same_name_missing_coordinates_is_not_collapsed(self):
        a = norm(rec("", "2024-01-01T00:00:00", 1.0, name="Well A", lat=None, lon=None))
        b = norm(rec("", "2024-01-01T00:00:00", 2.0, name="Well A", lat=None, lon=None))
        self.assertNotEqual(a["obs_key"], b["obs_key"])          # name alone never makes two wells one
        out, st = ob.dedupe([a, b])
        self.assertEqual((len(out), st.exact_duplicates_dropped, st.conflicting_keys), (2, 0, 0))
        self.assertEqual(sum(st.unresolved_station_descriptors.values()), 2)
        self.assertEqual(st.identity_status[ob.IDENTITY_UNRESOLVED], 2)

    def test_missing_code_variants_are_unresolved(self):
        for code in ("", None, "-", "  "):
            with self.subTest(code=code):
                r = rec("X", "2024-01-01T00:00:00", 1)
                r["stationCode"] = code
                n = norm(r)
                self.assertEqual((n["identity_status"], n["source_station_code"]), (ob.IDENTITY_UNRESOLVED, ""))

    def test_null_and_empty_string_differ(self):
        a, b = rec("S1", "2024-01-01T00:00:00", 1), rec("S1", "2024-01-01T00:00:00", 1)
        a["tehsil"], b["tehsil"] = None, ""
        self.assertNotEqual(ob.fingerprint(a), ob.fingerprint(b))
        a["stationCode"], b["stationCode"] = None, ""
        self.assertNotEqual(ob.identity(a)[0], ob.identity(b)[0])      # unresolved: whole-record identity
        self.assertNotEqual(ob.fingerprint({"v": 5}), ob.fingerprint({"v": "5"}))

    def test_identical_records_are_one_observation(self):
        a = norm(rec("S1", "2024-01-01T00:00:00", 1))
        out, st = ob.dedupe([a, copy.deepcopy(a)])
        self.assertEqual((len(out), st.exact_duplicates_dropped), (1, 1))
        u = norm(rec("", "2024-01-01T00:00:00", 1, name="Well A"))
        out, st = ob.dedupe([u, copy.deepcopy(u)])
        self.assertEqual((len(out), st.exact_duplicates_dropped), (1, 1))

    def test_modes_timestamps_and_agencies_are_separate_identities(self):
        base = rec("S1", "2024-01-01T00:00:00", 1)
        variants = [rec("S1", "2024-01-01T00:00:00", 1, mode="Manual", dtype="HGZ"),
                    rec("S1", "2024-01-01T06:00:00", 1),
                    rec("S1", "2024-01-01T00:00:00", 1, agency="Tamil Nadu GW")]
        for v in variants:
            self.assertNotEqual(norm(base)["obs_key"], norm(v)["obs_key"])

    def test_conflicting_measurements_are_kept_and_flagged(self):
        a, b = norm(rec("S1", "2024-01-01T00:00:00", 1.0)), norm(rec("S1", "2024-01-01T00:00:00", 2.0))
        self.assertEqual(a["obs_key"], b["obs_key"])
        out, st = ob.dedupe([a, b])
        self.assertEqual((len(out), st.conflicting_keys, st.conflicting_rows), (2, 1, 2))
        self.assertTrue(all("DUPLICATE_KEY_CONFLICT" in r["qc_flags"] for r in out))


class CoverageIdentityTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def test_observation_keys_are_never_counted_as_stations(self):
        rows = series(6, date(2024, 1, 3))
        for r in rows[:3]:
            r["stationCode"] = ""                     # three readings without an official code
        self.make({KEY: rows})
        self.plan()
        self.collect()
        res = col.cmd_audit(self.ctx)
        self.assertEqual(res["status"], "PASS")
        cov = res["normalisation"]["unresolved_station_identities"]
        self.assertEqual(cov["observations"], 3)
        with open(self.ctx.profile.audit_dir / "year_wise_coverage.csv", newline="", encoding="utf-8") as f:
            (row,) = list(csv.DictReader(f))
        self.assertEqual((row["observations"], row["stations"], row["unresolved_identity_observations"]),
                         ("6", "3", "3"))                       # stations from official codes only


class AliasTests(unittest.TestCase):
    P = Pair

    def test_verified_alias_drops_only_its_own_variant(self):
        pairs = [Pair("Tamil Nadu", "COIMBATORE", "CGWB"), Pair("Tamil Nadu", "Coimbatore", "CGWB")]
        kept, dropped, unverified = apply_verified_aliases(pairs, AliasMap([VERIFIED]))
        self.assertEqual(kept, [Pair("Tamil Nadu", "Coimbatore", "CGWB")])
        self.assertEqual(dropped, [(Pair("Tamil Nadu", "COIMBATORE", "CGWB"), Pair("Tamil Nadu", "Coimbatore", "CGWB"))])
        self.assertEqual(unverified, [])

    def test_unverified_or_rejected_aliases_suppress_nothing(self):
        pairs = [Pair("Tamil Nadu", "COIMBATORE", "CGWB"), Pair("Tamil Nadu", "Coimbatore", "CGWB")]
        for status in ("UNVERIFIED", "REJECTED"):
            with self.subTest(status=status):
                kept, dropped, unverified = apply_verified_aliases(pairs, AliasMap([{**VERIFIED, "status": status}]))
                self.assertEqual((len(kept), dropped, len(unverified)), (2, [], 1))

    def test_case_and_whitespace_variants_without_evidence_are_both_requested(self):
        pairs = [Pair("Rajasthan", "JAIPUR", "CGWB"), Pair("Rajasthan", "Jaipur", "CGWB"),
                 Pair("Rajasthan", "Jaipur ", "CGWB")]
        kept, dropped, unverified = apply_verified_aliases(pairs, AliasMap([VERIFIED]))
        self.assertEqual((len(kept), dropped), (3, []))
        self.assertEqual(len(unverified), 1)
        self.assertEqual(len(unverified[0]), 3)

    def test_alias_scope_is_state_and_agency_exact(self):
        amap = AliasMap([VERIFIED])
        for state, agency in (("Kerala", "CGWB"), ("Tamil Nadu", "Tamil Nadu GW"), ("TAMIL NADU", "CGWB"),
                              ("Tamil Nadu", "cgwb")):
            with self.subTest(state=state, agency=agency):
                pairs = [Pair(state, "COIMBATORE", agency), Pair(state, "Coimbatore", agency)]
                kept, dropped, _ = apply_verified_aliases(pairs, amap)
                self.assertEqual((len(kept), dropped), (2, []))      # never merged across agencies or states

    def test_duplicate_source_identities_are_one_request_not_an_alias(self):
        p = Pair("Tamil Nadu", "SALEM", "CGWB")
        kept, dropped, unverified = apply_verified_aliases([p, p], AliasMap([]))
        self.assertEqual((kept, dropped, unverified), ([p], [], []))

    def test_alias_records_need_evidence_status_and_scope(self):
        validate_aliases([VERIFIED])
        bad = [{**VERIFIED, "evidence_attempt_uids": ["only-one"]}, {**VERIFIED, "status": "PROBABLY"},
               {k: v for k, v in VERIFIED.items() if k != "scope"},
               {**VERIFIED, "canonical": "Coimbatore North"}, {**VERIFIED, "district_variants": ["Coimbatore"]}]
        for entry in bad:
            with self.subTest(entry=entry):
                with self.assertRaises(ConfigError):
                    validate_aliases([entry])
        validate_aliases([{**VERIFIED, "status": "UNVERIFIED", "evidence_attempt_uids": []}])

    def test_shipped_alias_file_holds_exactly_the_sample_evidence(self):
        from level1_groundwater.src.config import load_config
        cfg = load_config()
        (entry,) = cfg.request_aliases
        self.assertEqual((entry["state"], entry["agency"], entry["status"]), ("Tamil Nadu", "CGWB", "VERIFIED"))
        self.assertEqual(entry["evidence_attempt_uids"],
                         ["20261202T095522_f618df4dd650", "20261202T095524_950b0d5df8af"])


class RegistryVariantTests(CollectorMixin, unittest.TestCase):
    def test_different_district_ids_are_kept_and_reported(self):
        m = masters()
        m["/masterAgency/AgencyListInAnyCase"] = lambda req: {"statusCode": 200, "message": "ok",
                                                             "data": [{"agencyid": "1", "agencyname": "CGWB"}]}
        self.make(masters=m)
        col.cmd_discover(self.ctx, ["Tamil Nadu"], ["SALEM"], None)
        with self.cp() as cp:
            ids = sorted(r[0] for r in cp.con.execute(
                "SELECT district_id FROM geo_agencies WHERE district_name_source='SALEM'"))
            notes = geo.variant_notes(cp)
        self.assertEqual(ids, ["604", "700"])                             # two source IDs, two registry rows
        shared = [n for n in notes if n["kind"] == "SHARED_NAME_MULTIPLE_DISTRICT_IDS"]
        self.assertEqual(len(shared), 1)
        self.assertEqual(shared[0]["district_ids"], ["604", "700"])
        self.assertTrue(shared[0]["status"].startswith("UNVERIFIED"))

    def test_late_arrival_windows_are_reported_as_provisional(self):
        self.make({KEY: series(5, date(2026, 11, 3))})
        col.cmd_plan(self.ctx, [], [], [], ["Tamil Nadu|COIMBATORE|CGWB"], "2026-11-01", "2026-11-30", True, False)
        col.cmd_collect(self.ctx, "sample", None, {}, None, False)
        with self.cp() as cp:
            prov = col.provisional_windows(self.ctx, cp)
        self.assertEqual(prov["count"], 1)                                # completed < 90 days after its last day
        self.assertEqual(col.cmd_status(self.ctx)["provisional_windows_to_revisit"]["count"], 1)


# ----------------------------------------------------------------------------- redirects
class StubHTTPS(urllib.request.HTTPSHandler):
    """Answers every HTTPS request in-process; records each request that reached it."""

    def __init__(self, *responses):
        super().__init__()
        self.responses = deque(responses)
        self.calls: list[str] = []

    def https_open(self, req):
        self.calls.append(req.full_url)
        status, headers, body = self.responses.popleft() if self.responses else (200, {}, b"{}")
        raw = "".join(f"{k}: {v}\r\n" for k, v in headers.items()).encode() + b"\r\n"
        resp = urllib.response.addinfourl(io.BytesIO(body), http.client.parse_headers(io.BytesIO(raw)), req.full_url,
                                          status)
        resp.msg = "stub"
        return resp


URL = "https://indiawris.gov.in/Dataset/Ground%20Water%20Level?page=0"


def req(url=URL):
    return Request(method="GET", url=url, timeout=5)


class RedirectTests(unittest.TestCase):
    def test_redirects_are_returned_never_followed(self):
        targets = {"same_host": "https://indiawris.gov.in/elsewhere", "other_host": "https://evil.example/x",
                   "https_to_http": "http://indiawris.gov.in/x", "loop": URL}
        for name, location in targets.items():
            for code in (301, 302, 303, 307, 308):
                with self.subTest(target=name, code=code):
                    stub = StubHTTPS((code, {"Location": location}, b""), (200, {}, b"{}"))
                    resp = urllib_transport(["indiawris.gov.in"], https_handler=stub)(req())
                    self.assertEqual(resp.http_status, code)
                    self.assertEqual(stub.calls, [URL])                     # one transmission, the original URL only

    def test_multiple_redirects_still_one_transmission(self):
        stub = StubHTTPS(*[(302, {"Location": f"https://indiawris.gov.in/{i}"}, b"") for i in range(5)])
        send = urllib_transport(["indiawris.gov.in"], https_handler=stub)
        self.assertEqual(send(req()).http_status, 302)
        self.assertEqual(len(stub.calls), 1)

    def test_unauthorised_destinations_are_never_transmitted(self):
        stub = StubHTTPS()
        send = urllib_transport(["indiawris.gov.in"], https_handler=stub)
        for url in ("http://indiawris.gov.in/x", "https://evil.example/x", "https://indiawris.gov.in:8443/x",
                    "https://user:pw@indiawris.gov.in/x", "ftp://indiawris.gov.in/x"):
            with self.subTest(url=url):
                with self.assertRaises(HostNotAllowed):
                    send(req(url))
                with self.assertRaises(HostNotAllowed):
                    check_destination(url, {"indiawris.gov.in"})
        self.assertEqual(stub.calls, [])


class RedirectInCollectionTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def test_redirect_after_a_failed_attempt_stops_the_run_and_is_counted(self):
        from level1_groundwater.src.transport import RawResponse
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.fake.push(RawResponse(503, [], b"busy", 3), RawResponse(302, [("Location", "https://evil.example/")], b"", 3))
        out = self.collect()
        self.assertEqual(out["run_status"], "STOPPED_BLOCKED")
        self.assertEqual(len(data_calls(self.fake)), 2)
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 2)
            cls = [r[0] for r in cp.con.execute("SELECT classification FROM attempts ORDER BY attempt_id")]
        self.assertEqual(cls, ["TRANSIENT", "REDIRECT"])
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "HTTP_REDIRECT"))
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")       # evidence is consistent; window needs review
        self.assertEqual(col.cmd_status(self.ctx)["window_status"].get("REVIEW_REQUIRED"), 1)


if __name__ == "__main__":
    unittest.main()
