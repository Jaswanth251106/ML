"""Shared evidence validator (M2 correction, Codex defect 7).

One set of rules decides whether checkpoint evidence supports a window's status. It is used by:
- ``verify``: read-only, deep;
- ``resume``: a structural check on every start, and a deep check with ``--revalidate``;
- the window executor, before it reuses a page receipt;
- ``audit`` export: only windows that pass deep validation are exported.

Codex found that a receipt pointing at a non-existent attempt passed verification, and that a
missing receipt row was found by ``verify`` but not repaired by resume.

Checks:
1. the receipt's attempt exists;
2. the receipt matches its attempt (window, page, file paths, checksums);
3. the archived files exist;
4. their checksums match;
5. the metadata sidecar parses and agrees with the receipt;
6. the record count, re-parsed from the archived bytes with the same strict contract
   (``api_contract.classify``) used during collection;
7. the response outcome;
8. page order (contiguous, short or no-data last page, full intermediate pages);
9. pagination metadata;
10. that the terminal status matches the evidence.

Revision 4 (Codex re-verification, final evidence-integrity corrections):
- the pagination metadata stored in a receipt must equal the metadata re-read from the archived
  response body (``PAGINATION_META_MISMATCH``); completeness is judged from the archived bodies,
  never from mutable receipt fields alone;
- any page count the source ever advertised for a window in an archived, checksum-verified
  response is a floor that pagination must reach (``PAGINATION_PREVIOUSLY_ADVERTISED``), so a
  requirement survives requeue, resume and re-fetch;
- a page-0 no-data envelope is accepted only when its own metadata advertises no records, no
  pages and page 0 (``empty_page0_problem``);
- every listed empty confirmation is checked against its ledger attempt, its archived body and
  sidecar, its classification and metadata, and the other confirmations (independent files).
  The pre-correction evidence form (no list) is accepted only for receipts written by
  pre-correction code (``LEGACY_EVIDENCE_CODE_PREFIX``).

Revision 5 (Codex re-verification of Revision 4, ADR-0007):
- **Provenance is corroborated, never taken from one mutable field.** ``attempt_provenance``
  classifies an attempt as LEGACY (0.1.x) or MODERN from four independent markers:
  - the run's ``code_version``;
  - the ledger's ``parser_version``;
  - the checksum-verified archived sidecar's ``collector_version``;
  - the sidecar's ``archive_format``.
  Any disagreement is ``PROVENANCE_CONFLICT``. The legacy rules need every marker to say 0.1.x
  (otherwise ``PROVENANCE_UNKNOWN``), and a legacy run may not follow a modern run. Changing
  ``runs.code_version`` alone therefore can never select the legacy rules. Every receipt and every
  confirmation is checked, in verify, audit/export, resume and the executor.
- **Advertised totals are persistent requirements.** ``advertised_constraints`` rebuilds, from
  every archived checksum-verified OK/EMPTY response of a window, every ``totalPages`` and every
  record total the source advertised, with the attempt, page, checksum and time that stated it.
  Contradictory advertisements are ``PAGINATION_ADVERTISED_CONFLICT``. A window completes only when
  its evidenced pages equal the advertised page count (``PAGINATION_PREVIOUSLY_ADVERTISED``) and
  its evidenced records equal the advertised record total
  (``PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED``). Enough pages never substitute for records.

Revision 6 (Codex final independent review, H1 and H2; ADR-0010):
- **The archive, not the ledger, states what the source said.** A response is classified with the HTTP
  status of its checksum-verified sidecar. The window's attempts are the ledger's rows *and* every
  sidecar in the window's archive folder, so deleting or re-pointing a ledger row cannot hide one.
- **Disagreement fails closed.** Ledger and sidecar must agree on identity, window, page, HTTP status,
  body file and checksum; the receipt's status copy must agree too. Otherwise
  ``LEDGER_ARCHIVE_CONFLICT``: completion is blocked (executor, requeue, deep resume, verify, export)
  while the authentic requirement is still read and enforced.
- **An unreadable advertisement is an unknown requirement, never an absent one.** If a response that
  could have carried totals (authenticated HTTP 200, or no authenticated status) has a missing or
  corrupt body, the window is ``ADVERTISED_EVIDENCE_UNVERIFIABLE`` and cannot be certified until an
  evidence-backed resolution. Revision 5 skipped such bodies ("acknowledged loss"), which let an
  11-of-20 re-fetch complete.
"""
from __future__ import annotations

import glob
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from . import api_contract as ac
from .checkpoint import Checkpoint
from .request_planner import window_id as planned_window_id
from .response_archive import ResponseArchive


LEGACY_EVIDENCE_CODE_PREFIX = "level1_groundwater 0.1."   # code that wrote VERIFIED_EMPTY receipts without a list
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
CONFIRMATION_KEYS = frozenset({"attempt_uid", "body_sha256"})

# Revision 5: provenance markers. Each is written independently by the collector that made the attempt.
LEGACY, MODERN, UNKNOWN = "LEGACY", "MODERN", "UNKNOWN"
CODE_VERSION_RE = re.compile(r"^level1_groundwater (\d+)\.(\d+)\.(\d+)(?: \(.*\))?$")
ARCHIVE_FORMAT_ERA = {"aquaviz-gw-raw-1": LEGACY, "aquaviz-gw-raw-2": MODERN}
PARSER_VERSION_RE = re.compile(r"^gw-parser-(\d+)$")
PROVENANCE_CONFLICT, PROVENANCE_UNKNOWN = "PROVENANCE_CONFLICT", "PROVENANCE_UNKNOWN"
LEDGER_ARCHIVE_CONFLICT = "LEDGER_ARCHIVE_CONFLICT"                    # Revision 6
ADVERTISED_EVIDENCE_UNVERIFIABLE = "ADVERTISED_EVIDENCE_UNVERIFIABLE"  # Revision 6
SIDECAR_SUFFIX = ".meta.json"
BODY_SUFFIX = ".body"
NO_WRITER_RUN = ("UNRECORDED",)   # rows rebuilt from a sidecar by a later run: that run is not the writer
# Revision 7 (ADR-0011)
REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE = "REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE"   # an archived 200 may have stated totals
NO_ADVERTISED_REQUIREMENT = "NO_ADVERTISED_REQUIREMENT"
ADVERTISED_REQUIREMENT = "ADVERTISED_REQUIREMENT"
WINDOW_IDENTITY_CONFLICT = "WINDOW_IDENTITY_CONFLICT"     # planned parameters changed after planning
REQUEST_IDENTITY_CONFLICT = "REQUEST_IDENTITY_CONFLICT"   # archived request is not the window's planned request
ARCHIVE_CLAIM_CONFLICT = "ARCHIVE_CLAIM_CONFLICT"         # duplicate, re-pointed or unowned archive files
NO_LEDGER_FILE = ("ARCHIVE_WRITE_FAILED", "UNCERTAIN_NO_SIDECAR")   # meta_rel markers that name no file
TOTAL_KEYS = ("totalPages",) + ac.TOTAL_RECORD_FIELDS
UID_RE = re.compile(r"^\d{8}T\d{6}_[0-9a-f]{12}$")


def page_signature(records: list) -> str:
    canon = json.dumps(records, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- pagination metadata
@dataclass
class PaginationState:
    """Everything the source advertised about pagination in one window, never silently replaced.

    The live India-WRIS API sends no pagination metadata (M2 evidence), so with the live contract
    every check here is a no-op. When metadata is present it is authoritative: a window cannot
    complete while it is contradicted.
    """

    page_size: int
    total_pages: int | None = None
    total_pages_seen_on: int | None = None
    total_records: int | None = None
    total_key: str | None = None
    total_records_seen_on: int | None = None
    observed: list = field(default_factory=list)   # (page, metadata) in order

    def observe(self, page: int, meta: dict, n_records: int, outcome: str) -> tuple[str, str] | None:
        """Record one page's metadata; returns (category, detail) when it contradicts the contract."""
        self.observed.append((page, dict(meta or {})))
        if not meta:
            return None
        idx = {k: meta[k] for k in ac.PAGE_INDEX_FIELDS if k in meta}
        if len(set(idx.values())) > 1:
            return "PAGINATION_PAGE_INDEX", f"page {page}: conflicting page index fields {idx}"
        if idx and next(iter(idx.values())) != page:
            return "PAGINATION_PAGE_INDEX", (f"requested page {page} but the response reports page "
                                             f"{next(iter(idx.values()))} (duplicate or out-of-sequence page)")
        if "size" in meta and meta["size"] != self.page_size:
            return "PAGINATION_METADATA_CONFLICT", f"page {page}: size={meta['size']} but {self.page_size} was requested"
        for k in ("numberOfElements", "count"):
            if k in meta and meta[k] != n_records:
                return "PAGINATION_METADATA_CONFLICT", f"page {page}: {k}={meta[k]} but {n_records} records received"
        tp = meta.get("totalPages")
        if tp is not None:
            if tp < 0:
                return "PAGINATION_METADATA_CONFLICT", f"page {page}: totalPages={tp}"
            if self.total_pages is None:
                self.total_pages, self.total_pages_seen_on = tp, page
            elif tp != self.total_pages:
                return "PAGINATION_METADATA_CONFLICT", (f"page {page} reports totalPages={tp}, page "
                                                       f"{self.total_pages_seen_on} reported {self.total_pages}")
        totals = {k: meta[k] for k in ac.TOTAL_RECORD_FIELDS if k in meta}
        if len(set(totals.values())) > 1:
            return "PAGINATION_METADATA_CONFLICT", f"page {page}: conflicting total fields {totals}"
        if totals:
            key, t = next(iter(totals.items()))
            if self.total_records is None:
                self.total_records, self.total_key, self.total_records_seen_on = t, key, page
            elif t != self.total_records:
                return "PAGINATION_METADATA_CONFLICT", (f"page {page} reports {key}={t}, page "
                                                       f"{self.total_records_seen_on} reported {self.total_records}")
        if self.total_pages is not None and self.total_records is not None:
            expected = math.ceil(self.total_records / self.page_size) if self.total_records else 0
            if expected != self.total_pages:
                return "PAGINATION_METADATA_CONFLICT", (f"totalPages={self.total_pages} contradicts "
                                                       f"{self.total_key}={self.total_records} at size {self.page_size}")
        if self.total_pages is not None and outcome == ac.OK and page >= self.total_pages:
            return "PAGINATION_METADATA_CONFLICT", f"page {page} returned data beyond advertised totalPages={self.total_pages}"
        return None

    def end_problem(self, data_pages: int, records_total: int) -> tuple[str, str] | None:
        """Can pagination end here, after ``data_pages`` pages holding ``records_total`` records?"""
        if self.total_pages is not None and data_pages != self.total_pages:
            return "PAGINATION_PAGES_MISSING", (f"advertised totalPages={self.total_pages} but pagination ended after "
                                                f"{data_pages} data page(s): advertised page(s) not received")
        if self.total_records is not None and records_total != self.total_records:
            return "PAGINATION_TOTAL_MISMATCH", f"{self.total_key}={self.total_records} but {records_total} records received"
        return None

    def at_advertised_last_page(self, page: int) -> bool:
        return self.total_pages is not None and page + 1 == self.total_pages


def empty_page0_problem(meta: dict, page_size: int) -> tuple[str, str] | None:
    """A page-0 no-data envelope must not advertise records, pages or another page (Codex finding 1).

    Absent metadata (the live contract) is consistent. Zero totals, ``totalPages=0``, page 0 and the
    requested size are consistent. Anything else contradicts the no-data claim.
    """
    if not meta:
        return None
    s = PaginationState(page_size)
    prob = s.observe(0, meta, 0, ac.EMPTY) or s.end_problem(0, 0)
    if prob:
        return "EMPTY_METADATA_CONFLICT", (f"EMPTY_METADATA_CONFLICT: page-0 no-data envelope contradicted by its own "
                                           f"pagination metadata {json.dumps(meta, sort_keys=True)}: {prob[1]}")
    return None


def stored_pagination_meta(p) -> dict | None:
    """A receipt's stored pagination fields; None when the stored value is not a JSON object."""
    try:
        m = json.loads(p["pagination_meta_json"] or "{}")
    except (TypeError, ValueError):
        return None
    if not isinstance(m, dict):
        return None
    return {k: v for k, v in m.items() if k in ac.PAGINATION_INT_FIELDS}


@dataclass
class AdvertisedConstraints:
    """Every pagination total the source ever advertised for one window, each with its source attempt.

    Rebuilt from the immutable archive (``advertised_constraints``), never from receipts. Removing,
    editing or invalidating a receipt, a requeue, a restart or a re-fetch without metadata therefore
    cannot erase or lower a requirement. Advertisements are never merged by taking a maximum or
    the latest value: two different values are a conflict that needs an evidence-based resolution
    (REVIEW_REQUIRED), because a source that changed between requests leaves both versions archived.
    With the live contract (no metadata) there are no sources and every check is a no-op.
    """

    page_size: int
    sources: list = field(default_factory=list)   # one dict per archived response that advertised a total
    # Revision 6: archived evidence of this window that cannot be reconciled with the ledger, or that may
    # have advertised totals but can no longer be read. Each one blocks completion (fail closed).
    problems: list = field(default_factory=list)

    def add_problem(self, code: str, attempt_uid: str, detail: str) -> None:
        self.problems.append({"code": code, "attempt_uid": attempt_uid, "detail": detail})

    def integrity_problem(self) -> tuple[str, str] | None:
        """The first (deterministic) evidence-integrity problem, or None."""
        if not self.problems:
            return None
        # Revision 7: a changed plan is reported first (every other judgement depends on the planned identity)
        p = sorted(self.problems, key=lambda x: (x["code"] != WINDOW_IDENTITY_CONFLICT, x["code"],
                                                 x["attempt_uid"] or "", x["detail"]))[0]
        more = f" (+{len(self.problems) - 1} more)" if len(self.problems) > 1 else ""
        return p["code"], f"{p['code']}: attempt {p['attempt_uid']}: {p['detail']}{more}"

    def blocking(self) -> tuple[str, str] | None:
        """What stops this window from completing before any request: integrity first, then conflicts."""
        return self.integrity_problem() or self.conflict()

    def add(self, attempt_uid: str, page, body_sha256: str | None, requested_utc: str | None, meta: dict) -> None:
        tp = meta.get("totalPages")
        totals = {k: meta[k] for k in ac.TOTAL_RECORD_FIELDS if k in meta}
        if tp is None and not totals:
            return
        self.sources.append({"attempt_uid": attempt_uid, "page": page, "body_sha256": body_sha256,
                             "requested_utc": requested_utc, "totalPages": tp, "totals": totals})

    def _values(self, what: str) -> dict:
        out: dict = {}
        for s in self.sources:
            vals = [s["totalPages"]] if what == "pages" else list(s["totals"].values())
            for v in vals:
                if v is not None:
                    out.setdefault(v, []).append(f"{s['attempt_uid']}@p{s['page']}")
        return out

    @property
    def total_pages(self) -> int | None:
        v = self._values("pages")
        return next(iter(v)) if len(v) == 1 else None

    @property
    def total_records(self) -> int | None:
        v = self._values("records")
        return next(iter(v)) if len(v) == 1 else None

    @property
    def binding(self) -> bool:
        """True when any archived response advertised a non-zero page count or record total, or when the
        window's archived evidence cannot be reconciled (an unreadable advertisement may have bound it)."""
        return bool(self.problems) or any(v for v in self._values("pages")) or any(v for v in self._values("records"))

    def conflict(self) -> tuple[str, str] | None:
        pages, records = self._values("pages"), self._values("records")
        code = "PAGINATION_ADVERTISED_CONFLICT"
        if len(pages) > 1:
            return code, (f"{code}: archived responses advertised different totalPages values for this window: "
                          f"{_fmt_values(pages)}; no value is chosen without an evidence-based resolution")
        if len(records) > 1:
            return code, (f"{code}: archived responses advertised different record totals for this window: "
                          f"{_fmt_values(records)}; no value is chosen without an evidence-based resolution")
        if pages and records:
            (tp, tp_src), (tr, tr_src) = next(iter(pages.items())), next(iter(records.items()))
            expected = math.ceil(tr / self.page_size) if tr else 0
            if expected != tp:
                return code, (f"{code}: archived totalPages={tp} ({tp_src[0]}) contradicts an archived record total "
                              f"{tr} ({tr_src[0]}) at size {self.page_size}")
        return None

    def end_problems(self, data_pages: int, records_total: int) -> list[tuple[str, str]]:
        """Every way ending pagination here (``data_pages`` data pages, ``records_total`` records) breaks a requirement."""
        c = self.blocking()
        if c:
            return [c]
        out = []
        tp, tr = self.total_pages, self.total_records
        need_pages = tp if tp is not None else (math.ceil(tr / self.page_size) if tr else (0 if tr == 0 else None))
        if need_pages is not None and data_pages != need_pages:
            src = self._values("pages").get(tp) or self._values("records").get(tr)
            out.append(("PAGINATION_PREVIOUSLY_ADVERTISED",
                        f"PAGINATION_PREVIOUSLY_ADVERTISED: archived response {src[0]} requires {need_pages} data "
                        f"page(s) for this window but {data_pages} data page(s) are evidenced"))
        if tr is not None and records_total != tr:
            key = next(k for s in self.sources for k, v in s["totals"].items() if v == tr)
            src = self._values("records")[tr]
            out.append(("PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED",
                        f"PAGINATION_RECORDS_PREVIOUSLY_ADVERTISED: archived response {src[0]} advertised {key}={tr} "
                        f"records for this window but {records_total} record(s) are evidenced "
                        f"({'shortfall' if records_total < tr else 'excess'} of {abs(tr - records_total)})"))
        return out

    def end_problem(self, data_pages: int, records_total: int) -> tuple[str, str] | None:
        found = self.end_problems(data_pages, records_total)
        return found[0] if found else None

    @property
    def requirement_status(self) -> str:
        """Revision 7: NO_ADVERTISED_REQUIREMENT only when every archived response was read and none stated a
        total. Any unreadable, unrecognised or unreconciled evidence makes the requirement unknown."""
        if self.problems:
            return REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE
        return ADVERTISED_REQUIREMENT if self.sources else NO_ADVERTISED_REQUIREMENT

    def summary(self) -> dict:
        return {"requirement_status": self.requirement_status,
                "total_pages": self.total_pages, "total_records": self.total_records,
                "conflict": (self.conflict() or (None, None))[1], "sources": list(self.sources),
                "evidence_problems": sorted(self.problems, key=lambda x: (x["code"], x["attempt_uid"] or ""))}


def _fmt_values(values: dict) -> str:
    return "; ".join(f"{v} from {', '.join(srcs)}" for v, srcs in sorted(values.items()))


def advertised_constraints(cp: Checkpoint, archive: ResponseArchive, window_id: str,
                           page_size: int) -> AdvertisedConstraints:
    """Requirements from every archived response of this window, plus every reason they cannot be trusted.

    Replaces Revision 4's ``advertised_floor``, which kept only a page count: Codex showed that two
    re-fetched pages of 10 and 1 records then satisfied an archived ``totalRecords=20``.

    Revision 6 (Codex final independent review, findings H1 and H2). The requirement no longer depends
    on any single mutable ledger field:
    - the attempts considered are the ledger's attempts for the window **and** every file archived in
      the window's own archive folders. A ledger row that was deleted or moved to another window cannot
      take its archived advertisement with it;
    - a response is classified with the HTTP status of its **checksum-verified sidecar**, never the
      ledger's copy. Any disagreement between ledger and sidecar is ``LEDGER_ARCHIVE_CONFLICT``;
    - an archived response that may have advertised totals but whose body is missing or fails its
      checksum is ``ADVERTISED_EVIDENCE_UNVERIFIABLE``.

    Revision 7 (Codex review of Revision 6, findings 1 to 4; ADR-0011). This function is the single
    evidence-integrity contract used by the executor (before any request and before completion), requeue
    and resume (the executor rebuilds it), deep resume, verify and export:
    - **assertions are separated from acceptance.** Totals are extracted from every archived body that could
      be an HTTP 200 envelope, whatever its classification (``pagination_assertion``). An envelope the
      contract does not recognise (new top-level field, mistyped pagination field, undecodable bytes that
      name a total field) is ``REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE``: never proof that there is no
      requirement. Readable totals from such envelopes are kept as requirements too;
    - **the window is bound to its planned identity.** The window ID must be reproducible from the window's
      current parameters, including ``page_size`` (``WINDOW_IDENTITY_CONFLICT``), and every archived request
      of the window must be the planned request for its page at that size, in the sidecar and in the
      ledger (``REQUEST_IDENTITY_CONFLICT``). A mutable page size can therefore never turn a full page
      into a short, terminal one;
    - **every archive file of the window has exactly one owner.** Each ledger attempt must reference its
      canonical archive paths, and every file in the window's folders must be one of them. A second copy
      of an attempt (another kind folder), a re-pointed path or an unowned body or sidecar is
      ``ARCHIVE_CLAIM_CONFLICT``. Each path is inventoried; nothing is collapsed by UID.

    Every problem is recorded in ``problems`` and blocks completion (``blocking``) until an evidence-backed
    resolution; totals that can still be read are kept in ``sources`` either way. Nothing is deleted.
    """
    cons = AdvertisedConstraints(page_size)
    w = cp.con.execute("SELECT * FROM windows WHERE window_id=?", (window_id,)).fetchone()
    if w is None:
        cons.add_problem(WINDOW_IDENTITY_CONFLICT, None, f"window {window_id} is not in the plan")
    else:
        prob = window_identity_problem(w)
        if prob:
            cons.add_problem(WINDOW_IDENTITY_CONFLICT, None, prob)
        if w["page_size"] != page_size:
            cons.add_problem(WINDOW_IDENTITY_CONFLICT, None, f"page size {page_size} used by the caller but the "
                             f"window records {w['page_size']}")
    rows, files = _window_attempt_evidence(cp, archive, window_id)
    owned: dict[str, str] = {}
    for uid, a in rows.items():
        canon = {archive.rel(p) for p in archive.paths_for(a["kind"], window_id, uid)}
        for col in ("body_rel", "meta_rel"):
            v = a[col]
            if not v or v in NO_LEDGER_FILE:
                continue
            if v not in canon:
                cons.add_problem(ARCHIVE_CLAIM_CONFLICT, uid, f"ledger {col} {v!r} is not this attempt's own archive "
                                 f"path ({sorted(canon)}): re-pointed or substituted evidence")
            elif v in files:
                owned[v] = uid
    for uid, a in rows.items():
        _reconcile_attempt(cons, archive, a, window_id, w)
    unowned = set(files) - set(owned)
    for rel in sorted(unowned):
        uid, suffix = _file_uid(rel.rsplit("/", 1)[-1])
        if suffix == BODY_SUFFIX and uid not in rows:
            sib = rel[:-len(BODY_SUFFIX)] + SIDECAR_SUFFIX
            side = _read_any_sidecar(archive, sib) if sib in unowned else None
            if side is not None and side.get("attempt_uid") == uid and side.get("body_file") == rel:
                continue   # the body of an unowned sidecar: reported (and read) with that sidecar
        _unowned_file(cons, cp, archive, rel, rows, window_id)
    return cons


def window_identity_problem(w) -> str | None:
    """Revision 7: the window's current parameters must reproduce its planned ID (which hashes the page size)."""
    try:
        start, end = date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_exclusive"])
        wid = planned_window_id(w["dataset_code"], w["state_name"], w["district_name"], w["agency_name"], start, end,
                                w["page_size"])
    except (TypeError, ValueError) as exc:
        return f"window parameters cannot be read ({exc})"
    if wid != w["window_id"]:
        return (f"the window's parameters (state, district, agency, dates, page_size={w['page_size']}) reproduce "
                f"identity {wid}, not the planned {w['window_id']}: a planned request parameter was changed after "
                "planning, so archived pages cannot be judged against it")
    if w["api_startdate"] != w["start_date"] or w["api_enddate"] != (end - timedelta(days=1)).isoformat():
        return (f"request dates {w['api_startdate']}..{w['api_enddate']} are not the planned range "
                f"[{w['start_date']}, {w['end_exclusive']})")
    return None


def expected_query(w, page) -> dict:
    """The planned data request of window ``w`` for ``page`` (``download`` is checked separately)."""
    return ac.data_params(w["state_name"], w["district_name"], w["agency_name"], w["api_startdate"], w["api_enddate"],
                          page, w["page_size"])


def query_problem(q, w, page) -> str | None:
    """Revision 7: an archived request must be exactly the planned request for its window and page."""
    if not isinstance(q, dict):
        return f"archived request query is {type(q).__name__}, not an object"
    if not isinstance(page, int) or isinstance(page, bool):
        return f"page {page!r} is not an integer"
    try:
        exp = expected_query(w, page)
    except (TypeError, ValueError) as exc:
        return f"planned request cannot be rebuilt ({exc})"
    diffs = [f"{k}={q.get(k)!r} (planned {v!r})" for k, v in exp.items() if k != "download" and q.get(k) != v]
    if q.get("download") not in ("true", "false"):
        diffs.append(f"download={q.get('download')!r}")
    diffs += [f"unplanned parameter {k}={q[k]!r}" for k in sorted(set(q) - set(exp))]
    return ("; ".join(diffs)) if diffs else None


def _window_attempt_evidence(cp: Checkpoint, archive: ResponseArchive, window_id: str) -> tuple[dict, dict]:
    """(ledger attempts of the window by uid, in ledger order; every archive file in the window's folders by path).

    The second set comes from the file system (``responses/<kind>/<window_id>/``, the layout
    ``ResponseArchive.store`` writes), so it does not depend on the SQLite ledger. Revision 7: every
    path is kept (Revision 6 kept one sidecar per UID, so a second copy was invisible).
    """
    rows = {r["attempt_uid"]: r for r in cp.con.execute(
        "SELECT * FROM attempts WHERE window_id=? ORDER BY attempt_id", (window_id,)).fetchall()}
    files: dict[str, object] = {}
    base = archive.root / "responses"
    if base.is_dir():
        for p in sorted(base.glob(f"*/{glob.escape(window_id)}/*")):
            if p.is_file() and not p.name.endswith(".tmp"):
                files[archive.rel(p)] = p
    return rows, files


def _file_uid(name: str) -> tuple[str | None, str | None]:
    for suffix in (SIDECAR_SUFFIX, BODY_SUFFIX):
        if name.endswith(suffix):
            return name[:-len(suffix)], suffix
    return None, None


def _unowned_file(cons: AdvertisedConstraints, cp: Checkpoint, archive: ResponseArchive, rel: str, rows: dict,
                  window_id: str) -> None:
    """A file in the window's folders that no ledger attempt of the window owns at its canonical path."""
    uid, suffix = _file_uid(rel.rsplit("/", 1)[-1])
    other = _attempt(cp, uid) if uid else None
    if uid in rows:
        cons.add_problem(ARCHIVE_CLAIM_CONFLICT, uid, f"second archive copy {rel} claims attempt {uid}, which already "
                         "owns its own files: duplicate archive claim, no copy is chosen")
    elif other is not None:
        cons.add_problem(ARCHIVE_CLAIM_CONFLICT, uid, f"archive file {rel} lies in this window's folder but the ledger "
                         f"assigns attempt {uid} to window {other['window_id']!r} page {other['page']}")
    elif suffix == SIDECAR_SUFFIX:
        cons.add_problem(LEDGER_ARCHIVE_CONFLICT, uid, f"response archived in this window's folder ({rel}) but no "
                         "ledger attempt owns it")
    else:
        cons.add_problem(ARCHIVE_CLAIM_CONFLICT, uid, f"archive file {rel} in this window's folder is owned by no "
                         "ledger attempt")
    if suffix != SIDECAR_SUFFIX:
        return
    side = _read_any_sidecar(archive, rel)
    if side is None:
        cons.add_problem(REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE, uid, f"unowned sidecar {rel} cannot be read: what it "
                         "recorded is unknown")
        return
    if side.get("attempt_uid") != uid:
        cons.add_problem(ARCHIVE_CLAIM_CONFLICT, uid, f"sidecar {rel} names attempt {side.get('attempt_uid')!r}, "
                         "not its file name")
    status = side.get("http_status")
    st = _add_if_advertised(cons, archive, uid, side, side.get("body_file"), side.get("body_sha256"), status)
    if st not in ("ADDED", "NONE") and _could_advertise(status):
        cons.add_problem(ADVERTISED_EVIDENCE_UNVERIFIABLE, uid, f"unowned sidecar {rel}: body {st}")


def _read_any_sidecar(archive: ResponseArchive, rel: str) -> dict | None:
    side = read_sidecar(archive, rel)
    return side if isinstance(side, dict) else None


def _could_advertise(http_status) -> bool:
    """Only an HTTP 200 response can carry an envelope; an unknown status might."""
    return http_status is None or http_status == 200


ASSERTED, NO_ASSERTION, UNVERIFIABLE = "ASSERTED", "NONE", "UNVERIFIABLE"


def pagination_assertion(body: bytes | None) -> tuple[str, dict, str]:
    """Revision 7 (Codex finding 1): what pagination the bytes assert, independent of whether the envelope is accepted.

    Returns (ASSERTED | NONE | UNVERIFIABLE, integer pagination fields read, detail):
    - a JSON object holding only the documented envelope fields and integer pagination fields is read
      exactly: ASSERTED when it states a total, NONE otherwise. Its classification does not matter, so an
      undocumented ``statusCode 200`` with ``data: []`` that states ``totalRecords=20`` still binds;
    - a JSON object with any other top-level field, or a mistyped pagination field, is UNVERIFIABLE: the
      source contract changed and the object may express a requirement in a form not understood. Its
      readable integer totals are still returned and kept;
    - bytes that do not decode under the strict contract are UNVERIFIABLE when they name a total field
      (for example two ``totalRecords`` keys), NONE otherwise (nothing legible was stated);
    - non-object JSON states nothing.
    """
    try:
        obj = ac.decode_strict(body)
    except ValueError as exc:
        raw = body or b""
        named = [k for k in TOTAL_KEYS if f'"{k}"'.encode() in raw]
        if named:
            return UNVERIFIABLE, {}, (f"archived body cannot be decoded under the strict contract ({str(exc)[:120]}) "
                                      f"but names pagination field(s) {named}")
        return NO_ASSERTION, {}, ""
    if not isinstance(obj, dict):
        return NO_ASSERTION, {}, ""
    meta = ac.total_metadata(obj)
    unknown = sorted(k for k in obj if k not in ac.ENVELOPE_FIELDS and k not in ac.PAGINATION_INT_FIELDS)
    mistyped = sorted(k for k in obj if k in ac.PAGINATION_INT_FIELDS and k not in meta)
    if unknown or mistyped:
        what = "; ".join(x for x in (f"unrecognised field(s) {unknown}" if unknown else "",
                                     f"non-integer pagination field(s) {mistyped}" if mistyped else "") if x)
        return UNVERIFIABLE, meta, (f"archived envelope is not recognised ({what}): it is not proof that no "
                                    f"requirement was stated; readable totals {meta or 'none'}")
    return (ASSERTED if any(k in meta for k in TOTAL_KEYS) else NO_ASSERTION), meta, ""


def _add_if_advertised(cons: AdvertisedConstraints, archive: ResponseArchive, uid: str, side: dict | None,
                       body_rel, body_sha, http_status) -> str:
    """Add the totals of one archived body. Returns 'ADDED', 'NONE' (nothing advertised) or the file status.

    Revision 7: the totals are read whatever the envelope's classification (``pagination_assertion``); an
    unrecognised envelope records ``REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE``.
    """
    if body_rel is None and body_sha is None:
        return "NONE"
    st = archive.verify(body_rel, body_sha) if isinstance(body_rel, str) and isinstance(body_sha, str) else "MISSING"
    if st != "OK":
        return st
    if not _could_advertise(http_status if isinstance(http_status, int) and not isinstance(http_status, bool)
                            else None):
        return "NONE"           # an authenticated non-200 status carries no envelope
    kind, meta, detail = pagination_assertion(archive.read_body(body_rel))
    if kind == UNVERIFIABLE:
        cons.add_problem(REQUIREMENT_UNKNOWN_OR_UNVERIFIABLE, uid, detail)
    side = side or {}
    before = len(cons.sources)
    cons.add(uid, side.get("page"), body_sha, side.get("requested_utc"), meta)
    return "ADDED" if len(cons.sources) > before else "NONE"


def _reconcile_attempt(cons: AdvertisedConstraints, archive: ResponseArchive, a, window_id: str, w) -> None:
    """Reconcile one ledger attempt with its archived sidecar and body; add its totals; record problems."""
    uid = a["attempt_uid"]
    meta_rel, meta_sha = a["meta_rel"], a["meta_sha256"]
    side = None
    if meta_rel and meta_rel not in NO_LEDGER_FILE and meta_sha:
        if archive.verify(meta_rel, meta_sha) == "OK":
            side = _read_any_sidecar(archive, meta_rel)
    try:
        ledger_query = json.loads(a["query_json"] or "null")
    except (TypeError, ValueError):
        ledger_query = None
    if a["kind"] != "data":
        cons.add_problem(LEDGER_ARCHIVE_CONFLICT, uid, f"attempt of kind {a['kind']!r} recorded against a data window")
    if side is None:
        # No authenticated sidecar: a reserved/uncertain attempt without a response, an archive write that
        # failed, or a damaged/missing sidecar. Its status cannot be authenticated, so the body (if any) is
        # read as a possible advertisement; if it cannot be read either, the requirement is unknown.
        if w is not None and (prob := query_problem(ledger_query, w, a["page"])):
            cons.add_problem(REQUEST_IDENTITY_CONFLICT, uid, f"ledger request is not the planned request for page "
                             f"{a['page']}: {prob}")
        if not a["body_rel"] and not a["body_sha256"]:
            return
        st = _add_if_advertised(cons, archive, uid, {"page": a["page"], "requested_utc": a["requested_utc"]},
                                a["body_rel"], a["body_sha256"], None)
        if st not in ("ADDED", "NONE"):
            cons.add_problem(ADVERTISED_EVIDENCE_UNVERIFIABLE, uid,
                             f"archived body {st} and no verifiable sidecar: the totals this response may have "
                             "advertised can no longer be read")
        return
    # authenticated sidecar: every identity field the ledger holds must agree with it
    expected = {"attempt_uid": uid, "window_id": window_id, "page": a["page"], "http_status": a["http_status"],
                "body_sha256": a["body_sha256"]}
    optional = {"body_file": a["body_rel"], "kind": a["kind"]}
    diffs = [f"{k}: ledger {v!r} != archive {side.get(k)!r}" for k, v in expected.items() if side.get(k) != v]
    diffs += [f"{k}: ledger {v!r} != archive {side.get(k)!r}" for k, v in optional.items()
              if k in side and side.get(k) != v]
    req = side.get("request")
    if isinstance(req, dict):    # Revision 7: the request the archive says was sent, versus the ledger's copy
        diffs += [f"request {k}: ledger {lv!r} != archive {req.get(k)!r}"
                  for k, lv in (("method", a["method"]), ("url", a["url"]), ("query", ledger_query))
                  if req.get(k) != lv]
    if diffs:
        cons.add_problem(LEDGER_ARCHIVE_CONFLICT, uid, "ledger and checksum-verified sidecar disagree ("
                         + "; ".join(diffs) + "); the archived response is authoritative and the window needs review")
    if w is not None:
        q = req.get("query") if isinstance(req, dict) else ledger_query
        prob = query_problem(q, w, side.get("page"))
        if prob:
            cons.add_problem(REQUEST_IDENTITY_CONFLICT, uid, f"archived request is not this window's planned request "
                             f"for page {side.get('page')} at size {w['page_size']}: {prob}")
    status = side.get("http_status")
    st = _add_if_advertised(cons, archive, uid, side, side.get("body_file", a["body_rel"]), side.get("body_sha256"),
                            status)
    if st not in ("ADDED", "NONE") and _could_advertise(status):
        cons.add_problem(ADVERTISED_EVIDENCE_UNVERIFIABLE, uid,
                         f"archived HTTP {status} response body {st}: the totals it may have advertised can no "
                         "longer be read, so the window's requirement is unknown")


# ----------------------------------------------------------------------------- receipts
def _attempt(cp: Checkpoint, uid: str):
    return cp.con.execute("SELECT * FROM attempts WHERE attempt_uid=?", (uid,)).fetchone()


def read_sidecar(archive: ResponseArchive, rel: str) -> dict | None:
    try:
        return json.loads(archive.resolve(rel).read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return None


def receipt_problem(cp: Checkpoint, archive: ResponseArchive, p, *, deep: bool = True) -> str | None:
    """None if the receipt is sound, else a short problem code (MISSING, CHECKSUM_MISMATCH, ATTEMPT_MISSING, ...)."""
    a = _attempt(cp, p["attempt_uid"])
    if a is None:
        return "ATTEMPT_MISSING"
    if a["window_id"] != p["window_id"] or a["page"] != p["page"]:
        return "ATTEMPT_MISMATCH"
    if (a["body_rel"], a["body_sha256"], a["meta_rel"], a["meta_sha256"], a["http_status"]) != (
            p["body_rel"], p["body_sha256"], p["meta_rel"], p["meta_sha256"], p["http_status"]):
        return "ATTEMPT_MISMATCH"   # Revision 6: the HTTP status copies must agree too
    if not deep:
        prov = attempt_provenance(cp, archive, p["attempt_uid"], deep=False)   # ledger markers only
        return prov.code
    for rel, sha in ((p["body_rel"], p["body_sha256"]), (p["meta_rel"], p["meta_sha256"])):
        st = archive.verify(rel, sha)
        if st != "OK":
            return st
    meta = read_sidecar(archive, p["meta_rel"])
    if meta is None:
        return "SIDECAR_UNREADABLE"
    if (meta.get("attempt_uid"), meta.get("body_sha256"), meta.get("window_id"), meta.get("page"),
            meta.get("http_status")) != (p["attempt_uid"], p["body_sha256"], p["window_id"], p["page"], p["http_status"]):
        return "SIDECAR_MISMATCH"   # Revision 6: includes the HTTP status (the ledger copy is mutable)
    body = archive.read_body(p["body_rel"]) if p["body_rel"] else None
    cls = ac.classify(meta.get("http_status"), body)
    if cls.kind != p["outcome"]:
        return "OUTCOME_MISMATCH"
    records = cls.records or []
    if len(records) != p["record_count"]:
        return "RECORD_COUNT_MISMATCH"
    if p["page_signature"] and page_signature(records) != p["page_signature"]:
        return "SIGNATURE_MISMATCH"
    # Codex finding 2: the stored metadata must be exactly what the archived response advertised
    if stored_pagination_meta(p) != ac.total_metadata(cls.body):
        return "PAGINATION_META_MISMATCH"
    # Revision 5: the run, ledger and archived sidecar must agree on who wrote this response
    return attempt_provenance(cp, archive, p["attempt_uid"], deep=True).code


def body_pagination_meta(archive: ResponseArchive, p) -> dict | None:
    """Pagination metadata re-read from the receipt's archived body (None if it cannot be read)."""
    if not p["body_rel"] or archive.verify(p["body_rel"], p["body_sha256"]) != "OK":
        return None
    return ac.total_metadata(ac.classify(p["http_status"], archive.read_body(p["body_rel"])).body)


def confirmation_form(p) -> tuple[str, list | str | None]:
    """('LISTED', entries), ('LEGACY', None) when the receipt has no list at all, or ('MALFORMED', why).

    Only a receipt whose metadata parses as an object *without* the key is the legacy form; an
    unreadable value or a damaged list is MALFORMED and never falls back to the legacy rules.
    """
    try:
        meta = json.loads(p["pagination_meta_json"] or "{}")
    except (TypeError, ValueError):
        return "MALFORMED", "receipt metadata is not valid JSON"
    if not isinstance(meta, dict):
        return "MALFORMED", "receipt metadata is not a JSON object"
    if "empty_confirmations" not in meta:
        return "LEGACY", None
    conf = meta["empty_confirmations"]
    if not isinstance(conf, list):
        return "MALFORMED", "the confirmation list is not a list"
    for i, c in enumerate(conf):
        if not isinstance(c, dict) or set(c) != CONFIRMATION_KEYS:
            return "MALFORMED", f"confirmation entry {i} must hold exactly {sorted(CONFIRMATION_KEYS)}"
        if not isinstance(c["attempt_uid"], str) or not c["attempt_uid"]:
            return "MALFORMED", f"confirmation entry {i}: attempt_uid is not a non-empty string"
        if not isinstance(c["body_sha256"], str) or not SHA256_RE.match(c["body_sha256"]):
            return "MALFORMED", f"confirmation entry {i}: body_sha256 is not a lowercase SHA-256 hex digest"
    return "LISTED", conf


def empty_confirmations(p) -> list | None:
    """The well-formed confirmation list stored with a page-0 no-data receipt (None otherwise)."""
    form, conf = confirmation_form(p)
    return conf if form == "LISTED" else None


# ----------------------------------------------------------------------------- provenance (Revision 5)
def code_version_era(v) -> str:
    """LEGACY for level1_groundwater 0.1.x, MODERN for 0.2 and later, UNKNOWN for anything else."""
    m = CODE_VERSION_RE.match(v) if isinstance(v, str) else None
    if not m:
        return UNKNOWN
    major, minor = int(m[1]), int(m[2])
    return LEGACY if (major, minor) == (0, 1) else MODERN if (major, minor) >= (0, 2) else UNKNOWN


def parser_version_era(v) -> str:
    m = PARSER_VERSION_RE.match(v) if isinstance(v, str) else None
    if not m:
        return UNKNOWN
    return LEGACY if int(m[1]) == 1 else MODERN


@dataclass
class Provenance:
    era: str                      # LEGACY, MODERN or UNKNOWN
    problem: str | None = None    # "PROVENANCE_CONFLICT: ..." or "PROVENANCE_UNKNOWN: ..."
    markers: dict = field(default_factory=dict)

    @property
    def code(self) -> str | None:
        return self.problem.split(":", 1)[0] if self.problem else None


def attempt_provenance(cp: Checkpoint, archive: ResponseArchive, uid: str, *, deep: bool = True) -> Provenance:
    """Which collector generation wrote this attempt, corroborated by independent markers.

    Markers:
    - ``runs.code_version`` of the attempt's run (mutable);
    - ``attempts.parser_version`` (mutable);
    - with ``deep``: ``collector_version`` and ``archive_format`` of the archived sidecar, read only
      after the sidecar's checksum matches the ledger.

    Rules (fail closed):
    - any two known markers that disagree are a PROVENANCE_CONFLICT;
    - so is a run version that differs from the sidecar's writer version;
    - so is a legacy run recorded after a modern run (collector code is never downgraded within a
      checkpoint);
    - LEGACY needs every marker present and agreeing; one missing or unrecognised marker is
      PROVENANCE_UNKNOWN;
    - MODERN evidence with an unrecognised marker is PROVENANCE_UNKNOWN too, because nothing
      legitimate writes one.

    A row rebuilt from an unrecorded sidecar by a later run (``UNRECORDED``) has no writer run, so
    its run and parser markers are not compared.
    """
    a = cp.con.execute("SELECT a.attempt_uid, a.run_id, a.classification, a.parser_version, a.meta_rel, a.meta_sha256, "
                       "r.code_version AS run_code_version, r.run_id AS run_row FROM attempts a "
                       "LEFT JOIN runs r ON r.run_id = a.run_id WHERE a.attempt_uid=?", (uid,)).fetchone()
    if a is None:
        return Provenance(UNKNOWN, f"{PROVENANCE_UNKNOWN}: attempt {uid} does not exist in the ledger")
    markers: dict[str, tuple] = {}
    writer_run = a["classification"] not in NO_WRITER_RUN
    if writer_run:
        markers["run code_version"] = (a["run_code_version"], code_version_era(a["run_code_version"]))
        markers["ledger parser_version"] = (a["parser_version"], parser_version_era(a["parser_version"]))
    if deep:
        st = archive.verify(a["meta_rel"], a["meta_sha256"]) if a["meta_rel"] else "MISSING"
        side = read_sidecar(archive, a["meta_rel"]) if st == "OK" else None
        if side is None or side.get("attempt_uid") != uid:
            why = st if st != "OK" else ("UNREADABLE" if side is None else "identity mismatch")
            return Provenance(UNKNOWN, f"{PROVENANCE_UNKNOWN}: attempt {uid}: archived sidecar {why}; the writer "
                                       "cannot be established", {k: v[0] for k, v in markers.items()})
        markers["sidecar collector_version"] = (side.get("collector_version"),
                                                code_version_era(side.get("collector_version")))
        markers["sidecar archive_format"] = (side.get("archive_format"),
                                             ARCHIVE_FORMAT_ERA.get(side.get("archive_format"), UNKNOWN))
    shown = {k: v[0] for k, v in markers.items()}
    if not markers:   # an UNRECORDED row checked without files: only the archived sidecar can say who wrote it
        return Provenance(UNKNOWN, None, shown)
    eras = {v[1] for v in markers.values() if v[1] != UNKNOWN}
    if len(eras) > 1:
        return Provenance(UNKNOWN, f"{PROVENANCE_CONFLICT}: attempt {uid}: provenance markers disagree "
                                   f"({_fmt_markers(markers)})", shown)
    run_v, side_v = shown.get("run code_version"), shown.get("sidecar collector_version")
    if writer_run and deep and run_v and side_v and run_v != side_v:
        return Provenance(UNKNOWN, f"{PROVENANCE_CONFLICT}: attempt {uid}: run {a['run_id']} records code_version "
                                   f"{run_v!r} but the archived sidecar names writer {side_v!r}", shown)
    if not eras:
        return Provenance(UNKNOWN, f"{PROVENANCE_UNKNOWN}: attempt {uid}: no recognised provenance marker "
                                   f"({_fmt_markers(markers)})", shown)
    era = eras.pop()
    unknown = [k for k, v in markers.items() if v[1] == UNKNOWN]
    if unknown:
        return Provenance(UNKNOWN, f"{PROVENANCE_UNKNOWN}: attempt {uid}: {', '.join(unknown)} missing or "
                                   f"unrecognised for {era} evidence ({_fmt_markers(markers)})", shown)
    if era == LEGACY and writer_run:
        later = cp.con.execute("SELECT run_id, code_version FROM runs WHERE run_id < ? ORDER BY run_id",
                               (a["run_id"],)).fetchall()
        modern_before = [r[0] for r in later if code_version_era(r[1]) == MODERN]
        if modern_before:
            return Provenance(UNKNOWN, f"{PROVENANCE_CONFLICT}: attempt {uid}: legacy run {a['run_id']} is recorded "
                                       f"after modern run(s) {modern_before[:5]}; collector code is never "
                                       "downgraded within a checkpoint", shown)
    return Provenance(era, None, shown)


def _fmt_markers(markers: dict) -> str:
    return ", ".join(f"{k}={v[0]!r}->{v[1]}" for k, v in markers.items())




# ----------------------------------------------------------------------------- windows
@dataclass
class Issue:
    window_id: str | None
    page: int | None
    code: str
    detail: str

    def text(self) -> str:
        where = f"{self.window_id} p{self.page}" if self.page is not None else (self.window_id or "checkpoint")
        return f"{where}: {self.detail}"


def window_issues(cp: Checkpoint, archive: ResponseArchive, w, empty_confirm: int, *, deep: bool = True) -> list[Issue]:
    """Everything wrong with one window's evidence, judged against its status."""
    wid, status = w["window_id"], w["status"]
    out: list[Issue] = []
    pages = cp.con.execute("SELECT * FROM pages WHERE window_id=? AND validation_status='VALID' ORDER BY page",
                           (wid,)).fetchall()
    metas: dict[int, dict] = {}
    for p in pages:
        prob = receipt_problem(cp, archive, p, deep=deep)
        if prob in (PROVENANCE_CONFLICT, PROVENANCE_UNKNOWN):
            out.append(Issue(wid, p["page"], prob,
                             f"receipt {attempt_provenance(cp, archive, p['attempt_uid'], deep=deep).problem}"))
        elif prob:
            out.append(Issue(wid, p["page"], prob, f"receipt {prob}"))
        # completeness is judged from the archived source response whenever it can be read
        m = body_pagination_meta(archive, p) if deep else None
        metas[p["page"]] = m if m is not None else (stored_pagination_meta(p) or {})
    terminal = status in ("VERIFIED_COMPLETE", "VERIFIED_EMPTY", "SPLIT")
    # Revision 7: the window's parameters must reproduce its planned identity (structural, ledger only)
    ident = window_identity_problem(w) if terminal else None
    if ident:
        out.append(Issue(wid, None, WINDOW_IDENTITY_CONFLICT, f"{WINDOW_IDENTITY_CONFLICT}: {ident}"))
    if terminal and not deep and not ident:
        # structural (ledger-only) form of the request binding; the deep form also checks the archived request
        for a in cp.con.execute("SELECT attempt_uid, page, query_json FROM attempts WHERE window_id=? ORDER BY attempt_id",
                                (wid,)).fetchall():
            try:
                q = json.loads(a["query_json"] or "null")
            except (TypeError, ValueError):
                q = None
            prob = query_problem(q, w, a["page"])
            if prob:
                out.append(Issue(wid, None, REQUEST_IDENTITY_CONFLICT, f"{REQUEST_IDENTITY_CONFLICT}: attempt "
                                 f"{a['attempt_uid']}: ledger request is not the planned request: {prob}"))
    cons = advertised_constraints(cp, archive, wid, w["page_size"]) if deep and terminal else None
    if cons is not None:
        # Revision 7: every evidence-integrity problem blocks every terminal state, with its own code
        for p in sorted(cons.problems, key=lambda x: (x["code"], x["attempt_uid"] or "", x["detail"])):
            if p["code"] == WINDOW_IDENTITY_CONFLICT and ident:
                continue
            out.append(Issue(wid, None, p["code"], f"{p['code']}: attempt {p['attempt_uid']}: {p['detail']}"))
    if status == "IN_PROGRESS":
        out.append(Issue(wid, None, "IN_PROGRESS", "window IN_PROGRESS (a run is active or was interrupted)"))
    elif status == "VERIFIED_COMPLETE":
        out += _complete_issues(w, pages, metas)
        if cons is not None and pages:
            data = [p for p in pages if p["outcome"] == ac.OK]
            ends = cons.end_problems(len(data), sum(p["record_count"] for p in data)) if not cons.problems else \
                ([cons.conflict()] if cons.conflict() else [])
            out += [Issue(wid, None, c, d) for c, d in ends]
    elif status == "VERIFIED_EMPTY":
        out += _empty_issues(cp, archive, w, pages, empty_confirm, deep, cons)
    elif status == "SPLIT":
        if cons is not None and cons.binding:
            out.append(Issue(wid, None, "SPLIT_DISCARDS_ADVERTISED_TOTALS",
                             "SPLIT_DISCARDS_ADVERTISED_TOTALS: an archived response advertised totals for this window; "
                             "a split cannot carry them to the child windows, so the window needs review"))
        kids = cp.con.execute("SELECT start_date, end_exclusive FROM windows WHERE parent_window_id=? ORDER BY start_date",
                              (wid,)).fetchall()
        if not kids:
            out.append(Issue(wid, None, "SPLIT_CHILDREN_MISSING", "SPLIT but no child windows exist (range not covered)"))
        elif kids[0][0] != w["start_date"] or kids[-1][1] != w["end_exclusive"] or any(
                a[1] != b[0] for a, b in zip(kids, kids[1:])):
            out.append(Issue(wid, None, "SPLIT_TILING", "SPLIT children do not tile the parent range"))
    return out


def _complete_issues(w, pages, metas: dict | None = None) -> list[Issue]:
    wid = w["window_id"]
    out: list[Issue] = []
    nums = [p["page"] for p in pages]
    if not pages:
        return [Issue(wid, None, "COMPLETE_WITHOUT_EVIDENCE", "VERIFIED_COMPLETE without any valid receipt")]
    if nums != list(range(w["page_count"])):
        out.append(Issue(wid, None, "RECEIPTS_MISSING", f"complete but receipts {nums} != 0..{w['page_count'] - 1}"))
    if pages[0]["outcome"] == ac.EMPTY:
        out.append(Issue(wid, 0, "TERMINAL_STATE", "VERIFIED_COMPLETE but page 0 holds only no-data evidence "
                                                   "(must be VERIFIED_EMPTY with confirmation evidence)"))
        return out
    bad = [p["page"] for p in pages if p["outcome"] not in (ac.OK, ac.EMPTY)]
    if bad:
        out.append(Issue(wid, None, "OUTCOME", f"receipts with outcome other than OK/EMPTY: pages {bad}"))
    empties = [p["page"] for p in pages if p["outcome"] == ac.EMPTY]
    if empties and empties != [nums[-1]]:
        out.append(Issue(wid, None, "PAGE_ORDER", f"no-data receipt(s) {empties} not only at the last page"))
    data = [p for p in pages if p["outcome"] == ac.OK]
    if sum(p["record_count"] for p in data) != w["record_count"]:
        out.append(Issue(wid, None, "RECORD_COUNT", f"record_count {w['record_count']} != sum of receipts"))
    metas = metas if metas is not None else {p["page"]: _meta(p) for p in pages}
    last = pages[-1]
    if not (last["outcome"] == ac.EMPTY or last["record_count"] < w["page_size"]):
        state = _state_from(w, pages, metas)
        if not (state.total_pages is not None and state.at_advertised_last_page(last["page"])):
            out.append(Issue(wid, last["page"], "PAGE_ORDER", "last page is full; pagination end not evidenced"))
    short_inside = [p["page"] for p in data if p is not last and p["record_count"] < w["page_size"]]
    if short_inside:
        out.append(Issue(wid, None, "PAGE_ORDER", f"short page(s) {short_inside} before the last page"))
    state = PaginationState(w["page_size"])
    for p in pages:
        prob = state.observe(p["page"], metas.get(p["page"], {}), p["record_count"], p["outcome"])
        if prob:
            out.append(Issue(wid, p["page"], prob[0], f"{prob[0]}: {prob[1]}"))
            break
    else:
        prob = state.end_problem(len(data), sum(p["record_count"] for p in data))
        if prob:
            out.append(Issue(wid, None, prob[0], f"{prob[0]}: {prob[1]}"))
    return out


def _meta(p) -> dict:
    try:
        m = json.loads(p["pagination_meta_json"] or "{}")
    except ValueError:
        return {}
    return {k: v for k, v in m.items() if k in ac.PAGINATION_INT_FIELDS} if isinstance(m, dict) else {}


def _state_from(w, pages, metas: dict | None = None) -> PaginationState:
    s = PaginationState(w["page_size"])
    for p in pages:
        s.observe(p["page"], (metas or {}).get(p["page"], _meta(p)), p["record_count"], p["outcome"])
    return s


def _empty_issues(cp: Checkpoint, archive: ResponseArchive, w, pages, empty_confirm: int, deep: bool,
                  cons: AdvertisedConstraints | None = None) -> list[Issue]:
    """VERIFIED_EMPTY evidence: one page-0 no-data receipt plus ``empty_confirm`` independent confirmations.

    Codex finding 3: every listed confirmation is checked (identity, ledger attempt, recorded vs
    ledger checksum, archived body and sidecar, page identity, classification, metadata and
    independence), and a missing or damaged list never falls back to the legacy rules.
    """
    wid = w["window_id"]
    if [p["page"] for p in pages] != [0] or pages[0]["outcome"] != ac.EMPTY:
        return [Issue(wid, None, "TERMINAL_STATE", "VERIFIED_EMPTY needs exactly one page-0 no-data receipt")]
    r = pages[0]

    def bad(detail: str, code: str = "EMPTY_CONFIRMATION") -> Issue:
        return Issue(wid, 0, code, detail)

    stored = stored_pagination_meta(r)
    if stored:
        prob = empty_page0_problem(stored, w["page_size"])
        if prob:
            return [bad(prob[1], prob[0])]
    form, conf = confirmation_form(r)
    if form == "MALFORMED":
        return [bad(f"malformed empty confirmation evidence: {conf}")]
    if form == "LEGACY":
        # Revision 5: the legacy rules are selected only by corroborated provenance, never by run metadata alone
        prov = attempt_provenance(cp, archive, r["attempt_uid"], deep=deep)
        if prov.problem:
            return [bad(f"empty confirmation list missing and the receipt's writer cannot be established as "
                        f"pre-correction code: {prov.problem}", prov.code)]
        if prov.era != LEGACY:
            return [bad("empty confirmation list missing from a receipt written by corrected code; the "
                        "pre-correction evidence form is accepted only for evidence whose run, ledger and "
                        f"archived sidecar all identify {LEGACY_EVIDENCE_CODE_PREFIX}x")]
        # Pre-correction evidence form (the M2 sample): the receipt does not list its confirmations, so
        # they are the ledger's page-0 EMPTY attempts for this window. The same checks apply to them.
        rows = cp.con.execute("SELECT attempt_uid, body_sha256 FROM attempts WHERE window_id=? AND page=0 AND "
                              "classification=? ORDER BY attempt_id", (wid, ac.EMPTY)).fetchall()
        if len(rows) < empty_confirm:
            return [bad(f"VERIFIED_EMPTY without {empty_confirm} archived empty envelopes")]
        if r["attempt_uid"] not in {x[0] for x in rows}:
            return [bad("receipt attempt is not one of the page-0 no-data attempts")]
        for x in rows:
            p2 = attempt_provenance(cp, archive, x[0], deep=deep)
            if p2.problem or p2.era != LEGACY:
                return [bad(f"legacy-form confirmation {x[0]} is not corroborated pre-correction evidence: "
                            f"{p2.problem or p2.era}", p2.code or PROVENANCE_CONFLICT)]
        conf = [{"attempt_uid": x[0], "body_sha256": x[1]} for x in rows]
    uids = [c["attempt_uid"] for c in conf]
    if len(set(uids)) != len(uids):
        return [bad("duplicate confirmation attempt identities")]
    if len(uids) < empty_confirm:
        return [bad(f"{len(uids)} confirmation(s) < required {empty_confirm}")]
    if r["attempt_uid"] not in uids:
        return [bad("receipt attempt is not one of its confirmations")]
    out: list[Issue] = []
    own = next(c for c in conf if c["attempt_uid"] == r["attempt_uid"])
    if own["body_sha256"] != r["body_sha256"]:
        out.append(bad(f"confirmation {own['attempt_uid']}: recorded CHECKSUM differs from the receipt's body checksum"))
    shapes, bodies, sidecars = set(), set(), set()
    for c in conf:
        uid = c["attempt_uid"]
        a = _attempt(cp, uid)
        if a is None:
            out.append(bad(f"confirmation {uid}: attempt does not exist in the ledger"))
            continue
        if a["window_id"] != wid or a["page"] != 0 or a["kind"] != "data" or a["classification"] != ac.EMPTY:
            out.append(bad(f"confirmation {uid} is not an archived page-0 EMPTY data attempt of this window"))
            continue
        if not a["body_rel"] or not a["body_sha256"]:
            out.append(bad(f"confirmation {uid}: no archived response body"))
            continue
        if c["body_sha256"] != a["body_sha256"]:
            out.append(bad(f"confirmation {uid}: recorded CHECKSUM {c['body_sha256'][:12]}... does not match the "
                           f"attempt's archived-response checksum {a['body_sha256'][:12]}..."))
        shapes.add((a["api_status_code"], a["api_message"]))
        bodies.add(a["body_rel"])
        sidecars.add(a["meta_rel"])
        if not deep:
            continue
        st = archive.verify(a["body_rel"], a["body_sha256"])
        if st != "OK":
            out.append(bad(f"confirmation {uid} body {st}"))
            continue
        st = archive.verify(a["meta_rel"], a["meta_sha256"])
        side = read_sidecar(archive, a["meta_rel"]) if st == "OK" else None
        if side is None:
            out.append(bad(f"confirmation {uid} sidecar {st if st != 'OK' else 'UNREADABLE'}"))
            continue
        if (side.get("attempt_uid"), side.get("body_sha256"), side.get("window_id"), side.get("page"),
                side.get("http_status")) != (uid, a["body_sha256"], wid, 0, a["http_status"]):
            out.append(bad(f"confirmation {uid} sidecar does not match its attempt "
                           "(identity, checksum, window, page or HTTP status)"))
            continue
        p2 = attempt_provenance(cp, archive, uid, deep=True)
        if p2.problem:
            out.append(bad(f"confirmation {uid}: {p2.problem}", p2.code))
            continue
        cls = ac.classify(side.get("http_status"), archive.read_body(a["body_rel"]))   # authenticated status
        if cls.kind != ac.EMPTY:
            out.append(bad(f"confirmation {uid} no longer parses as the no-data envelope"))
            continue
        prob = empty_page0_problem(ac.total_metadata(cls.body), w["page_size"])
        if prob:
            out.append(bad(f"confirmation {uid}: {prob[1]}", prob[0]))
    if len(bodies) != len(uids) or len(sidecars) != len(uids):
        out.append(bad("confirmations are not independent attempts: two confirmations share an archived file"))
    if len(shapes) > 1:
        out.append(bad(f"confirmations disagree: {sorted(map(str, shapes))}"))
    if deep:
        cons = cons if cons is not None else advertised_constraints(cp, archive, wid, w["page_size"])
        if not cons.problems:   # integrity problems are reported by window_issues with their own codes
            out += [bad(d, c) for c, d in cons.end_problems(0, 0)]
    return out
