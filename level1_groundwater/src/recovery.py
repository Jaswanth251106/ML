"""Crash recovery at every writer start (M2 correction, Codex defects 1, 2 and 3).

Run by ``sample``/``start``/``resume`` and ``discover`` before any new request:

1. ``recover_ledger``: every attempt still RESERVED (the process stopped between reservation and
   outcome) is resolved from evidence:
   - its metadata sidecar exists: the outcome is rebuilt from the archived bytes with the shared
     contract, classification ``RECOVERED_<kind>``, and any ``Retry-After`` it carried is
     re-applied relative to the time the response was received;
   - no sidecar: the request may or may not have reached the source. It becomes ``UNCERTAIN``,
     stays charged, and a conservative cooldown (``network.uncertain_attempt_cooldown_sec``) is
     applied from its reservation time. A response that never reached us cannot have carried a
     deadline we failed to honour, but the source may still be rate limiting us.

   Nothing is ever refunded. Archived sidecars with no ledger row at all (written by the pre-
   correction code) are still added as ``UNRECORDED``.

   Revision 7 (Codex finding 3, ADR-0011): a sidecar is used to finalize a reserved attempt only when it
   describes that exact attempt (``reserved_sidecar_problem``: identity, kind, window, page, request and
   its own body path and checksum); otherwise the attempt becomes UNCERTAIN (still charged) and the
   sidecar is kept and reported. An unreferenced sidecar becomes a ledger row only when it unambiguously
   describes one transmission (``orphan_sidecar_problem``); an ambiguous one is recorded once
   (``ARCHIVE_ORPHAN_REJECTED``), never charged and never deleted. Three cases are kept apart: a new
   transmission (reserved before sending), recovery of an existing reservation, and reconciliation of a
   strictly valid unrecorded sidecar.
2. ``restore_deadlines``: the retry deadline is recomputed from every retryable attempt in the
   ledger that carried a Retry-After, so a lost or damaged ``meta`` value cannot shorten a wait.
3. ``repair_splits``: a SPLIT parent whose children are missing (from the pre-correction code,
   where the split was not atomic) gets its missing children, computed deterministically. A
   parent whose existing children cannot tile it goes to REVIEW_REQUIRED.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from . import api_contract as ac
from .api_client import (DEFAULT_UNCERTAIN_COOLDOWN_SEC, RETRY_BLOCK_CLEARED_THROUGH_KEY, RETRY_NOT_BEFORE_KEY,
                         RETRY_OPERATOR_REVIEW_KEY, FatalLocalError, apply_retry_after, deadline_in_tx)
from .checkpoint import RECOVERED_PREFIX, UNCERTAIN, Checkpoint, Window
from .request_planner import PlanError, split_window
from .response_archive import ResponseArchive, sha256_bytes
from .retry_policy import UNREPRESENTABLE, VALID, interpret_retry_after, parse_deadline, retry_after_from_headers

log = logging.getLogger("groundwater")


def _parse_time(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return parse_deadline(text)
    except ValueError:
        return None


def _received_at(meta: dict, requested_utc: str | None) -> datetime | None:
    got = _parse_time(meta.get("received_utc"))
    if got is not None:
        return got
    sent = _parse_time(meta.get("requested_utc") or requested_utc)
    if sent is None:
        return None
    return sent + timedelta(milliseconds=int(meta.get("elapsed_ms") or 0))


def recover_ledger(cfg, cp: Checkpoint, archive: ResponseArchive, run_id: int | None) -> dict:
    out = {"recovered_from_archive": 0, "uncertain": 0, "unrecorded_sidecars": 0}
    cooldown = float(cfg.network.get("uncertain_attempt_cooldown_sec", DEFAULT_UNCERTAIN_COOLDOWN_SEC))
    for a in cp.unresolved_attempts():
        uid = a["attempt_uid"]
        body_p, meta_p = archive.paths_for(a["kind"], a["window_id"], uid)
        meta_bytes = meta_p.read_bytes() if meta_p.is_file() else None
        meta = None
        if meta_bytes is not None:
            try:
                meta = json.loads(meta_bytes.decode("utf-8"))
            except ValueError:
                meta = None
        body = body_p.read_bytes() if body_p.is_file() else None
        if meta is not None and not isinstance(meta, dict):
            meta = {}
        why = None if meta is None else reserved_sidecar_problem(archive, a, meta, body, body_p)
        if meta is not None and why:
            # Revision 7 (Codex finding 3): a sidecar at this attempt's path that does not describe this exact
            # attempt is never used to finalize it. The attempt stays charged (UNCERTAIN, below); the sidecar is
            # kept and blocks its window as unowned evidence.
            with cp.tx() as c:
                cp.record_error(c, run_id, a["window_id"], uid, a["page"], "ARCHIVE_SIDECAR_REJECTED",
                                f"sidecar {archive.rel(meta_p)} does not describe reserved attempt {uid}: {why}; "
                                "not used for recovery, kept as evidence", False)
            meta = None
        if meta is not None:
            classifier = ac.classify_openapi if a["kind"] == "openapi" else ac.classify
            net_err = None if meta.get("error_kind") is None else f"{meta['error_kind']}: {meta.get('error_detail')}"
            cls = classifier(meta.get("http_status"), body, net_err)
            received = _received_at(meta, a["requested_utc"])
            with cp.tx() as c:
                cp.finalize_attempt(
                    c, uid, elapsed_ms=meta.get("elapsed_ms"), http_status=meta.get("http_status"),
                    error_kind=meta.get("error_kind"), api_status_code=cls.api_status_code, api_message=cls.api_message,
                    classification=RECOVERED_PREFIX + cls.kind,
                    record_count=len(cls.records) if cls.records is not None else None,
                    body_rel=meta.get("body_file"), body_sha256=meta.get("body_sha256"), body_bytes=meta.get("body_bytes"),
                    meta_rel=archive.rel(meta_p), meta_sha256=sha256_bytes(meta_bytes),
                    response_headers_json=json.dumps(meta.get("response_headers") or []))
                cp.record_error(c, run_id, a["window_id"], uid, a["page"], "LEDGER_RECOVERED",
                                f"reserved attempt resolved from {archive.rel(meta_p)} after an interruption "
                                f"(outcome {cls.kind}; no receipt created, the page is requested again if needed)", False)
                if ac.is_retryable(cls) and received is not None:
                    apply_retry_after(cp, c, [tuple(h) for h in meta.get("response_headers") or []],
                                      meta.get("http_status"), received, run_id, a["window_id"], a["page"], uid)
            out["recovered_from_archive"] += 1
            log.warning("attempt %s recovered from its archived sidecar (%s)", uid, cls.kind)
            continue
        reserved = _parse_time(a["requested_utc"])
        body_rel = archive.rel(body_p) if body is not None else None
        with cp.tx() as c:
            cp.finalize_attempt(c, uid, classification=UNCERTAIN, body_rel=body_rel,
                                body_sha256=sha256_bytes(body) if body is not None else None,
                                body_bytes=len(body) if body is not None else None,
                                meta_rel="UNCERTAIN_NO_SIDECAR", meta_sha256="")
            cp.record_error(c, run_id, a["window_id"], uid, a["page"], "UNCERTAIN_ATTEMPT",
                            "reserved attempt has no archived response (interrupted while sending or archiving); "
                            "it may have reached the source, so it stays charged against the budget", False)
            if reserved is not None and cooldown > 0:
                deadline_in_tx(cp, c, reserved + timedelta(seconds=cooldown),
                               f"cooldown after uncertain attempt {uid}", run_id, a["window_id"], a["page"], uid)
        out["uncertain"] += 1
        log.warning("attempt %s is UNCERTAIN (no archived response); charged, cooldown applied", uid)
    out["unrecorded_sidecars"] = reconcile_unrecorded_sidecars(cfg, cp, archive, run_id)
    return out


def reserved_sidecar_problem(archive: ResponseArchive, a, meta: dict, body: bytes | None, body_p) -> str | None:
    """Revision 7: why a sidecar found at a reserved attempt's path cannot finalize that attempt (None if it can).

    The sidecar must name the same attempt, kind, window and page, record the request the ledger reserved,
    and own the attempt's canonical body path with a matching checksum (or record no body at all).
    """
    out = []
    for k, col in (("attempt_uid", "attempt_uid"), ("kind", "kind"), ("window_id", "window_id"), ("page", "page")):
        if meta.get(k) != a[col]:
            out.append(f"{k} {meta.get(k)!r} != reserved {a[col]!r}")
    req = meta.get("request") if isinstance(meta.get("request"), dict) else {}
    try:
        lq = json.loads(a["query_json"] or "null")
    except ValueError:
        lq = None
    lb = None
    try:
        lb = json.loads(a["json_body"]) if a["json_body"] else None
    except ValueError:
        pass
    for k, v in (("method", a["method"]), ("url", a["url"]), ("query", lq or {}), ("json_body", lb)):
        if req.get(k) != v:
            out.append(f"request {k} differs from the reservation")
    if meta.get("body_sha256") is None:
        if meta.get("body_file") is not None:
            out.append("body_file without a checksum")
    else:
        if meta.get("body_file") != archive.rel(body_p):
            out.append(f"body_file {meta.get('body_file')!r} is not this attempt's own body path")
        if body is None or sha256_bytes(body) != meta["body_sha256"]:
            out.append("body missing or checksum mismatch")
    return "; ".join(out) or None


def orphan_sidecar_problem(cfg, cp: Checkpoint, archive: ResponseArchive, meta_path, meta) -> str | None:
    """Revision 7 (Codex finding 3): why an unreferenced sidecar may not become a ledger attempt (None if it may).

    Only a sidecar that unambiguously describes one transmission is promoted:
    - a JSON object whose ``attempt_uid`` is a well-formed reserved UID equal to its file name;
    - stored at exactly ``responses/<kind>/<window_id>/<uid>.meta.json``;
    - the only archive file anywhere with that UID as sidecar;
    - owning its canonical body (checksum verified) and no other attempt's body, or recording no body;
    - for a data attempt: a planned window, an integer page, and exactly that window's planned request.
    Anything else is ambiguous: it is never charged as a confirmed transmission, and it stays on disk where
    verify and the window validator report it.
    """
    from .evidence import UID_RE, query_problem   # local import: evidence imports nothing from recovery
    if not isinstance(meta, dict):
        return "sidecar is not a JSON object"
    uid = meta.get("attempt_uid")
    name_uid = meta_path.name[:-len(".meta.json")]
    if not isinstance(uid, str) or not UID_RE.match(uid):
        return f"attempt_uid {uid!r} is not a reserved attempt identifier"
    if uid != name_uid:
        return f"file name {name_uid!r} does not match attempt_uid {uid!r}"
    kind, wid = meta.get("kind"), meta.get("window_id")
    if not isinstance(kind, str) or not kind or (wid is not None and not isinstance(wid, str)):
        return "kind or window_id missing or malformed"
    body_p, canon_meta = archive.paths_for(kind, wid, uid)
    if canon_meta.resolve() != meta_path.resolve():
        return f"stored at {archive.rel(meta_path)}, not at its own path {archive.rel(canon_meta)}"
    copies = [q for q in (archive.root / "responses").glob(f"*/*/{uid}.meta.json") if q.resolve() != meta_path.resolve()]
    if copies:
        return f"attempt identity {uid} is claimed by {len(copies) + 1} sidecars (duplicate attempt ID)"
    sha = meta.get("body_sha256")
    if sha is None:
        if meta.get("body_file") is not None:
            return "body_file without a checksum"
    else:
        if meta.get("body_file") != archive.rel(body_p):
            return f"body_file {meta.get('body_file')!r} is not the attempt's own body path"
        if archive.verify(meta.get("body_file"), sha) != "OK":
            return "body missing or checksum mismatch"
        if cp.con.execute("SELECT 1 FROM attempts WHERE body_rel=?", (meta.get("body_file"),)).fetchone():
            return "body already owned by another ledger attempt"
    if kind == "data":
        w = cp.con.execute("SELECT * FROM windows WHERE window_id=?", (wid,)).fetchone()
        if w is None:
            return f"window {wid!r} is not in the plan"
        req = meta.get("request") if isinstance(meta.get("request"), dict) else {}
        prob = query_problem(req.get("query"), w, meta.get("page"))
        if prob:
            return f"archived request is not the planned request of window {wid} page {meta.get('page')}: {prob}"
    return None


def reconcile_unrecorded_sidecars(cfg, cp: Checkpoint, archive: ResponseArchive, run_id: int | None) -> int:
    """Ledger rows for archived sidecars that have none (only the pre-correction code could leave these).

    Revision 7: only a sidecar that passes ``orphan_sidecar_problem`` is promoted and charged. An ambiguous one is
    recorded once (``ARCHIVE_ORPHAN_REJECTED``), never charged, never deleted.
    """
    base = archive.root / "responses"
    if not base.exists():
        return 0
    referenced = {r[0] for r in cp.con.execute("SELECT meta_rel FROM attempts")}
    known_uids = {r[0] for r in cp.con.execute("SELECT attempt_uid FROM attempts")}
    rejected = {r[0] for r in cp.con.execute("SELECT detail FROM errors WHERE category='ARCHIVE_ORPHAN_REJECTED'")}
    added = 0
    for meta_path in sorted(base.rglob("*.meta.json")):
        rel = meta_path.relative_to(archive.root).as_posix()
        if rel in referenced:
            continue
        data = meta_path.read_bytes()
        try:
            meta = json.loads(data.decode("utf-8"))
        except ValueError as exc:
            raise FatalLocalError(f"unreadable unreferenced archive metadata {rel}: {exc}") from exc
        if isinstance(meta, dict) and meta.get("attempt_uid") in known_uids:
            continue   # names a ledger row (e.g. ARCHIVE_WRITE_FAILED, or a copy): never a second send
        why = orphan_sidecar_problem(cfg, cp, archive, meta_path, meta)
        if why:
            detail = f"{rel}: unreferenced sidecar not added to the ledger and not charged: {why}"[:1900]
            if detail not in rejected:
                with cp.tx() as c:
                    cp.record_error(c, run_id, meta.get("window_id") if isinstance(meta, dict) else None, None,
                                    meta.get("page") if isinstance(meta, dict) else None, "ARCHIVE_ORPHAN_REJECTED",
                                    detail, False)
                rejected.add(detail)
                log.warning("unreferenced sidecar %s rejected: %s", rel, why)
            continue
        req = meta.get("request") or {}
        with cp.tx() as c:
            cp.record_attempt(
                c, attempt_uid=meta["attempt_uid"], run_id=run_id, source_id=cfg.raw["dataset_id"],
                kind=meta.get("kind") or "unknown", window_id=meta.get("window_id"), page=meta.get("page"),
                method=req.get("method") or "", url=req.get("url") or "",
                query_json=json.dumps(req.get("query") or {}, sort_keys=True),
                json_body=None if req.get("json_body") is None else json.dumps(req["json_body"], sort_keys=True),
                requested_utc=meta.get("requested_utc") or "", elapsed_ms=meta.get("elapsed_ms"),
                http_status=meta.get("http_status"), error_kind=meta.get("error_kind"), api_status_code=None,
                api_message=None, classification="UNRECORDED", record_count=None, body_rel=meta.get("body_file"),
                body_sha256=meta.get("body_sha256"), body_bytes=meta.get("body_bytes"), meta_rel=rel,
                meta_sha256=sha256_bytes(data), response_headers_json=json.dumps(meta.get("response_headers") or []),
                parser_version=None)
            cp.record_error(c, run_id, meta.get("window_id"), meta["attempt_uid"], meta.get("page"), "LEDGER_RECONCILED",
                            f"attempt archived at {meta.get('requested_utc')} had no ledger row; added from {rel} "
                            "and counted against the budget", False)
        added += 1
        log.warning("ledger row rebuilt from %s", rel)
    return added


def restore_deadlines(cp: Checkpoint, archive: ResponseArchive, run_id: int | None, now: datetime) -> int:
    """Re-apply Retry-After from retryable attempts in the ledger; the stored deadline only ever grows.

    Each delay is measured from the time the response was received (archived ``received_utc``;
    older sidecars: send time + elapsed). Only a deadline that is still in the future and later
    than the stored one is written, so a normal restart changes nothing.
    """
    cleared_through = int(cp.meta(RETRY_BLOCK_CLEARED_THROUGH_KEY) or 0)
    stored = _parse_time(cp.meta(RETRY_NOT_BEFORE_KEY))
    rows = cp.con.execute(
        "SELECT attempt_id, attempt_uid, window_id, page, http_status, requested_utc, elapsed_ms, classification, "
        "meta_rel, response_headers_json FROM attempts WHERE response_headers_json LIKE '%etry-%fter%' "
        "ORDER BY attempt_id").fetchall()
    n = 0
    for r in rows:
        if r["classification"].removeprefix(RECOVERED_PREFIX) not in (ac.TRANSIENT, ac.SCHEMA_ERROR):
            continue
        meta = {}
        if r["meta_rel"] and archive.resolve(r["meta_rel"]).is_file():
            try:
                meta = json.loads(archive.resolve(r["meta_rel"]).read_bytes().decode("utf-8"))
            except ValueError:
                meta = {}
        received = _received_at({"received_utc": meta.get("received_utc"), "elapsed_ms": r["elapsed_ms"]},
                                r["requested_utc"])
        if received is None:
            continue
        headers = [tuple(h) for h in json.loads(r["response_headers_json"] or "[]")]
        ra = interpret_retry_after(retry_after_from_headers(headers), received)
        if ra.status == UNREPRESENTABLE and r["attempt_id"] > cleared_through and not cp.meta(RETRY_OPERATOR_REVIEW_KEY):
            with cp.tx() as c:
                apply_retry_after(cp, c, headers, r["http_status"], received, run_id, r["window_id"], r["page"],
                                  r["attempt_uid"])
            n += 1
        elif ra.status == VALID and ra.not_before > now and (stored is None or ra.not_before > stored):
            with cp.tx() as c:
                deadline_in_tx(cp, c, ra.not_before, f"restored from attempt {r['attempt_uid']}: HTTP "
                                                     f"{r['http_status']} Retry-After: {ra.raw}", run_id, r["window_id"],
                               r["page"], r["attempt_uid"])
            stored = ra.not_before
            n += 1
    return n


def repair_splits(cp: Checkpoint, run_id: int | None, today: date, min_days: int) -> dict:
    """Give stranded SPLIT parents their missing children; send unrepairable ones to REVIEW_REQUIRED."""
    out = {"repaired": 0, "review": 0}
    fields = Window.__dataclass_fields__
    for parent in cp.con.execute("SELECT * FROM windows WHERE status='SPLIT' ORDER BY depth, start_date").fetchall():
        kids = cp.children_of(parent["window_id"])
        if kids and _tiles(parent, kids):
            continue
        w = Window(**{k: parent[k] for k in fields})
        try:
            expected = split_window(w, min_days, today) or []
        except PlanError:
            expected = []
        have = {k["window_id"] for k in kids}
        missing = [e for e in expected if e.window_id not in have]
        if expected and have <= {e.window_id for e in expected} and missing:
            with cp.tx() as c:
                cp.insert_windows(c, missing, run_id, reason=f"child of {w.window_id} (repaired after an interrupted split)")
                cp.record_error(c, run_id, w.window_id, None, None, "SPLIT_REPAIRED",
                                f"SPLIT parent had {len(kids)} of {len(expected)} child window(s); missing "
                                f"{[m.window_id for m in missing]} inserted", True)
            out["repaired"] += 1
            log.warning("stranded SPLIT parent %s repaired (%d child window(s) inserted)", w.window_id, len(missing))
            continue
        with cp.tx() as c:
            cp.record_error(c, run_id, w.window_id, None, None, "SPLIT_INCONSISTENT",
                            f"children {sorted(have)} cannot be repaired to tile the parent range", False)
            cp.set_status(c, w.window_id, "REVIEW_REQUIRED", "split children do not tile the parent range", run_id,
                          last_error_category="SPLIT_INCONSISTENT")
        out["review"] += 1
    return out


def _tiles(parent, kids) -> bool:
    kids = sorted(kids, key=lambda k: k["start_date"])
    return (kids[0]["start_date"] == parent["start_date"] and kids[-1]["end_exclusive"] == parent["end_exclusive"]
            and all(a["end_exclusive"] == b["start_date"] for a, b in zip(kids, kids[1:])))
