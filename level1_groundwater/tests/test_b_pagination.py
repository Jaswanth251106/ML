"""Test group B: pagination, repeated pages, unstable ordering, totals, page limits."""
import unittest
from datetime import date

from level1_groundwater.src import api_contract as ac
from level1_groundwater.src.transport import RawResponse

from .fakes import NO_DATA, data_calls, series
from .helpers import KEY, CollectorMixin


def pages_requested(fake):
    return [int(c.query["page"]) for c in data_calls(fake)]


class PaginationTests(CollectorMixin, unittest.TestCase):
    def test_single_short_page(self):
        self.make({KEY: series(7, date(2024, 1, 3))})
        self.plan()
        out = self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["page_count"], w["record_count"]), ("VERIFIED_COMPLETE", 1, 7))
        self.assertEqual(pages_requested(self.fake), [0])
        self.assertEqual(out["run_status"], "COMPLETED")

    def test_first_intermediate_final_pages(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["page_count"], w["record_count"]), ("VERIFIED_COMPLETE", 3, 25))
        self.assertEqual(pages_requested(self.fake), [0, 1, 2])
        self.assertEqual([c.query["startdate"] + c.query["enddate"] for c in data_calls(self.fake)][0],
                         "2024-01-012024-01-31")

    def test_exact_multiple_ends_on_no_data_page(self):
        self.make({KEY: series(20, date(2024, 1, 3))})
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["page_count"], w["record_count"]), ("VERIFIED_COMPLETE", 3, 20))
        with self.cp() as cp:
            last = cp.pages_of(w["window_id"])[-1]
        self.assertEqual((last["page"], last["outcome"], last["record_count"]), (2, ac.EMPTY, 0))

    def test_empty_window_needs_confirmed_archived_evidence(self):
        self.make({})
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual(w["status"], "VERIFIED_EMPTY")
        self.assertEqual(pages_requested(self.fake), [0, 0])   # empty_confirm_attempts = 2
        with self.cp() as cp:
            n = cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification='EMPTY'").fetchone()[0]
        self.assertEqual(n, 2)

    def test_timeout_is_never_empty(self):
        self.make({})
        timeout = RawResponse(None, [], None, 60000, "TIMEOUT", "timed out")
        self.fake.push(*[timeout] * 4)
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual(w["status"], "RETRY_PENDING")
        self.assertEqual(w["last_error_category"], "NETWORK_TIMEOUT")

    def test_repeated_page_splits_window_and_keeps_evidence(self):
        self.make({KEY: series(15, date(2024, 1, 3), stations=1, per_day=1)}, repeat_page=1)
        self.plan()
        self.collect()
        ws = self.windows()
        parent = [w for w in ws if w["depth"] == 0][0]
        self.assertEqual(parent["status"], "SPLIT")
        self.assertEqual(parent["last_error_category"], "PAGINATION_REPEATED")
        kids = [w for w in ws if w["parent_window_id"] == parent["window_id"]]
        self.assertEqual(len(kids), 2)
        # the fake repeats page 1 for every query, so children keep splitting until one page suffices
        self.assertEqual({w["status"] for w in ws if w["depth"] > 0}, {"VERIFIED_COMPLETE", "SPLIT"})
        leaves = [w for w in ws if w["status"] == "VERIFIED_COMPLETE"]
        self.assertTrue(all(w["page_count"] == 1 for w in leaves))
        self.assertEqual(sum(w["record_count"] for w in leaves), 15)
        with self.cp() as cp:
            self.assertEqual(len(cp.pages_of(parent["window_id"])), 2)   # parent's pages kept as evidence

    def test_unstable_ordering_detected_as_cross_page_duplicates(self):
        self.make({KEY: series(25, date(2024, 1, 3))}, unstable=True)
        self.plan()
        self.collect(max_requests=3)
        parent = [w for w in self.windows() if w["depth"] == 0][0]
        self.assertEqual(parent["status"], "SPLIT")
        self.assertIn(parent["last_error_category"], ("PAGINATION_CROSS_PAGE_DUPLICATES", "PAGINATION_REPEATED"))

    def test_inconsistent_total_metadata(self):
        self.make({})
        rows = series(5, date(2024, 1, 3))
        self.fake.push({"statusCode": 200, "message": "ok", "totalElements": 9, "data": rows})
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "PAGINATION_TOTAL_MISMATCH"))

    def test_oversized_page_rejected(self):
        self.make({})
        self.fake.push({"statusCode": 200, "message": "ok", "data": series(11, date(2024, 1, 3))})
        self.plan()
        self.collect()
        self.assertEqual(self.windows()[0]["last_error_category"], "PAGINATION_OVERSIZE")

    def test_page_limit_splits(self):
        self.make({KEY: series(35, date(2024, 1, 3))}, overrides={"collection": {"max_pages_per_window": 2}})
        self.plan()
        self.collect()
        ws = self.windows()
        self.assertEqual([w for w in ws if w["depth"] == 0][0]["last_error_category"], "PAGE_LIMIT")
        done = [w for w in ws if w["status"] == "VERIFIED_COMPLETE"]
        self.assertEqual(sum(w["record_count"] for w in done), 35)

    def test_premature_termination_then_missing_page_resumed(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        bad = RawResponse(503, [("Retry-After", "1")], b"busy", 5)
        # page 0 normal, then page 1 fails on every retry (1 + max_retries attempts)
        self.fake.push(None, *([bad] * 4))
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("RETRY_PENDING", "HTTP_503"))
        with self.cp() as cp:
            self.assertEqual([p["page"] for p in cp.pages_of(w["window_id"])], [0])
        before = len(data_calls(self.fake))
        self.collect(command="resume")
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 25))
        self.assertEqual([int(c.query["page"]) for c in data_calls(self.fake)[before:]], [1, 2])

    def test_retry_after_transient_failure(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.fake.push(RawResponse(502, [], b"bad gateway", 5))
        self.plan()
        self.collect()
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(pages_requested(self.fake), [0, 0])

    def test_no_data_page_inside_pagination_is_eof_not_error(self):
        self.make({})
        self.fake.push({"statusCode": 200, "message": "ok", "data": series(10, date(2024, 1, 3))}, NO_DATA)
        self.plan()
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"], w["page_count"]), ("VERIFIED_COMPLETE", 10, 2))


if __name__ == "__main__":
    unittest.main()
