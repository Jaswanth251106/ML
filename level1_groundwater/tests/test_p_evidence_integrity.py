"""P. Final evidence-integrity corrections (M2 Codex re-verification, Revision 4).

Codex's independent fault injections against Revision 3 found four remaining defects. Each test
class below first reproduces the exact Codex case, then checks the safe result:

1. FALSE VERIFIED_EMPTY: a page-0 no-data envelope that also advertised ``totalPages=2`` and
   ``totalRecords=20`` was confirmed twice and became VERIFIED_EMPTY; verify and audit passed.
2. DAMAGED PAGINATION RECEIPT: with the stored pagination metadata removed from a receipt whose
   archived response advertised ``totalPages=2``, resume marked the window VERIFIED_COMPLETE
   without the second page, and deep verification passed.
3. EMPTY-CONFIRMATION CHECKSUM: replacing the second confirmation's recorded checksum with 64
   zeros still verified PASS.
4. GEOGRAPHIC WHITESPACE: registry spellings with surrounding whitespace were stripped and
   de-duplicated before the verified-alias rules ran, silently collapsing unverified variants.

All tests are offline: temporary checkpoints and archives under ``logs/`` and a fake transport.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import unittest
from datetime import date

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import collector as col
from level1_groundwater.src import geography as geo
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.evidence import empty_confirmations

from .fakes import NO_DATA, data_calls, series
from .helpers import KEY, LEGACY_CODE_VERSION, CollectorMixin, make_legacy


def ok_body(records, **meta) -> dict:
    return {"statusCode": 200, "message": "Data fetched successfully", "data": records, **meta}


def forge_body(ctx, uid: str, body: bytes) -> None:
    """Replace one archived response consistently (body, sidecar, ledger row, receipt checksums).

    The result is exactly the evidence an earlier collector would have left had the source sent
    ``body``: every checksum agrees, so only a semantic check of the response can find a problem.
    """
    arch = ctx.archive()
    with Checkpoint(ctx.profile.checkpoint_path) as cp, cp.tx() as c:
        a = c.execute("SELECT * FROM attempts WHERE attempt_uid=?", (uid,)).fetchone()
        arch.resolve(a["body_rel"]).write_bytes(body)
        sha = hashlib.sha256(body).hexdigest()
        side = json.loads(arch.resolve(a["meta_rel"]).read_bytes().decode("utf-8"))
        old_sha = side.get("body_sha256")
        for k, v in list(side.items()):
            if v == old_sha:
                side[k] = sha
            elif k in ("body_bytes", "body_len", "bytes") and isinstance(v, int):
                side[k] = len(body)
        mb = (json.dumps(side, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
        arch.resolve(a["meta_rel"]).write_bytes(mb)
        msha = hashlib.sha256(mb).hexdigest()
        c.execute("UPDATE attempts SET body_sha256=?, body_bytes=?, meta_sha256=? WHERE attempt_uid=?",
                  (sha, len(body), msha, uid))
        c.execute("UPDATE pages SET body_sha256=?, meta_sha256=? WHERE attempt_uid=?", (sha, msha, uid))
        for wid, page, pm in c.execute("SELECT window_id, page, pagination_meta_json FROM pages").fetchall():
            m = json.loads(pm or "{}")
            changed = False
            for conf in m.get("empty_confirmations") or []:
                if conf.get("attempt_uid") == uid:
                    conf["body_sha256"], changed = sha, True
            if changed:
                c.execute("UPDATE pages SET pagination_meta_json=? WHERE window_id=? AND page=?",
                          (json.dumps(m, sort_keys=True), wid, page))


# ============================================================================ finding 1
class FalseEmptyTests(CollectorMixin, unittest.TestCase):
    """A no-data envelope whose metadata advertises records or pages is never VERIFIED_EMPTY."""

    page_size = 10
    CODEX = {"totalPages": 2, "totalRecords": 20}

    def setUp(self):
        self.make({})                         # the fake holds no data: page 0 is the no-data envelope
        self.plan()
        self.wid = self.windows()[0]["window_id"]

    def receipts(self):
        with self.cp() as cp:
            return [dict(r) for r in cp.pages_of(self.wid)]

    def test_codex_case_advertised_pages_and_records_on_page0_no_data(self):
        self.fake.push({**NO_DATA, **self.CODEX}, {**NO_DATA, **self.CODEX})
        out = self.collect()
        w = self.windows()[0]
        self.assertNotEqual(w["status"], "VERIFIED_EMPTY")
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "EMPTY_METADATA_CONFLICT"))
        self.assertIn("totalPages=2", w["status_reason"])
        self.assertEqual(self.receipts(), [])                         # no empty receipt was written
        self.assertEqual(len(data_calls(self.fake)), 1)               # no confirmation spent on a contradiction
        self.assertEqual(out["run_status"], "FAILED_WORK_REMAINS")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")  # evidence is consistent with REVIEW_REQUIRED

    def test_every_contradicting_field_is_refused(self):
        for name, meta in (("totalPages only", {"totalPages": 1}),
                           ("totalRecords only", {"totalRecords": 5}),
                           ("totalElements with zero pages", {"totalElements": 1, "totalPages": 0}),
                           ("numberOfElements", {"numberOfElements": 3}),
                           ("page identity", {"page": 1}),
                           ("size", {"size": 999})):
            with self.subTest(meta=name):
                self.setUp()
                self.fake.push({**NO_DATA, **meta}, {**NO_DATA, **meta})
                self.collect()
                w = self.windows()[0]
                self.assertEqual(w["status"], "REVIEW_REQUIRED", name)
                self.assertEqual(self.receipts(), [])

    def test_consistent_zero_metadata_is_still_accepted(self):
        zero = {**NO_DATA, "totalPages": 0, "totalRecords": 0, "page": 0, "size": 10, "numberOfElements": 0}
        self.fake.push(zero, zero)
        self.collect()
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_contradiction_on_the_second_confirmation(self):
        self.fake.push(None, {**NO_DATA, **self.CODEX})
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "EMPTY_METADATA_CONFLICT"))
        self.assertEqual(len(data_calls(self.fake)), 2)
        self.assertEqual(self.receipts(), [])

    def test_verify_and_audit_check_archived_confirmations_independently(self):
        """Evidence a pre-correction collector would have written for the Codex case must fail verify/audit."""
        self.collect()                                                   # VERIFIED_EMPTY from plain envelopes
        (r,) = self.receipts()
        for c in empty_confirmations(r):
            forge_body(self.ctx, c["attempt_uid"], json.dumps({**NO_DATA, **self.CODEX}).encode())
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any("EMPTY_METADATA_CONFLICT" in i or "totalPages=2" in i for i in v["issues"]), v["issues"])
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertTrue(str(a["export"]).startswith("REFUSED"))
        out = col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")

    def test_legacy_form_confirmations_get_the_same_metadata_check(self):
        self.collect()
        (r,) = self.receipts()
        uids = [c["attempt_uid"] for c in empty_confirmations(r)]
        # Revision 5 (Codex finding on Revision 4): relabelling only the run as 0.1.0 is a downgrade, not history
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE pages SET pagination_meta_json='{}' WHERE window_id=?", (self.wid,))
            c.execute("UPDATE runs SET code_version=?", (LEGACY_CODE_VERSION,))
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")
        make_legacy(self.ctx, self.wid)                                  # every 0.1.0 provenance marker
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")    # the genuine pre-correction form
        forge_body(self.ctx, uids[1], json.dumps({**NO_DATA, **self.CODEX}).encode())
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any("totalPages=2" in i for i in v["issues"]), v["issues"])


# ============================================================================ finding 2
class DamagedPaginationReceiptTests(CollectorMixin, unittest.TestCase):
    """Pagination requirements come from the archived source response, never only from the receipt."""

    page_size = 10

    def setUp(self):
        self.recs = series(5, date(2024, 1, 3))
        self.make({KEY: self.recs})
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        # page 0: a short page, but the source advertises a second page
        self.fake.push(ok_body(self.recs, totalPages=2, totalRecords=15))
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "PAGINATION_PAGES_MISSING"))
        self.calls_after_setup = len(data_calls(self.fake))

    def set_receipt_meta(self, value: str) -> None:
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE pages SET pagination_meta_json=? WHERE window_id=? AND page=0", (value, self.wid))

    def receipt_meta(self) -> dict:
        with self.cp() as cp:
            return json.loads(cp.pages_of(self.wid)[0]["pagination_meta_json"])

    def test_codex_case_removed_metadata_then_requeue_resume(self):
        self.set_receipt_meta("{}")
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")                          # the receipt no longer matches its source
        self.assertTrue(any("PAGINATION_META_MISMATCH" in i for i in v["issues"]), v["issues"])
        self.collect(command="resume", requeue=True)
        w = self.windows()[0]
        self.assertNotEqual(w["status"], "VERIFIED_COMPLETE")
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "PAGINATION_PAGES_MISSING"))
        self.assertEqual(len(data_calls(self.fake)), self.calls_after_setup)   # rebuilt from the archive, no request
        self.assertEqual(self.receipt_meta(), {"totalPages": 2, "totalRecords": 15})
        with self.cp() as cp:
            cats = [r[0] for r in cp.con.execute("SELECT category FROM errors")]
        self.assertIn("RECEIPT_META_REPAIRED", cats)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_manipulated_and_inconsistent_receipt_metadata(self):
        for name, value in (("claims one page", json.dumps({"totalPages": 1, "totalRecords": 5})),
                            ("extra advertised field", json.dumps({"totalPages": 2, "totalRecords": 15, "size": 10})),
                            ("wrong type", json.dumps({"totalPages": "2", "totalRecords": 15})),
                            ("not JSON", "{broken"),
                            ("not an object", "[]")):
            with self.subTest(receipt=name):
                self.setUp()
                self.set_receipt_meta(value)
                v = col.cmd_verify(self.ctx)
                self.assertEqual(v["status"], "FAIL", name)
                self.assertTrue(any("PAGINATION_META_MISMATCH" in i for i in v["issues"]), v["issues"])
                self.collect(command="resume", requeue=True)
                self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")
                self.assertEqual(len(data_calls(self.fake)), self.calls_after_setup)

    def test_window_forged_to_complete_fails_verify_audit_and_revalidation(self):
        """The state the pre-correction resume produced: metadata stripped, window VERIFIED_COMPLETE."""
        self.set_receipt_meta("{}")
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE windows SET status='VERIFIED_COMPLETE', page_count=1, record_count=5 WHERE window_id=?",
                      (self.wid,))
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any("PAGINATION_PAGES_MISSING" in i for i in v["issues"]), v["issues"])
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertTrue(str(a["export"]).startswith("REFUSED"))
        out = col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_previously_advertised_pages_survive_a_refetch_without_metadata(self):
        """Requeue re-fetches page 0; the new response omits metadata. The archived advertisement stands."""
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE pages SET validation_status='INVALID:OPERATOR' WHERE window_id=?", (self.wid,))
        self.collect(command="resume", requeue=True)                    # the fake now answers without metadata
        w = self.windows()[0]
        self.assertEqual(len(data_calls(self.fake)), self.calls_after_setup + 1)
        self.assertNotEqual(w["status"], "VERIFIED_COMPLETE")
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "PAGINATION_PREVIOUSLY_ADVERTISED"))
        # verify applies the same rule to a window forged to complete
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE windows SET status='VERIFIED_COMPLETE', page_count=1, record_count=5 WHERE window_id=?",
                      (self.wid,))
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any("PAGINATION_PREVIOUSLY_ADVERTISED" in i for i in v["issues"]), v["issues"])

    def test_complete_window_with_correct_metadata_still_passes(self):
        """Control: when the source delivers the advertised page, nothing is flagged."""
        self.make({KEY: series(15, date(2024, 1, 3))})
        self.plan()
        recs = series(15, date(2024, 1, 3))
        self.fake.push(ok_body(recs[:10], totalPages=2, totalRecords=15), ok_body(recs[10:], totalPages=2, totalRecords=15))
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["page_count"], w["record_count"]), ("VERIFIED_COMPLETE", 2, 15))
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        out = col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)
        self.assertEqual(out["revalidated"]["broken"], 0)


# ============================================================================ finding 3
class EmptyConfirmationEvidenceTests(CollectorMixin, unittest.TestCase):
    """Every listed confirmation is checked against its attempt and its archived bytes."""

    page_size = 10

    def setUp(self):
        self.make({})
        self.plan()
        self.wid = self.windows()[0]["window_id"]
        self.collect()
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        with self.cp() as cp:
            self.r = dict(cp.pages_of(self.wid)[0])
        self.conf = empty_confirmations(self.r)
        self.meta = json.loads(self.r["pagination_meta_json"])

    def set_conf(self, conf) -> None:
        m = dict(self.meta)
        m["empty_confirmations"] = conf
        self.set_meta(json.dumps(m, sort_keys=True))

    def set_meta(self, value: str) -> None:
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE pages SET pagination_meta_json=? WHERE window_id=? AND page=0", (value, self.wid))

    def assert_fails(self, needle="confirmation"):
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any(needle in i for i in v["issues"]), v["issues"])
        a = col.cmd_audit(self.ctx)
        self.assertEqual(a["status"], "FAIL")
        self.assertTrue(str(a["export"]).startswith("REFUSED"))
        return v

    def test_codex_case_second_checksum_replaced_with_zeros(self):
        bad = [dict(c) for c in self.conf]
        bad[1]["body_sha256"] = "0" * 64
        self.set_conf(bad)
        self.assert_fails("CHECKSUM")
        out = col.cmd_collect(self.ctx, "resume", None, {}, None, False, revalidate=True)
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")

    def test_structural_resume_check_also_catches_the_altered_checksum(self):
        bad = [dict(c) for c in self.conf]
        bad[1]["body_sha256"] = "0" * 64
        self.set_conf(bad)
        out = self.collect(command="resume")
        self.assertEqual(out["revalidated"]["broken"], 1)
        self.assertEqual(self.windows()[0]["status"], "REVIEW_REQUIRED")

    def test_altered_checksum_of_the_receipts_own_confirmation(self):
        bad = [dict(c) for c in self.conf]
        own = next(i for i, c in enumerate(bad) if c["attempt_uid"] == self.r["attempt_uid"])
        bad[own]["body_sha256"] = "f" * 64
        self.set_conf(bad)
        self.assert_fails("CHECKSUM")

    def test_missing_and_foreign_attempts(self):
        with self.cp() as cp:
            foreign = cp.con.execute("SELECT attempt_uid, body_sha256 FROM attempts WHERE window_id IS NULL "
                                     "OR window_id<>? LIMIT 1", (self.wid,)).fetchone()
        cases = [("missing attempt", [self.conf[0], {"attempt_uid": "20261202T000000_000000000000",
                                                     "body_sha256": self.conf[1]["body_sha256"]}])]
        if foreign is not None:
            cases.append(("other window", [self.conf[0], {"attempt_uid": foreign[0], "body_sha256": foreign[1]}]))
        for name, conf in cases:
            with self.subTest(case=name):
                self.set_conf(conf)
                self.assert_fails()

    def test_mismatched_archived_body(self):
        with self.cp() as cp:
            rel = cp.con.execute("SELECT body_rel FROM attempts WHERE attempt_uid=?",
                                 (self.conf[1]["attempt_uid"],)).fetchone()[0]
        self.ctx.archive().resolve(rel).write_bytes(json.dumps(NO_DATA).encode() + b" ")
        self.assert_fails("CHECKSUM_MISMATCH")

    def test_tampered_confirmation_sidecar(self):
        with self.cp() as cp:
            rel = cp.con.execute("SELECT meta_rel FROM attempts WHERE attempt_uid=?",
                                 (self.conf[1]["attempt_uid"],)).fetchone()[0]
        p = self.ctx.archive().resolve(rel)
        forged = p.read_bytes().replace(b'"page": 0', b'"page": 1')
        p.write_bytes(forged)
        msha = hashlib.sha256(forged).hexdigest()       # checksums made consistent: only the content is wrong
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE attempts SET meta_sha256=? WHERE meta_rel=?", (msha, rel))
            c.execute("UPDATE pages SET meta_sha256=? WHERE meta_rel=?", (msha, rel))
        self.assert_fails("sidecar")

    def test_confirmations_must_be_independent_attempts(self):
        """Two ledger rows pointing at the same archived file are not two observations."""
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            a0 = c.execute("SELECT body_rel, meta_rel, meta_sha256 FROM attempts WHERE attempt_uid=?",
                           (self.conf[0]["attempt_uid"],)).fetchone()
            c.execute("UPDATE attempts SET body_rel=? WHERE attempt_uid=?", (a0[0], self.conf[1]["attempt_uid"]))
        self.assert_fails("independent")

    def test_malformed_confirmation_lists(self):
        c0, c1 = self.conf
        for name, conf in (("not a list", "x"),
                           ("list of strings", [c0["attempt_uid"], c1["attempt_uid"]]),
                           ("empty list", []),
                           ("missing checksum", [c0, {"attempt_uid": c1["attempt_uid"]}]),
                           ("extra key", [c0, {**c1, "note": "ok"}]),
                           ("uppercase checksum", [c0, {**c1, "body_sha256": c1["body_sha256"].upper()}]),
                           ("short checksum", [c0, {**c1, "body_sha256": c1["body_sha256"][:63]}]),
                           ("non-string uid", [c0, {**c1, "attempt_uid": 7}]),
                           ("null", None)):
            with self.subTest(conf=name):
                self.set_conf(conf)
                self.assert_fails()

    def test_unparseable_receipt_metadata_is_not_read_as_the_legacy_form(self):
        self.set_meta("{broken")
        self.assert_fails()

    def test_removing_the_list_from_a_new_receipt_does_not_fall_back_to_the_legacy_form(self):
        self.set_meta("{}")
        self.assert_fails("confirmation list")

    def test_genuine_legacy_receipt_still_verifies_and_is_still_checked(self):
        """Backward compatibility for the M2 sample: receipts written by 0.1.0 have no confirmation list."""
        self.set_meta("{}")
        # Revision 5 (Codex finding on Revision 4): the run version alone never selects the legacy rules
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE runs SET code_version=?", (LEGACY_CODE_VERSION,))
        self.assert_fails("PROVENANCE")
        make_legacy(self.ctx, self.wid)                                  # every 0.1.0 provenance marker
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        with self.cp() as cp:
            rel = cp.con.execute("SELECT body_rel FROM attempts WHERE attempt_uid=?",
                                 (self.conf[1]["attempt_uid"],)).fetchone()[0]
        self.ctx.archive().resolve(rel).write_bytes(b'{"statusCode":200,"message":"ok","data":[]}')
        self.assert_fails("CHECKSUM_MISMATCH")


# ============================================================================ finding 4
def whitespace_masters():
    states = {"statusCode": 200, "message": "ok", "data": [{"statecode": "33", "state": "Tamil Nadu"}]}
    districts = [{"district_id": "603", "districtname": "Tiruppur"},
                 {"district_id": "604", "districtname": "Tiruppur "},        # trailing space, another source ID
                 {"district_id": "605", "districtname": " Erode"},            # only a padded spelling exists
                 {"district_id": "606", "districtname": "Kanchi  puram"}]     # internal double space
    agencies = {"603": [{"agencyid": "1", "agencyname": "CGWB"}, {"agencyid": "1", "agencyname": "CGWB "}],
                "604": [{"agencyid": "1", "agencyname": "CGWB"}],
                "605": [{"agencyid": "1", "agencyname": "CGWB"}],
                "606": [{"agencyid": "1", "agencyname": "CGWB"}]}
    return {"/masterState/StateList": states,
            "/masterDistrict/getDistrictbyState": lambda req: {"statusCode": 200, "message": "ok", "data": districts},
            "/masterAgency/AgencyListInAnyCase": lambda req: {"statusCode": 200, "message": "ok",
                                                             "data": agencies[req.json_body["district_id"]]}}


class GeographicWhitespaceTests(CollectorMixin, unittest.TestCase):
    """Registry -> planner workflow: exact source spellings, verified equivalence only, nothing dropped silently."""

    def discover(self, alias_entries=None):
        self.make(masters=whitespace_masters())
        if alias_entries is not None:
            self.ws.cfg = dataclasses.replace(self.ws.cfg, alias_entries=alias_entries)
            self.ctx = self.context("sample")
        out = col.cmd_discover(self.ctx, ["Tamil Nadu"], ["Tiruppur", "Erode", "Kanchi  puram"], None)
        self.assertEqual(out["run_status"], "COMPLETED")
        return out

    def plan_state(self):
        return col.cmd_plan(self.ctx, ["Tamil Nadu"], [], [], [], "2024-01-01", "2024-01-31", False, False)

    def test_registry_keeps_exact_source_spellings(self):
        self.discover()
        with self.cp() as cp:
            names = sorted(r[0] for r in cp.con.execute("SELECT district_name_source FROM geo_districts"))
            agencies = sorted(r[0] for r in cp.con.execute(
                "SELECT agency_name_source FROM geo_agencies WHERE district_id='603'"))
        self.assertEqual(names, [" Erode", "Kanchi  puram", "Tiruppur", "Tiruppur "])
        self.assertEqual(agencies, ["CGWB", "CGWB "])

    def test_codex_case_padded_variants_are_not_collapsed(self):
        self.discover()
        res = self.plan_state()
        planned = {(w["district_name"], w["agency_name"]) for w in self.windows()}
        # only spellings that can be sent exactly as the source wrote them are requested
        self.assertEqual(planned, {("Tiruppur", "CGWB"), ("Kanchi  puram", "CGWB")})
        self.assertEqual((res["pairs"], res["windows_new"]), (2, 2))
        self.assertEqual(res["verified_alias_pairs_dropped"], [])
        un = res["unresolved_geographic_variants"]
        got = sorted((u["district_name_source"], u["agency_name_source"], u["district_id"]) for u in un)
        self.assertEqual(got, [(" Erode", "CGWB", "605"), ("Tiruppur", "CGWB ", "603"), ("Tiruppur ", "CGWB", "604")])
        for u in un:
            self.assertEqual(u["status"], "UNRESOLVED")
            self.assertIn("surrounding whitespace", u["reason"])
        # nothing was requested under a trimmed spelling the registry does not contain
        self.assertNotIn(("Erode", "CGWB"), planned)

    def test_unresolved_variants_are_reported_by_registry_summary_status_and_notes(self):
        self.discover()
        self.plan_state()
        st = col.cmd_status(self.ctx)
        reg = st["registry"]
        self.assertEqual(reg["unresolved_source_spellings"], 3)
        self.assertNotEqual(reg["registry_status"], "COMPLETE")
        with self.cp() as cp:
            notes = geo.variant_notes(cp)
        ws = [n for n in notes if n["kind"] == "WHITESPACE_VARIANT"]
        self.assertEqual(len(ws), 3)
        self.assertTrue(all(n["status"].startswith("UNRESOLVED") for n in ws))
        self.collect()
        a = col.cmd_audit(self.ctx)                               # coverage output lists what was never requested
        self.assertEqual(a["status"], "PASS")
        self.assertEqual(sorted(u["district_id"] for u in a["unresolved_geographic_coverage"]), ["603", "604", "605"])
        self.assertTrue(all(u["coverage"] == "UNRESOLVED" for u in a["unresolved_geographic_coverage"]))

    def test_verified_whitespace_alias_resolves_only_its_own_variant(self):
        alias = {"state": "Tamil Nadu", "agency": "CGWB", "district_variants": ["Tiruppur ", "Tiruppur"],
                 "canonical": "Tiruppur", "status": "VERIFIED", "scope": "test evidence",
                 "evidence_attempt_uids": ["u1", "u2"]}
        self.discover([alias])
        res = self.plan_state()
        self.assertEqual(len(res["verified_alias_pairs_dropped"]), 1)
        self.assertIn("Tiruppur ", res["verified_alias_pairs_dropped"][0])
        got = sorted(u["district_name_source"] for u in res["unresolved_geographic_variants"])
        self.assertEqual(got, [" Erode", "Tiruppur"])             # the padded agency and Erode stay unresolved
        self.assertEqual(res["windows_new"], 2)

    def test_unverified_alias_resolves_nothing(self):
        alias = {"state": "Tamil Nadu", "agency": "CGWB", "district_variants": [" Erode", "Erode"],
                 "canonical": "Erode", "status": "UNVERIFIED", "scope": "guess", "evidence_attempt_uids": []}
        self.discover([alias])
        res = self.plan_state()
        self.assertIn(" Erode", [u["district_name_source"] for u in res["unresolved_geographic_variants"]])
        self.assertNotIn("Erode", {w["district_name"] for w in self.windows()})

    def test_internal_whitespace_is_sent_exactly(self):
        self.discover()
        self.plan_state()
        self.collect()
        sent = {c.query["districtName"] for c in data_calls(self.fake)}
        self.assertEqual(sent, {"Tiruppur", "Kanchi  puram"})

    def test_pairs_never_strips_or_merges(self):
        self.discover()
        with self.cp() as cp:
            got = [(p.district, p.agency) for p in geo.pairs(cp)]
        self.assertEqual(got, [("Kanchi  puram", "CGWB"), ("Tiruppur", "CGWB")])


if __name__ == "__main__":
    unittest.main()
