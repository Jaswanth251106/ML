"""Test group I: network, filesystem and SQLite failure injection (M2 remediation, Problem 2).

Everything is offline. The transport tests patch ``urllib.request.urlopen`` (and make any real
socket connection fail the test); collector tests use the scripted fake server. Filesystem and
SQLite faults are injected into temporary workspaces under ``logs/m2test_*``. The real M2
checkpoint and raw archive are never opened.
"""
import builtins
import contextlib
import errno
import http.client
import io
import json
import socket
import sqlite3
import ssl
import unittest
import urllib.error
from datetime import date
from email.message import Message
from pathlib import Path
from unittest import mock

from level1_groundwater import collect_groundwater as cli
from level1_groundwater.src import collector as col
from level1_groundwater.src import response_archive as ra
from level1_groundwater.src.checkpoint import Checkpoint
from level1_groundwater.src.transport import RawResponse, Request, urllib_transport

from .fakes import NO_DATA, data_calls, no_sleep, series
from .helpers import KEY, TODAY, CollectorMixin
from .m3_support import integration_enabled, live_send_decision

URL = "https://indiawris.gov.in/Dataset/Ground%20Water%20Level?page=0"


def net(kind: str, detail: str = "injected") -> RawResponse:
    return RawResponse(None, [], None, 5, kind, detail)


def pages_requested(fake) -> list[int]:
    return [int(c.query["page"]) for c in data_calls(fake)]


# =============================================================================== network
class TransportClassificationTests(unittest.TestCase):
    """The real urllib transport, with the opener patched: no packet leaves the machine.

    M2 correction: the transport now sends through its own no-redirect opener instead of
    ``urllib.request.urlopen`` (which follows redirects), so the patch point moved from
    ``urlopen`` to ``OpenerDirector.open``. The scenarios and assertions are unchanged.
    """

    def send(self, effect=None, response=None) -> RawResponse:
        # ADR-0015: the real transport sends only under an allowed M3 decision; one is supplied here, with the
        # production flag patched on for this call only. The scenarios and assertions are unchanged.
        send = urllib_transport(["indiawris.gov.in"], authorization=live_send_decision("D", 10))
        with integration_enabled(), \
                mock.patch("socket.create_connection", side_effect=AssertionError("network access attempted")), \
                mock.patch("urllib.request.OpenerDirector.open", side_effect=effect, return_value=response) as urlopen:
            r = send(Request("POST", URL, timeout=5))
        urlopen.assert_called_once()
        return r

    def assertKind(self, r: RawResponse, kind: str) -> None:
        self.assertEqual((r.http_status, r.body, r.error_kind), (None, None, kind), r.error_detail)

    def test_dns_failure(self):
        self.assertKind(self.send(urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))), "DNS")

    def test_connection_refused(self):
        r = self.send(urllib.error.URLError(ConnectionRefusedError(10061, "actively refused")))
        self.assertKind(r, "CONNECTION_REFUSED")

    def test_connection_reset_and_remote_disconnect(self):
        self.assertKind(self.send(urllib.error.URLError(ConnectionResetError(10054, "reset by peer"))), "CONNECTION_RESET")
        self.assertKind(self.send(http.client.RemoteDisconnected("Remote end closed connection")), "CONNECTION_RESET")

    def test_connection_lost_while_reading_body(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b'{"statusCode":200,"data":[{"st', 5000)
        r = self.send(response=resp)
        self.assertKind(r, "INCOMPLETE_READ")          # the partial body is never returned as a response
        self.assertIn("more expected", r.error_detail)

    def test_timeouts(self):
        self.assertKind(self.send(socket.timeout("timed out")), "TIMEOUT")
        self.assertKind(self.send(urllib.error.URLError(TimeoutError("connect timed out"))), "TIMEOUT")

    def test_tls_failure(self):
        self.assertKind(self.send(urllib.error.URLError(ssl.SSLError(1, "CERTIFICATE_VERIFY_FAILED"))), "TLS")

    def test_malformed_http_response(self):
        self.assertKind(self.send(http.client.BadStatusLine("garbage")), "PROTOCOL")

    def test_http_error_whose_body_read_fails_keeps_status(self):
        fp = mock.MagicMock()
        fp.read.side_effect = http.client.IncompleteRead(b"", 10)
        err = urllib.error.HTTPError(URL, 503, "busy", Message(), fp)
        r = self.send(err)
        self.assertEqual((r.http_status, r.body, r.error_kind), (503, b"", None))


class NetworkFailureCollectorTests(CollectorMixin, unittest.TestCase):
    def test_network_failures_are_counted_retryable_and_never_empty(self):
        for kind in ("DNS", "CONNECTION_REFUSED", "CONNECTION_RESET", "INCOMPLETE_READ", "TIMEOUT", "TLS"):
            with self.subTest(kind=kind):
                self.make({KEY: series(5, date(2024, 1, 3))})
                self.plan()
                self.fake.push(*[net(kind)] * 4)
                out = self.collect()
                w = self.windows()[0]
                self.assertEqual((w["status"], w["last_error_category"]), ("RETRY_PENDING", f"NETWORK_{kind}"))
                with self.cp() as cp:
                    att = cp.con.execute("SELECT error_kind, classification FROM attempts").fetchall()
                    self.assertEqual(cp.pages_of(w["window_id"]), [])
                self.assertEqual([tuple(a) for a in att], [(kind, "TRANSIENT")] * 4)   # every send counted
                self.assertEqual(out["requests_used_total"], 4)
                self.collect(command="resume")                                       # source back
                self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_connection_lost_mid_window_keeps_received_pages(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        self.fake.push(None, *[net("INCOMPLETE_READ")] * 4)          # page 0 fine, page 1 lost 4 times
        self.collect()
        w = self.windows()[0]
        self.assertEqual((w["status"], w["page_count"]), ("RETRY_PENDING", 1))
        before = len(data_calls(self.fake))
        self.collect(command="resume")
        self.assertEqual(pages_requested(self.fake)[before:], [1, 2])  # page 0 is not requested again
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 25))
        with self.cp() as cp:
            self.assertEqual([p["page"] for p in cp.pages_of(w["window_id"])], [0, 1, 2])
            ok0 = cp.con.execute("SELECT COUNT(*) FROM attempts WHERE page=0 AND classification='OK'").fetchone()[0]
        self.assertEqual(ok0, 1)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_unexpected_transport_exception_is_counted_not_lost(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()

        def explode(_req):
            raise ValueError("unexpected failure inside the transport")
        self.fake.push(explode)
        out = self.collect()
        self.assertEqual(out["run_status"], "COMPLETED")
        with self.cp() as cp:
            first = cp.con.execute("SELECT error_kind, classification FROM attempts ORDER BY attempt_id").fetchone()
        self.assertEqual(tuple(first), ("TRANSPORT_EXCEPTION", "TRANSIENT"))
        self.assertEqual(out["requests_used_total"], 2)
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")

    def test_repeated_server_failures_open_the_circuit(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan(end="2024-02-29")                                    # two monthly windows
        self.fake.push(*[RawResponse(502, [], b"bad gateway", 5)] * 6)
        out = self.collect()
        self.assertEqual(out["run_status"], "CIRCUIT_OPEN")
        self.assertEqual(out["requests_this_invocation"], 6)            # threshold 6, then nothing more is sent
        statuses = sorted(w["status"] for w in self.windows())
        self.assertEqual(statuses, ["PENDING", "RETRY_PENDING"])         # nothing IN_PROGRESS, nothing EMPTY
        out = self.collect(command="resume")
        self.assertEqual({w["status"] for w in self.windows()}, {"VERIFIED_COMPLETE", "VERIFIED_EMPTY"})

    def test_invalid_or_error_responses_are_never_verified_empty(self):
        cases = {
            "invalid JSON (retried, then review)": [RawResponse(200, [], b"<html>busy</html>", 5)] * 4,
            "JSON array": [RawResponse(200, [], b"[1, 2]", 5)],
            "data null": [{"statusCode": 200, "message": "ok", "data": None}],
            "records not objects": [{"statusCode": 200, "message": "ok", "data": [1, 2]}],
            "API error envelope": [{"statusCode": 500, "message": "Internal error", "data": []}],
            "HTTP 400": [RawResponse(400, [], b"bad request", 5)],
            "HTTP 404": [RawResponse(404, [], b"not found", 5)],
        }
        for name, script in cases.items():
            with self.subTest(case=name):
                self.make({})
                self.plan()
                self.fake.push(*script)
                self.collect()
                w = self.windows()[0]
                self.assertIn(w["status"], ("REVIEW_REQUIRED", "FAILED"))
                with self.cp() as cp:
                    self.assertEqual(cp.pages_of(w["window_id"]), [])
                    empty = cp.con.execute("SELECT COUNT(*) FROM attempts WHERE classification='EMPTY'").fetchone()[0]
                self.assertEqual(empty, 0)


# =============================================================================== filesystem
class _FailingOpen:
    """Replace ``open`` inside response_archive: fail the n-th exclusive-create ('x') open."""

    def __init__(self, fail_on: int, exc: OSError | None = None, partial_write: bool = False) -> None:
        self.fail_on, self.exc, self.partial_write = fail_on, exc, partial_write
        self.creates = 0

    def __call__(self, file, mode="r", *args, **kwargs):
        if "x" not in mode:
            return builtins.open(file, mode, *args, **kwargs)
        self.creates += 1
        if self.creates != self.fail_on:
            return builtins.open(file, mode, *args, **kwargs)
        if not self.partial_write:
            raise self.exc
        real = builtins.open(file, mode, *args, **kwargs)     # the temporary file really appears on disk
        exc = self.exc

        class HalfWritten(io.RawIOBase):
            def write(self, data):
                real.write(data[: len(data) // 2])
                real.flush()
                raise exc

            def fileno(self):
                return real.fileno()

            def close(self):
                real.close()
                super().close()
        return HalfWritten()


class ArchiveWriteUnitTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from level1_groundwater.src.config import PROJECT_ROOT
        tmp = tempfile.TemporaryDirectory(prefix="m2test_", dir=PROJECT_ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def leftovers(self):
        return sorted(p.name for p in self.dir.rglob("*") if p.is_file())

    def test_disk_full_during_write_leaves_neither_final_nor_temp_file(self):
        target = self.dir / "a.body"
        fail = _FailingOpen(1, OSError(errno.ENOSPC, "No space left on device"), partial_write=True)
        with mock.patch.object(ra, "open", fail, create=True):
            with self.assertRaises(ra.ArchiveWriteError) as cm:
                ra.write_immutable(target, b"x" * 1000)
        self.assertIn("No space left on device", str(cm.exception))
        self.assertEqual(self.leftovers(), [])                      # interrupted write cleaned up, nothing final

    def test_permission_denied(self):
        fail = _FailingOpen(1, PermissionError(errno.EACCES, "Permission denied"))
        with mock.patch.object(ra, "open", fail, create=True):
            with self.assertRaises(ra.ArchiveWriteError) as cm:
                ra.write_immutable(self.dir / "a.body", b"{}")
        self.assertIn("Permission denied", str(cm.exception))
        self.assertEqual(self.leftovers(), [])

    def test_failure_before_atomic_link(self):
        with mock.patch.object(ra.os, "link", side_effect=OSError(errno.EIO, "I/O error")):
            with self.assertRaises(ra.ArchiveWriteError):
                ra.write_immutable(self.dir / "a.body", b"{}")
        self.assertEqual(self.leftovers(), [])                      # temp file removed, final name never created

    def test_existing_file_is_never_overwritten(self):
        target = self.dir / "a.body"
        ra.write_immutable(target, b"original")
        with self.assertRaises(ra.ArchiveWriteError):
            ra.write_immutable(target, b"replacement")
        self.assertEqual(target.read_bytes(), b"original")
        self.assertEqual(self.leftovers(), ["a.body"])


class FilesystemFailureCollectorTests(CollectorMixin, unittest.TestCase):
    def raw_files(self):
        root = self.ctx.profile.raw_dir
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())

    def test_permission_denied_on_raw_write_stops_run_without_false_completion(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        # creates: page 0 body (1), page 0 meta (2), page 1 body (3) -> refused
        fail = _FailingOpen(3, PermissionError(errno.EACCES, "Permission denied"))
        with mock.patch.object(ra, "open", fail, create=True), self.assertLogs("groundwater", "ERROR") as logs:
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertIn("Permission denied", out["note"])
        self.assertTrue(any("FATAL_LOCAL_ERROR" in m and "Permission denied" in m for m in logs.output))
        w = self.windows()[0]
        self.assertEqual(w["status"], "PARTIAL")                     # page 0 kept, window not complete
        with self.cp() as cp:
            self.assertEqual([p["page"] for p in cp.pages_of(w["window_id"])], [0])
            att = [tuple(r) for r in cp.con.execute("SELECT page, meta_rel FROM attempts ORDER BY attempt_id")]
            err = cp.con.execute("SELECT category, detail FROM errors WHERE category='DISK_WRITE'").fetchone()
        self.assertEqual(att[1], (1, "ARCHIVE_WRITE_FAILED"))         # the sent request is still counted
        self.assertIn("Permission denied", err[1])
        self.assertIn(".body", err[1])                                  # names the file that could not be written
        self.assertFalse([f for f in self.raw_files() if f.endswith(".tmp")])
        before = len(data_calls(self.fake))
        out = self.collect(command="resume")
        self.assertEqual(pages_requested(self.fake)[before:], [1, 2])
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 25))
        res = col.cmd_verify(self.ctx)                                  # the incident stays visible, nothing else
        self.assertEqual(res["unreferenced_archive_files"], [])
        self.assertEqual([i for i in res["issues"] if "archive write failed (recorded)" not in i], [])
        self.assertEqual(len(res["issues"]), 1)

    def test_disk_full_on_metadata_write_keeps_and_references_the_body(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        fail = _FailingOpen(2, OSError(errno.ENOSPC, "No space left on device"), partial_write=True)
        with mock.patch.object(ra, "open", fail, create=True):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertEqual(self.windows()[0]["status"], "PENDING")
        with self.cp() as cp:
            a = cp.con.execute("SELECT body_rel, body_sha256, meta_rel FROM attempts").fetchone()
        self.assertEqual(a["meta_rel"], "ARCHIVE_WRITE_FAILED")
        self.assertTrue(a["body_rel"].endswith(".body"))
        self.assertEqual(self.ctx.archive().verify(a["body_rel"], a["body_sha256"]), "OK")
        self.collect(command="resume")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(col.cmd_verify(self.ctx)["unreferenced_archive_files"], [])

    def _collected(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        self.collect()
        with self.cp() as cp:
            return [dict(r) for r in cp.pages_of(self.windows()[0]["window_id"])]

    def _resume_revalidate(self):
        before = len(data_calls(self.fake))
        col.cmd_collect(self.ctx, "resume", None, {}, None, False, False, True, True)
        return pages_requested(self.fake)[before:]

    def test_corrupted_metadata_sidecar_detected_and_page_refetched(self):
        pages = self._collected()
        meta = self.ctx.archive().resolve(pages[1]["meta_rel"])
        meta.write_bytes(meta.read_bytes().replace(b'"page": 1', b'"page": 7'))   # fixture: corruption
        self.assertTrue(any("CHECKSUM_MISMATCH" in i for i in col.cmd_verify(self.ctx)["issues"]))
        self.assertEqual(self._resume_revalidate(), [1])
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertTrue(meta.exists())                                  # kept as evidence, never deleted

    def test_truncated_body_detected_and_page_refetched(self):
        pages = self._collected()
        body = self.ctx.archive().resolve(pages[2]["body_rel"])
        body.write_bytes(body.read_bytes()[:20])                        # fixture: interrupted copy
        # Revision 6 (Codex H2): the truncation is detected, but a truncated HTTP 200 body may have advertised
        # totals that cannot be read any more, so the window is not re-fetched into VERIFIED_COMPLETE
        # (previously expected: page 2 re-fetched, complete with 25). It waits for review; the file is kept.
        self.assertEqual(self._resume_revalidate(), [])
        w = self.windows()[0]
        self.assertEqual((w["status"], w["last_error_category"]), ("REVIEW_REQUIRED", "ADVERTISED_EVIDENCE_UNVERIFIABLE"))
        self.assertTrue(body.exists())


# =============================================================================== SQLite
class SqliteFailureTests(CollectorMixin, unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(Checkpoint, "BUSY_TIMEOUT_SEC", 0.2)
        patcher.start()
        self.addCleanup(patcher.stop)

    def external_lock(self):
        """Another connection (outside the writer lock file) holding the SQLite write lock."""
        con = sqlite3.connect(str(self.ctx.profile.checkpoint_path), isolation_level=None)
        con.execute("BEGIN IMMEDIATE")
        return con

    def test_database_locked_at_start_changes_nothing(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        other = self.external_lock()
        try:
            with self.assertRaises(sqlite3.OperationalError) as cm:
                self.collect()
            self.assertIn("locked", str(cm.exception))
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = cli.main(["sample", "--config", str(self.ws.config_path)], transport=self.fake,
                                sleep=no_sleep, today=TODAY, project_config=self.ws.project_cfg)
            self.assertEqual(code, col.EXIT_ERROR)
            self.assertIn("checkpoint database error", json.loads(buf.getvalue())["error"])
        finally:
            other.rollback()
            other.close()
        self.assertEqual(self.fake.calls, [])
        with self.cp() as cp:
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 1)   # only the plan run
        self.assertEqual(self.collect()["run_status"], "COMPLETED")

    def test_database_locked_mid_run_then_recovered(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        holder = {}
        normal = self.fake

        def lock_after_send(req):
            resp = normal(req)
            if len(data_calls(normal)) == 2 and "con" not in holder:
                holder["con"] = self.external_lock()   # response arrives, then the database is locked
            return resp
        self.ctx.transport = lock_after_send
        try:
            out = self.collect()
        finally:
            holder["con"].rollback()
            holder["con"].close()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertIn("checkpoint write failed after a request was sent", out["note"])
        self.assertIn("recovery failed", out["note"])
        with self.cp() as cp:                                   # what a crash would leave behind
            self.assertEqual(cp.window(self.windows()[0]["window_id"])["status"], "IN_PROGRESS")
            self.assertEqual(cp.con.execute("SELECT status FROM runs ORDER BY run_id DESC").fetchone()[0], "RUNNING")
            # M2 correction (Codex defect 1): page 1 was reserved and committed before it was sent, so
            # the ledger already charges it (this assertion was 1 when the row was written after sending)
            self.assertEqual(cp.requests_used(), 2)
            self.assertEqual(len(cp.unresolved_attempts()), 1)
        self.ctx.transport = self.fake
        out = self.collect(command="resume")
        self.assertEqual((out["interrupted_runs_closed"], out["recovered"]["to_partial"]), (1, 1))
        self.assertEqual(out["ledger_reconciled"], 1)           # the reservation completed from the archive
        self.assertEqual(out["recovery"]["ledger"]["recovered_from_archive"], 1)
        w = self.windows()[0]
        self.assertEqual((w["status"], w["record_count"]), ("VERIFIED_COMPLETE", 25))
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 4)             # pages 0, 1 (unfinalised), 1, 2: every send counted
            self.assertEqual(len(data_calls(self.fake)), 4)
            cats = [r[0] for r in cp.con.execute("SELECT category FROM errors")]
            cls = [r[0] for r in cp.con.execute("SELECT classification FROM attempts ORDER BY attempt_id")]
        self.assertIn("LEDGER_RECOVERED", cats)
        self.assertEqual(cls[1], "RECOVERED_OK")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_failed_checkpoint_update_creates_no_false_completion(self):
        self.make({KEY: series(25, date(2024, 1, 3))})
        self.plan()
        original = Checkpoint.set_status

        def failing(cp, c, window_id, to, reason, run_id, **fields):
            if to == "VERIFIED_COMPLETE":
                raise sqlite3.OperationalError("disk I/O error")
            return original(cp, c, window_id, to, reason, run_id, **fields)
        with mock.patch.object(Checkpoint, "set_status", failing):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertIn("disk I/O error", out["note"])
        w = self.windows()[0]
        self.assertEqual(w["status"], "PARTIAL")                       # never VERIFIED_COMPLETE
        with self.cp() as cp:
            hist = [r[0] for r in cp.con.execute("SELECT to_status FROM status_history")]
            self.assertEqual(len(cp.pages_of(w["window_id"])), 3)      # receipts already committed are kept
        self.assertNotIn("VERIFIED_COMPLETE", hist)
        n = len(data_calls(self.fake))
        self.collect(command="resume")
        self.assertEqual(len(data_calls(self.fake)), n)                # receipts reused: no new request
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_failed_reservation_sends_nothing(self):
        """M2 correction (Codex defect 1). Before the correction the ledger row was written after the
        send, and this test injected that failure (one request sent, ledger row lost, reconciled as
        UNRECORDED). The row is now a reservation committed first, so the same fault means nothing
        is sent. The post-send failure is covered by test_failed_finalisation_after_send_is_recovered."""
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        original = Checkpoint.record_attempt
        calls = {"n": 0}

        def failing(cp, c, **row):
            calls["n"] += 1
            if calls["n"] == 1:
                raise sqlite3.OperationalError("database disk image is malformed")
            return original(cp, c, **row)
        with mock.patch.object(Checkpoint, "record_attempt", failing):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertEqual(data_calls(self.fake), [])
        self.assertEqual(self.windows()[0]["status"], "PENDING")
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 0)
        out = self.collect(command="resume")
        self.assertEqual(out["ledger_reconciled"], 0)
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(len(data_calls(self.fake)), 1)
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_failed_finalisation_after_send_is_recovered(self):
        self.make({KEY: series(5, date(2024, 1, 3))})
        self.plan()
        original = Checkpoint.finalize_attempt
        calls = {"n": 0}

        def failing(cp, c, uid, **fields):
            calls["n"] += 1
            if calls["n"] == 1:
                raise sqlite3.OperationalError("database disk image is malformed")
            return original(cp, c, uid, **fields)
        with mock.patch.object(Checkpoint, "finalize_attempt", failing):
            out = self.collect()
        self.assertEqual(out["run_status"], "FATAL_LOCAL_ERROR")
        self.assertEqual(len(data_calls(self.fake)), 1)
        with self.cp() as cp:
            self.assertEqual(cp.requests_used(), 1)               # the reservation stays charged
            self.assertEqual([r["classification"] for r in cp.unresolved_attempts()], ["RESERVED"])
        out = self.collect(command="resume")
        self.assertEqual(out["recovery"]["ledger"]["recovered_from_archive"], 1)
        with self.cp() as cp:
            first = cp.con.execute("SELECT classification FROM attempts ORDER BY attempt_id").fetchone()[0]
            self.assertEqual(cp.unresolved_attempts(), [])
        self.assertEqual(first, "RECOVERED_OK")
        self.assertEqual(self.windows()[0]["status"], "VERIFIED_COMPLETE")
        self.assertEqual(col.cmd_verify(self.ctx)["status"], "PASS")

    def test_interrupted_transactions_roll_back(self):
        self.make()
        self.plan()
        path = self.ctx.profile.checkpoint_path
        wid = self.windows()[0]["window_id"]
        with Checkpoint(path) as cp:
            with self.assertRaises(KeyboardInterrupt):
                with cp.tx() as c:
                    cp.record_page(c, window_id=wid, page=0, attempt_uid="u", outcome="OK", record_count=1,
                                   meta_rel="m", meta_sha256="s", validation_status="VALID", received_utc="t")
                    raise KeyboardInterrupt
            self.assertEqual(cp.pages_of(wid), [])
        raw = sqlite3.connect(str(path), isolation_level=None)          # a process dying mid-transaction
        raw.execute("BEGIN IMMEDIATE")
        raw.execute("UPDATE windows SET status='VERIFIED_COMPLETE'")
        raw.close()                                                     # closed without COMMIT
        self.assertEqual(self.windows()[0]["status"], "PENDING")
        self.assertFalse(Path(str(path) + "-journal").exists())

    def test_duplicate_attempt_and_receipt_insertion_refused(self):
        self.make()
        self.plan()
        wid = self.windows()[0]["window_id"]
        row = dict(attempt_uid="dup", run_id=None, source_id="s", kind="data", window_id=wid, page=0, method="POST",
                   url="u", requested_utc="t", classification="OK", meta_rel="m", meta_sha256="s")
        with Checkpoint(self.ctx.profile.checkpoint_path) as cp:
            with cp.tx() as c:
                cp.record_attempt(c, **row)
            with self.assertRaises(sqlite3.IntegrityError):
                with cp.tx() as c:
                    cp.record_error(c, None, wid, "dup", 0, "X", "must roll back with the duplicate", False)
                    cp.record_attempt(c, **row)
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM errors").fetchone()[0], 0)
            self.assertEqual(cp.con.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
