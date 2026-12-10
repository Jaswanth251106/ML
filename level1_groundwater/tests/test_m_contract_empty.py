"""M. Strict response contract and empty-window confirmation (M2 correction, Codex defects 5 and 6).

Defect 5: responses were parsed leniently (lossy decoding, tolerated envelope changes, an HTTP-200
application 429 could look like data or no-data). There is now one strict contract
(``api_contract.classify``) used by collection, by the evidence validator (verify/resume) and by
export.

Defect 6: an interruption after a page-0 no-data receipt was committed, but before the window was
marked, left a receipt that a later run read as end-of-pagination: the window became
VERIFIED_COMPLETE with no data and no confirmation. The receipt and VERIFIED_EMPTY are now one
transaction, the receipt lists every confirmation attempt with its body checksum, and a page-0
no-data receipt on a window that is not VERIFIED_EMPTY is never trusted.
"""
from __future__ import annotations

import json
import unittest
from datetime import date
from unittest import mock

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.evidence import empty_confirmations
from level1_groundwater.src.response_archive import ResponseArchive
from level1_groundwater.src.transport import RawResponse

from .fakes import NO_DATA, FakeClock, data_calls, rec, series
from .helpers import KEY, CollectorMixin, make_legacy


def b(obj) -> bytes:
    return json.dumps(obj).encode()


OK_BODY = {"statusCode": 200, "message": "Data fetched successfully", "data": [rec("S1", "2024-01-03T00:00:00", -1.5)]}


class StrictContractTests(unittest.TestCase):
    CASES = {
        "valid": (200, b(OK_BODY), ac.OK, False),
        "documented_empty": (200, b(NO_DATA), ac.EMPTY, False),
        "unknown_empty_status_200": (200, b({"statusCode": 200, "message": "ok", "data": []}), ac.UNKNOWN, False),
        "application_429": (200, b({"statusCode": 429, "message": "Too Many Requests", "data": []}), ac.TRANSIENT, True),
        "application_503": (200, b({"statusCode": 503, "message": "busy", "data": None}), ac.TRANSIENT, True),
        "application_500": (200, b({"statusCode": 500, "message": "Internal Server Error", "data": None}),
                            ac.API_ERROR, False),
        "application_500_other_message_empty_list": (200, b({"statusCode": 500, "message": "Something else", "data": []}),
                                                     ac.API_ERROR, False),
        "missing_status": (200, b({"message": "ok", "data": []}), ac.SCHEMA_ERROR, False),
        "status_wrong_type": (200, b({"statusCode": "200", "message": "ok", "data": []}), ac.SCHEMA_ERROR, False),
        "status_boolean": (200, b({"statusCode": True, "message": "ok", "data": []}), ac.SCHEMA_ERROR, False),
        "data_wrong_type": (200, b({"statusCode": 200, "message": "ok", "data": {"a": 1}}), ac.SCHEMA_ERROR, False),
        "record_wrong_type": (200, b({"statusCode": 200, "message": "ok", "data": [1]}), ac.SCHEMA_ERROR, False),
        "pagination_field_wrong_type": (200, b({**OK_BODY, "totalPages": "2"}), ac.SCHEMA_ERROR, False),
        "invalid_utf8": (200, b'{"statusCode":200,"message":"\xff","data":[]}', ac.SCHEMA_ERROR, True),
        "invalid_json": (200, b'{"statusCode":200,', ac.SCHEMA_ERROR, True),
        "non_standard_constant": (200, b'{"statusCode":200,"message":"ok","data":[{"v":NaN}]}', ac.SCHEMA_ERROR, True),
        "duplicate_key": (200, b'{"statusCode":200,"statusCode":200,"message":"ok","data":[]}', ac.SCHEMA_ERROR, True),
        "byte_order_mark": (200, b"\xef\xbb\xbf" + b(OK_BODY), ac.SCHEMA_ERROR, True),
        "extra_envelope_field": (200, b({**OK_BODY, "extra": 1}), ac.UNKNOWN, False),
        "changed_envelope": (200, b({"status": 200, "msg": "ok", "result": []}), ac.SCHEMA_ERROR, False),
        "top_level_array": (200, b"[]", ac.SCHEMA_ERROR, False),
        "http_429": (429, b(NO_DATA), ac.TRANSIENT, True),
        "http_500_with_no_data_body": (500, b(NO_DATA), ac.TRANSIENT, True),
        "http_302": (302, b"", ac.REDIRECT, False),
    }

    def test_every_case(self):
        for name, (status, body, kind, retryable) in self.CASES.items():
            with self.subTest(case=name):
                c = ac.classify(status, body)
                self.assertEqual(c.kind, kind, c.detail)
                self.assertEqual(ac.is_retryable(c), retryable)
                if kind != ac.OK:
                    self.assertFalse(c.records)          # nothing but OK ever yields records

    def test_unknown_fields_inside_records_are_kept_verbatim(self):
        body = {**OK_BODY, "data": [{**OK_BODY["data"][0], "newField": "x"}]}
        self.assertEqual(ac.classify(200, b(body)).records[0]["newField"], "x")


class ContractInCollectionTests(CollectorMixin, unittest.TestCase):
    """The same contract decides the window outcome during collection."""

    page_size = 10

    def run_with(self, *responses):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        self.fake.push(*responses)
        out = self.collect()
        w = self.windows()[0]
        return out, w["status"], w["last_error_category"]

    def test_unknown_or_changed_envelopes_go_to_review_never_empty_or_complete(self):
        for body, category in ((b({"statusCode": 200, "message": "ok", "data": []}), "UNKNOWN_ENVELOPE"),
                               (b({**OK_BODY, "extra": 1}), "UNKNOWN_ENVELOPE"),
                               (b({"status": 200, "msg": "ok", "result": []}), "SCHEMA"),
                               (b({"statusCode": 500, "message": "Internal Server Error", "data": None}), "API_ERROR")):
            with self.subTest(body=body[:40]):
                out, status, cat = self.run_with(RawResponse(200, [], body, 3))
                self.assertEqual((status, cat), ("REVIEW_REQUIRED", category))
                self.assertEqual(out["run_status"], "FAILED_WORK_REMAINS")

    def test_application_429_is_retried_not_data(self):
        limited = RawResponse(200, [], b({"statusCode": 429, "message": "Too Many Requests", "data": []}), 3)
        out, status, cat = self.run_with(*[limited] * 4)
        self.assertEqual((status, cat), ("RETRY_PENDING", "API_429"))
        self.assertEqual(len(data_calls(self.fake)), 4)

    def test_corrupted_body_is_retried_then_accepted(self):
        out, status, _ = self.run_with(RawResponse(200, [], b'{"statusCode":200,"message":"\xff","data":[]}', 3))
        self.assertEqual(status, "VERIFIED_COMPLETE")
        self.assertEqual(len(data_calls(self.fake)), 2)


class EmptyConfirmationTests(CollectorMixin, unittest.TestCase):
    page_size = 10

    def setup_empty(self):
        self.clock = FakeClock()
        self.make({}, clock=self.clock)          # the fake has no data for the pair: page 0 is the no-data envelope
        self.plan()
        self.wid = self.windows()[0]["window_id"]

    def receipt(self):
        with self.cp() as cp:
            rows = [dict(r) for r in cp.pages_of(self.wid)]
        return rows

    def test_first_empty_then_second_confirms(self):
        self.setup_empty()
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        self.assertEqual(len(data_calls(self.fake)), 2)
        (r,) = self.receipt()
        conf = empty_confirmations(r)
        self.assertEqual(len(conf), 2)
        self.assertEqual(len({c["attempt_uid"] for c in conf}), 2)                    # distinct identities
        self.assertIn(r["attempt_uid"], [c["attempt_uid"] for c in conf])
        with self.cp() as cp:
            for c in conf:
                a = cp.con.execute("SELECT * FROM attempts WHERE attempt_uid=?", (c["attempt_uid"],)).fetchone()
                self.assertEqual((a["classification"], a["body_sha256"]), (ac.EMPTY, c["body_sha256"]))
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_interruption_before_the_confirmation_commit(self):
        self.setup_empty()

        def die(_req):
            raise KeyboardInterrupt
        self.fake.push(None, die)                                  # first empty received, killed while confirming
        out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        w = self.windows()[0]
        self.assertEqual(w["status"], "PENDING")
        self.assertEqual(self.receipt(), [])                       # no page-0 receipt without the terminal state
        self.clock.advance(self.ctx.cfg.network["uncertain_attempt_cooldown_sec"] + 1)
        self.collect(command="resume")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        self.assertEqual(len(data_calls(self.fake)), 4)            # confirmation starts again from scratch
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_failure_inside_the_commit_rolls_back_receipt_and_status(self):
        self.setup_empty()
        with mock.patch.object(Checkpoint, "record_page", side_effect=KeyboardInterrupt):
            out = self.collect()
        self.assertEqual(out["run_status"], "INTERRUPTED")
        self.assertEqual((self.windows()[0]["status"], self.receipt()), ("PENDING", []))
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 2)                # both confirmations stay charged
        self.collect(command="resume")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_codex_case_stale_empty_receipt_is_never_read_as_complete(self):
        """The state the pre-correction code could leave: a page-0 no-data receipt, window not terminal."""
        self.setup_empty()
        self.collect()
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE windows SET status='PARTIAL' WHERE window_id=?", (self.wid,))
        out = self.collect(command="resume")
        w = self.windows()[0]
        self.assertNotEqual(w["status"], "VERIFIED_COMPLETE")
        self.assertEqual(w["status"], "VERIFIED_EMPTY")            # re-confirmed with two new archived attempts
        self.assertEqual(len(data_calls(self.fake)), 4)
        with self.cp() as cp:
            cats = [r[0] for r in cp.con.execute("SELECT category FROM errors")]
        self.assertIn("EMPTY_RECEIPT_INCONSISTENT", cats)
        self.assertEqual(out["run_status"], "COMPLETED")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_restart_during_confirmation_after_a_rate_limit(self):
        self.setup_empty()
        limited = RawResponse(429, [("Retry-After", "30")], b"", 3)
        self.fake.push(None, *[limited] * 4)
        self.collect()
        self.assertEqual(self.windows()[0]["status"], "RETRY_PENDING")
        self.assertEqual(self.receipt(), [])
        self.clock.advance(60)
        self.collect(command="resume")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")

    def test_empty_final_page_after_data_is_end_of_pagination_not_an_empty_window(self):
        self.setup_empty()
        recs = series(10, date(2024, 1, 3))
        self.fake.push({"statusCode": 200, "message": "ok", "data": recs}, NO_DATA)
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"], w["page_count"]), ("VERIFIED_COMPLETE", 10, 2))
        self.assertEqual(len(data_calls(self.fake)), 2)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_inconsistent_confirmations(self):
        for second, category in (({"statusCode": 200, "message": "ok", "data": [rec("S1", "2024-01-03T00:00:00", 1)]},
                                  "EMPTY_INCONSISTENT"),
                                 ({"statusCode": 500, "message": "Internal Server Error", "data": None}, "API_ERROR")):
            with self.subTest(second=second["message"]):
                self.setup_empty()
                self.fake.push(None, second)
                self.collect()
                w = self.windows()[0]
                self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", category))
                self.assertEqual(self.receipt(), [])

    def test_duplicate_confirmation_identity_is_refused(self):
        self.setup_empty()
        with mock.patch.object(ResponseArchive, "new_uid", return_value="20261202T100000_000000000000"):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertEqual(len(data_calls(self.fake)), 1)            # the second reservation failed: nothing sent
        self.assertNotEqual(self.windows()[0]["status"], "VERIFIED_EMPTY")

    def test_pre_correction_evidence_form_is_checked_as_strictly(self):
        """The M2 sample's VERIFIED_EMPTY receipts predate the confirmation list; the validator then uses the
        ledger's page-0 EMPTY attempts and applies the same checksum, contract and consistency checks."""
        self.setup_empty()
        self.collect()
        (r,) = self.receipt()
        conf = empty_confirmations(r)
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE pages SET pagination_meta_json='{}' WHERE window_id=? AND page=0", (self.wid,))
        # M2 correction (Codex re-verification, finding 3). Until Revision 4 removing the list from a receipt
        # written by corrected code was accepted as the legacy form (a bypass). The legacy form is now accepted
        # only for receipts written by pre-correction code (0.1.x), as in the M2 sample.
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")
        # Revision 5 (Codex finding on Revision 4): relabelling only the run is a downgrade and stays FAIL; the
        # legacy form is accepted only when the run, ledger and archived sidecar all identify 0.1.x.
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
            c.execute("UPDATE runs SET code_version='level1_groundwater 0.1.0 (M2)'")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "FAIL")
        make_legacy(self.ctx, self.wid)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")
        with self.cp() as cp:
            other = cp.con.execute("SELECT body_rel FROM attempts WHERE attempt_uid=?",
                                   (next(c["attempt_uid"] for c in conf if c["attempt_uid"] != r["attempt_uid"]),)).fetchone()[0]
        self.ctx.archive().resolve(other).write_bytes(b'{"statusCode":200,"message":"ok","data":[]}')
        v = col.cmd_verify(self.ctx)
        self.assertEqual(v["status"], "FAIL")
        self.assertTrue(any("confirmation" in i and "CHECKSUM_MISMATCH" in i for i in v["issues"]), v["issues"])

    def test_validator_rejects_duplicated_or_missing_confirmation_evidence(self):
        self.setup_empty()
        self.collect()
        (r,) = self.receipt()
        conf = empty_confirmations(r)
        for name, bad in (("duplicate", [conf[0], conf[0]]), ("too_few", conf[:1]),
                          ("unknown_attempt", [conf[0], {"attempt_uid": "nope", "body_sha256": "x"}])):
            with self.subTest(evidence=name):
                meta = json.loads(r["pagination_meta_json"])
                meta["empty_confirmations"] = bad
                with Checkpoint(self.ctx.profile.checkpoint_path) as cp, cp.tx() as c:
                    c.execute("UPDATE pages SET pagination_meta_json=? WHERE window_id=? AND page=0",
                              (json.dumps(meta), self.wid))
                v = col.cmd_verify(self.ctx)
                self.assertEqual(v["status"], "FAIL")
                self.assertTrue(any("confirmation" in i for i in v["issues"]), v["issues"])


if __name__ == "__main__":
    unittest.main()
