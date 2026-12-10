"""Execute one request window: paginate, validate, archive receipts, decide the window status.

A window is VERIFIED_COMPLETE only when:
- every page 0..n has a VALID receipt that passes ``evidence.receipt_problem``;
- each page returned statusCode 200 with at most ``size`` records;
- no page repeats an earlier page (same records or the same response body);
- no observation key appears on two different pages;
- any pagination metadata the source sent is consistent: page indices, totalPages, totals
  (``evidence.PaginationState``);
- pagination ended with a short page, the documented no-data envelope after an exact multiple,
  or the advertised last page. A short page while the metadata advertises more pages is never
  an end (Codex defect 4).

A window is VERIFIED_EMPTY only when page 0 returned the documented no-data envelope on
``empty_confirm_attempts`` distinct archived attempts with identical envelopes. The receipt
(listing every confirmation attempt) and the status change are committed in **one** transaction.
A page-0 no-data receipt therefore never exists without the terminal state, and is never read
as end-of-pagination (Codex defect 6). Timeouts, HTTP errors, application errors, unknown
envelopes and redirects are never treated as empty.

Unstable pagination (repeated pages or cross-page duplicate keys; see the M1 audit, OV-GW-02) and
windows needing more than ``max_pages_per_window`` pages are split into two halves. The parent's
SPLIT status and both children are committed in one transaction (Codex defect 3); the parent's
archived pages are kept as evidence. Legacy basis: pilot ``pagination.execute_window`` (M1 C05).

Revision 4 (Codex re-verification):
- a page-0 no-data envelope whose own metadata advertises records, pages or another page is never
  confirmed or accepted as empty: the window goes to REVIEW_REQUIRED (``EMPTY_METADATA_CONFLICT``);
- pagination metadata of a reused page comes from its archived response body, never from the
  receipt. A receipt whose stored metadata disagrees with its body is repaired from the body and
  the repair is recorded (``RECEIPT_META_REPAIRED``);
- the most pages any archived response of the window ever advertised is a floor pagination must
  reach before VERIFIED_COMPLETE or VERIFIED_EMPTY (``PAGINATION_PREVIOUSLY_ADVERTISED``).

Revision 5 (ADR-0007):
- the window's requirements are ``evidence.advertised_constraints``: every page count *and record
  total* any archived response advertised. They are rebuilt from the archive at the start of every
  execution and extended with each new response. Pagination ends only when the evidenced data
  pages and records equal them (``PAGINATION_PREVIOUSLY_ADVERTISED``,
  ``PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED``). Contradictory advertisements stop the window
  before another request is spent (``PAGINATION_ADVERTISED_CONFLICT``);
- a window with advertised totals is never split: the children could not inherit the parent's
  totals, so the window goes to REVIEW_REQUIRED (``SPLIT_BLOCKED_BY_ADVERTISED_TOTALS``).

Revision 7 (ADR-0011):
- the constraints include every evidence-integrity problem of the shared contract
  (``evidence.advertised_constraints``): unrecognised envelopes (``REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE``),
  a window whose parameters no longer reproduce its planned ID, e.g. a changed ``page_size``
  (``WINDOW_IDENTITY_CONFLICT``), archived requests that are not the planned request
  (``REQUEST_IDENTITY_CONFLICT``) and duplicate, re-pointed or unowned archive files
  (``ARCHIVE_CLAIM_CONFLICT``). Any of them stops the window before a request is sent; nothing is reset;
- ``_final_gate`` rebuilds the contract from the archive immediately before VERIFIED_COMPLETE or
  VERIFIED_EMPTY is committed, so responses archived during this execution (including retried ones that
  never became receipts) are judged exactly as verify, deep resume and export judge them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date

from . import api_contract as ac
from .api_client import RetryDeferred, WrisClient
from .checkpoint import Checkpoint, Window, utc_now
from .evidence import (AdvertisedConstraints, PaginationState, advertised_constraints, empty_page0_problem,
                       page_signature, receipt_problem)
from .observations import identity
from .request_planner import split_window
from .response_archive import ResponseArchive

__all__ = ["WindowExecutor", "WindowResult", "StopRun", "page_signature"]


class StopRun(RuntimeError):
    """A condition that must stop the whole run (authentication refused, redirect)."""


@dataclass
class WindowResult:
    window_id: str
    status: str
    pages: int = 0
    records: int = 0
    reason: str = ""


class WindowExecutor:
    def __init__(self, cfg, cp: Checkpoint, client: WrisClient, archive: ResponseArchive, run_id: int,
                 today: date) -> None:
        self.cfg, self.cp, self.client, self.archive = cfg, cp, client, archive
        self.run_id, self.today = run_id, today
        col, net = cfg.collection, cfg.network
        self.max_pages = int(col["max_pages_per_window"])
        self.min_days = int(col["min_window_days"])
        self.empty_confirm = int(col["empty_confirm_attempts"])
        self.retry_limit = int(net["retry_limit_per_window"])

    # ----- helpers
    def _finish(self, w: Window, status: str, reason: str, category: str | None = None, retry_eligible: bool = False,
                attempt_uid: str | None = None, page: int | None = None, **fields) -> WindowResult:
        with self.cp.tx() as c:
            if category:
                self.cp.record_error(c, self.run_id, w.window_id, attempt_uid, page, category, reason, retry_eligible)
                fields.update(last_error_category=category, last_error_detail=reason[:500])
            self.cp.set_status(c, w.window_id, status, reason, self.run_id, **fields)
        return WindowResult(w.window_id, status, fields.get("page_count", 0), fields.get("record_count", 0), reason)

    def _split_or_review(self, w: Window, reason: str, category: str, pages: int, records: int) -> WindowResult:
        cons = getattr(self, "_cons", None)
        if cons is not None and cons.binding:
            return self._finish(w, "REVIEW_REQUIRED", f"{reason}; not split, because archived responses advertised "
                                f"totals for this window (totalPages {cons.total_pages}, records {cons.total_records}) "
                                "that child windows could not inherit", "SPLIT_BLOCKED_BY_ADVERTISED_TOTALS", False,
                                page_count=pages, record_count=records)
        children = split_window(w, self.min_days, self.today)
        if not children:
            return self._finish(w, "REVIEW_REQUIRED", f"{reason}; window cannot be split further", category, False,
                                page_count=pages, record_count=records)
        # one transaction: parent SPLIT + both children (+ their parent links); any failure rolls back all of it
        with self.cp.tx() as c:
            self.cp.record_error(c, self.run_id, w.window_id, None, None, category, reason, True)
            self.cp.set_status(c, w.window_id, "SPLIT", f"{reason}; split into {len(children)}", self.run_id,
                               page_count=pages, record_count=records, last_error_category=category)
            self.cp.insert_windows(c, children, self.run_id, reason=f"child of {w.window_id}")
        return WindowResult(w.window_id, "SPLIT", pages, records, reason)

    def _receipt(self, w: Window, page: int, res, records: list, outcome: str, extra_meta: dict | None = None,
                 c=None) -> None:
        a = res.archived
        meta = dict(ac.total_metadata(res.cls.body))
        meta.update(extra_meta or {})
        row = dict(window_id=w.window_id, page=page, attempt_uid=a.uid, http_status=res.response.http_status,
                   api_status_code=res.cls.api_status_code, api_message=res.cls.api_message, outcome=outcome,
                   record_count=len(records), body_rel=a.body_rel, body_sha256=a.body_sha256, meta_rel=a.meta_rel,
                   meta_sha256=a.meta_sha256, page_signature=page_signature(records),
                   pagination_meta_json=json.dumps(meta, sort_keys=True), validation_status="VALID",
                   received_utc=utc_now())
        if c is not None:
            self.cp.record_page(c, **row)
            return
        with self.cp.tx() as tx:
            self.cp.record_page(tx, **row)

    def _valid_receipts(self, w: Window) -> dict[int, dict]:
        """Receipts that pass the shared evidence validator; broken ones are invalidated (files kept)."""
        good = {}
        for r in self.cp.pages_of(w.window_id):
            if r["validation_status"] != "VALID":
                continue
            problem = receipt_problem(self.cp, self.archive, r, deep=True)
            if problem == "PAGINATION_META_MISMATCH":
                r = self._repair_receipt_meta(w, r)
                problem = receipt_problem(self.cp, self.archive, r, deep=True)
            if problem is None:
                good[r["page"]] = dict(r)
                continue
            with self.cp.tx() as c:
                self.cp.invalidate_page(c, w.window_id, r["page"], problem)
                self.cp.record_error(c, self.run_id, w.window_id, r["attempt_uid"], r["page"],
                                     f"ARCHIVE_{problem}", f"receipt for page {r['page']} rejected: {problem}", True)
        return good

    def _repair_receipt_meta(self, w: Window, r):
        """Rebuild a receipt's pagination metadata from its archived body (the receipt is derived data).

        Only reached when every other receipt check passed, so the body is intact and authoritative.
        Non-pagination keys (the empty-confirmation list) are kept as they were. The repair is
        recorded as an error row, so it stays visible.
        """
        body = self.archive.read_body(r["body_rel"]) if r["body_rel"] else None
        truth = ac.total_metadata(ac.classify(r["http_status"], body).body)
        try:
            old = json.loads(r["pagination_meta_json"] or "{}")
        except (TypeError, ValueError):
            old = None
        keep = {k: v for k, v in old.items() if k not in ac.PAGINATION_INT_FIELDS} if isinstance(old, dict) else {}
        new = json.dumps({**keep, **truth}, sort_keys=True)
        with self.cp.tx() as c:
            c.execute("UPDATE pages SET pagination_meta_json=? WHERE window_id=? AND page=?",
                      (new, w.window_id, r["page"]))
            self.cp.record_error(c, self.run_id, w.window_id, r["attempt_uid"], r["page"], "RECEIPT_META_REPAIRED",
                                 f"page {r['page']}: stored pagination metadata {str(r['pagination_meta_json'])[:200]!r} "
                                 f"did not match the archived response; rebuilt as {new[:200]}", False)
        return self.cp.con.execute("SELECT * FROM pages WHERE window_id=? AND page=?", (w.window_id, r["page"])).fetchone()

    def _end_problem(self, state: PaginationState, cons: AdvertisedConstraints, data_pages: int, records_total: int):
        return state.end_problem(data_pages, records_total) or cons.end_problem(data_pages, records_total)

    def _page(self, w: Window, page: int, original_status: str):
        """Request one page. If a retry deadline defers it before sending, restore the window and re-raise."""
        try:
            return self.client.data_page(w, page)
        except RetryDeferred as exc:
            n = self.cp.con.execute("SELECT COUNT(*) FROM pages WHERE window_id=? AND validation_status='VALID'",
                                    (w.window_id,)).fetchone()[0]
            back = "PARTIAL" if n and original_status == "PENDING" else original_status
            with self.cp.tx() as c:
                self.cp.set_status(c, w.window_id, back, f"not attempted: {exc}", self.run_id,
                                   attempt_count=w.attempt_count - 1)
            w.attempt_count -= 1
            raise

    def _transient(self, w: Window, res, page: int, reason: str, receipts: int, records: int) -> WindowResult:
        """TRANSIENT outcome: RETRY_PENDING (or FAILED once the window retry limit is reached).

        Never VERIFIED_EMPTY. If the client deferred because of a long server delay (or a block
        for operator review), the deadline is in the reason and the whole run stops.
        """
        status = "RETRY_PENDING" if w.attempt_count < self.retry_limit else "FAILED"
        if res.retry_not_before:
            reason += f"; retry not before {res.retry_not_before}"
        committed = self.cp.con.execute("SELECT COUNT(*) FROM pages WHERE window_id=? AND validation_status='VALID'",
                                        (w.window_id,)).fetchone()[0]
        result = self._finish(w, status, reason, _transient_category(res), status == "RETRY_PENDING",
                              res.attempt_uid, page, page_count=max(receipts, committed), record_count=records)
        pending = self.client.pending_deferral()
        if pending is not None:
            raise pending
        return result

    def _unusable(self, w: Window, res, page: int, receipts: int, records: int) -> WindowResult | None:
        """Outcomes that end the window without data: AUTH, REDIRECT, TRANSIENT, PERMANENT, errors, unknown."""
        k, uid, d = res.cls.kind, res.attempt_uid, res.cls.detail
        if k == ac.AUTH:
            self._finish(w, "BLOCKED", d or "authentication refused", "HTTP_AUTH", False, uid, page)
            raise StopRun(f"source refused access: {d}")
        if k == ac.REDIRECT:
            self._finish(w, "REVIEW_REQUIRED", f"page {page}: {d}", "HTTP_REDIRECT", False, uid, page)
            raise StopRun(f"source answered with a redirect, which is never followed: {d}")
        if k == ac.TRANSIENT:
            return self._transient(w, res, page, f"page {page}: {d} after {res.attempts_made} attempt(s)",
                                   receipts, records)
        if k == ac.PERMANENT:
            return self._finish(w, "FAILED", f"page {page}: {d}", "HTTP_PERMANENT", False, uid, page)
        if k == ac.API_ERROR:
            return self._finish(w, "REVIEW_REQUIRED", f"page {page}: {d}", "API_ERROR", False, uid, page)
        if k == ac.SCHEMA_ERROR:
            return self._finish(w, "REVIEW_REQUIRED", f"page {page}: {d}", "SCHEMA", False, uid, page)
        if k == ac.UNKNOWN:
            return self._finish(w, "REVIEW_REQUIRED", f"page {page}: {d}", "UNKNOWN_ENVELOPE", False, uid, page)
        if k not in (ac.OK, ac.EMPTY):
            return self._finish(w, "REVIEW_REQUIRED", f"page {page}: unexpected classification {k}", "UNKNOWN_ENVELOPE",
                                False, uid, page)
        return None

    # ----- main
    def run(self, w: Window) -> WindowResult:
        self.client.check_retry_deadline()      # a pending long deadline stops before any state change
        original_status = w.status
        with self.cp.tx() as c:
            self.cp.set_status(c, w.window_id, "IN_PROGRESS", "started", self.run_id,
                               attempt_count=w.attempt_count + 1)
        w.attempt_count += 1
        receipts = self._valid_receipts(w)
        if 0 in receipts and receipts[0]["outcome"] == ac.EMPTY:
            # A page-0 no-data receipt on a window that is not VERIFIED_EMPTY can only come from an older
            # version or a broken checkpoint. It is never read as end-of-pagination: confirm again from scratch.
            with self.cp.tx() as c:
                self.cp.invalidate_page(c, w.window_id, 0, "EMPTY_RECEIPT_WITHOUT_TERMINAL_STATE")
                self.cp.record_error(c, self.run_id, w.window_id, receipts[0]["attempt_uid"], 0,
                                     "EMPTY_RECEIPT_INCONSISTENT", "page-0 no-data receipt on a non-empty window; "
                                     "re-confirming", True)
            receipts = {}
        # every requirement the source ever stated for this window, from the immutable archive (Revision 5)
        cons = self._cons = advertised_constraints(self.cp, self.archive, w.window_id, w.page_size)
        # Revision 6: ledger/archive disagreement or an unreadable advertisement blocks too (fail closed)
        conflict = cons.blocking()
        if conflict:      # contradictory or unverifiable archived evidence: no request can resolve it
            return self._finish(w, "REVIEW_REQUIRED", conflict[1], conflict[0], False,
                                page_count=len(receipts), record_count=0)
        state = PaginationState(w.page_size)
        seen_keys: set[str] = set()
        seen_sigs: dict[str, int] = {}
        seen_bodies: dict[str, int] = {}
        records_total = outside = data_pages = 0
        page = 0
        while True:
            if page in receipts:
                r = receipts[page]
                body = self.archive.read_body(r["body_rel"]) if r["body_rel"] else None
                reparsed = ac.classify(r["http_status"], body)
                records = reparsed.records or []
                outcome = r["outcome"]
                meta = ac.total_metadata(reparsed.body)    # from the archived source response, not the receipt
                body_sha = r["body_sha256"]
            else:
                if page >= self.max_pages:
                    return self._split_or_review(w, f"more than {self.max_pages} pages needed", "PAGE_LIMIT",
                                                 page, records_total)
                res = self._page(w, page, original_status)
                stop = self._unusable(w, res, page, len(receipts), records_total)
                if stop is not None:
                    return stop
                if res.cls.kind == ac.EMPTY and page == 0:
                    return self._confirm_empty(w, res, original_status, cons)
                records, outcome = res.cls.records or [], res.cls.kind
                meta = ac.total_metadata(res.cls.body)
                body_sha = res.archived.body_sha256
                self._receipt(w, page, res, records, outcome)
            # ----- validate this page against everything seen so far in this window
            problem = state.observe(page, meta, len(records), outcome)
            if problem:
                return self._finish(w, "REVIEW_REQUIRED", problem[1], problem[0], False, page=page,
                                    page_count=page + 1, record_count=records_total)
            if page not in receipts:   # a new response: compare it with every archived advertisement (Revision 5)
                cons.add(res.archived.uid, page, body_sha, res.archived.requested_utc, meta)
                conflict = cons.conflict()
                if conflict:
                    return self._finish(w, "REVIEW_REQUIRED", conflict[1], conflict[0], False, res.attempt_uid, page,
                                        page_count=page + 1, record_count=records_total)
            if outcome == ac.EMPTY:            # documented EOF after an exact multiple of size
                end = self._end_problem(state, cons, data_pages, records_total)
                if end:
                    return self._finish(w, "REVIEW_REQUIRED", end[1], end[0], False, page=page,
                                        page_count=page + 1, record_count=records_total)
                return self._complete(w, page, records_total, outside, "ended with no-data page after exact multiple",
                                      data_pages)
            if len(records) > w.page_size:
                return self._finish(w, "REVIEW_REQUIRED", f"page {page} has {len(records)} > size {w.page_size}",
                                    "PAGINATION_OVERSIZE", False, page=page)
            sig = page_signature(records)
            if sig in seen_sigs:
                return self._split_or_review(w, f"page {page} repeats page {seen_sigs[sig]}", "PAGINATION_REPEATED",
                                             page + 1, records_total)
            if body_sha in seen_bodies:
                return self._split_or_review(w, f"page {page} body identical to page {seen_bodies[body_sha]}",
                                             "PAGINATION_REPEATED", page + 1, records_total)
            seen_sigs[sig] = page
            seen_bodies[body_sha] = page
            keys = {identity(r)[0] for r in records}
            dup = len(keys & seen_keys)
            if dup:
                return self._split_or_review(w, f"page {page} repeats {dup} observation key(s) from earlier pages",
                                             "PAGINATION_CROSS_PAGE_DUPLICATES", page + 1, records_total)
            seen_keys |= keys
            records_total += len(records)
            data_pages += 1
            outside += sum(1 for r in records
                           if not (w.api_startdate <= str(r.get("dataTime") or "")[:10] <= w.api_enddate))
            short = len(records) < w.page_size
            if short or state.at_advertised_last_page(page):
                end = self._end_problem(state, cons, data_pages, records_total)
                if end:   # e.g. a short page while totalPages advertises more: never an end
                    return self._finish(w, "REVIEW_REQUIRED", end[1], end[0], False, page=page,
                                        page_count=page + 1, record_count=records_total)
                how = "ended with short page" if short else "ended at the advertised last page"
                return self._complete(w, page, records_total, outside, how, data_pages)
            page += 1

    def _contradicted_empty(self, w: Window, res, cons: AdvertisedConstraints) -> WindowResult | None:
        """A no-data envelope whose own metadata (or an earlier archived response) advertises data."""
        prob = empty_page0_problem(ac.total_metadata(res.cls.body), w.page_size) or cons.end_problem(0, 0)
        if prob is None:
            return None
        return self._finish(w, "REVIEW_REQUIRED", f"page 0: {prob[1]}", prob[0], False, res.attempt_uid, 0)

    def _confirm_empty(self, w: Window, first, original_status: str = "PENDING",
                       cons: AdvertisedConstraints | None = None) -> WindowResult:
        """Repeat page 0 until ``empty_confirm`` EMPTY attempts are archived, then commit receipt + status together.

        Any non-EMPTY confirmation (rate limit, timeout, error, data, unknown) prevents VERIFIED_EMPTY, and
        so does any no-data envelope whose pagination metadata contradicts it (Codex finding 1). A
        contradiction stops before another request is spent.
        """
        cons = cons if cons is not None else AdvertisedConstraints(w.page_size)
        stop = self._contradicted_empty(w, first, cons)
        if stop is not None:
            return stop
        confirms = [first]
        for _ in range(self.empty_confirm - 1):
            res = self._page(w, 0, original_status)
            if res.cls.kind == ac.EMPTY:
                stop = self._contradicted_empty(w, res, cons)
                if stop is not None:
                    return stop
                confirms.append(res)
                continue
            if res.cls.kind == ac.OK:
                return self._finish(w, "REVIEW_REQUIRED", "page 0 returned no data, then data on confirmation",
                                    "EMPTY_INCONSISTENT", False, res.attempt_uid, 0)
            stop = self._unusable(w, res, 0, 0, 0)
            if stop is not None:
                return stop
        uids = [r.attempt_uid for r in confirms]
        if len(set(uids)) != len(uids) or any(r.archived is None for r in confirms):
            return self._finish(w, "REVIEW_REQUIRED", "empty confirmations do not have distinct archived attempts",
                                "EMPTY_INCONSISTENT", False, page=0)
        shapes = {(r.cls.api_status_code, r.cls.api_message) for r in confirms}
        if len(shapes) > 1:
            return self._finish(w, "REVIEW_REQUIRED", f"empty confirmations disagree: {sorted(map(str, shapes))}",
                                "EMPTY_INCONSISTENT", False, page=0)
        gate = self._final_gate(w, 0, 0)
        if gate:
            return self._finish(w, "REVIEW_REQUIRED", f"page 0: {gate[1]}", gate[0], False, page=0)
        evidence = [{"attempt_uid": r.attempt_uid, "body_sha256": r.archived.body_sha256} for r in confirms]
        reason = (f"no-data envelope (statusCode={first.cls.api_status_code}, '{first.cls.api_message}') "
                  f"on {len(confirms)} archived attempt(s): {', '.join(uids)}")
        with self.cp.tx() as c:      # receipt and terminal state together, or neither
            self._receipt(w, 0, first, [], ac.EMPTY, {"empty_confirmations": evidence}, c=c)
            self.cp.set_status(c, w.window_id, "VERIFIED_EMPTY", reason, self.run_id, page_count=1, record_count=0)
        return WindowResult(w.window_id, "VERIFIED_EMPTY", 1, 0, reason)

    def _final_gate(self, w: Window, data_pages: int, records: int):
        """Revision 7: the shared evidence contract, rebuilt from the archive, immediately before a terminal state.

        Everything archived for the window during this execution (including retried responses that never
        became receipts) is re-read, so the executor cannot certify what verify, deep resume or export would
        reject.
        """
        return advertised_constraints(self.cp, self.archive, w.window_id, w.page_size).end_problem(data_pages, records)

    def _complete(self, w: Window, last_page: int, records: int, outside: int, how: str,
                  data_pages: int) -> WindowResult:
        gate = self._final_gate(w, data_pages, records)
        if gate:
            return self._finish(w, "REVIEW_REQUIRED", gate[1], gate[0], False, page=last_page,
                                page_count=last_page + 1, record_count=records)
        note = f"{how}; {last_page + 1} page(s), {records} record(s)"
        if w.open_ended:
            note += "; window includes the execution date, so later readings may still appear"
        return self._finish(w, "VERIFIED_COMPLETE", note, page_count=last_page + 1, record_count=records,
                            records_outside_window=outside)


def _transient_category(res) -> str:
    if res.response.error_kind:
        return f"NETWORK_{res.response.error_kind}"
    if res.cls.api_status_code in ac.APP_RATE_LIMIT and res.response.http_status == 200:
        return f"API_{res.cls.api_status_code}"
    return f"HTTP_{res.response.http_status}"
