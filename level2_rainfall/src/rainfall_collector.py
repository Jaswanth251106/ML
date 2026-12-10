"""Rainfall discovery, planning and window execution.

Discovery (all source-driven, one task per exact payload, resumable):
  1. ``/DataSet/DataSetList``      -> the rainfall ``datasetcode`` (exactly one match, else BLOCKED);
  2. ``/masterState/StateList``    -> statecodes of the queue's states (absent state = no rainfall in source);
  3. ``getDistrictbyState``        -> every rainfall district of each state (source IDs and names kept);
  4. ``AgencyListInAnyCase``       -> every rainfall agency of each district.
Each (state, district name, agency name) request identity becomes one *unit*; districts that share a
name (several source IDs) are requested once and their IDs are kept as aliases. Units get calendar-year
windows from the queue start to its end; later runs append windows for new months only.

Window execution (``run_window``):
- pages 0..n of ``POST /Dataset/RainFall`` at ``page_size``; every page is archived before it is saved;
- end of data: a short page, or the documented no-data envelope after a full page;
- page 0 no-data envelope: CONFIRMED_EMPTY only after ``empty_confirm_attempts`` identical envelopes;
  any error is never empty;
- a repeated page or a row already seen on an earlier page = unstable pagination -> split the window in
  two halves (parent pages kept as evidence, only leaf windows are exported); at the minimum span ->
  REVIEW_REQUIRED;
- more than ``max_pages_per_window`` pages -> split (or REVIEW_REQUIRED at the minimum span);
- transient errors after the client's retries and API errors -> FAILED (retried in later passes up to
  ``max_window_attempts``); undocumented responses -> REVIEW_REQUIRED; 401/403 stops the run.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from typing import Callable

from . import rainfall_checkpoint as ck
from . import rainfall_contract as rc
from .rainfall_client import CallResult, RainfallClient

log = logging.getLogger("rainfall")

QUEUE_FINISHED = "QUEUE_FINISHED"
STOPPED_BY_OPERATOR = "STOPPED_BY_OPERATOR"
STOPPED_SOURCE_UNAVAILABLE = "STOPPED_SOURCE_UNAVAILABLE"
STOPPED_AUTH = "STOPPED_AUTH_REQUIRED"
BLOCKED_CONTRACT = "BLOCKED_SOURCE_CONTRACT"
STOPPED_BUDGET = "STOPPED_REQUEST_LIMIT"


class StopRun(Exception):
    def __init__(self, outcome: str, detail: str) -> None:
        super().__init__(f"{outcome}: {detail}")
        self.outcome, self.detail = outcome, detail


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_")
    return s[:60] or "_"


def year_windows(start: date, end: date) -> list[tuple[str, str]]:
    """Calendar-year aligned windows covering [start, end]."""
    out, cur = [], start
    while cur <= end:
        stop = min(date(cur.year, 12, 31), end)
        out.append((cur.isoformat(), stop.isoformat()))
        cur = stop + timedelta(days=1)
    return out


def month_windows(start: date, end: date, months: int) -> list[tuple[str, str]]:
    """Windows of ``months`` calendar months (12 = calendar years) covering [start, end]."""
    if months >= 12:
        return year_windows(start, end)
    out, cur = [], start
    while cur <= end:
        m = cur.month - 1 + months
        nxt = date(cur.year + m // 12, m % 12 + 1, 1)
        stop = min(nxt - timedelta(days=1), end)
        out.append((cur.isoformat(), stop.isoformat()))
        cur = stop + timedelta(days=1)
    return out


def split_halves(start: str, end: str) -> list[tuple[str, str]] | None:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if (e - s).days < 1:
        return None
    mid = s + timedelta(days=(e - s).days // 2)
    return [(s.isoformat(), mid.isoformat()), ((mid + timedelta(days=1)).isoformat(), e.isoformat())]


class Collector:
    def __init__(self, cfg, queue, cp: ck.Checkpoint, client: RainfallClient, *,
                 sleeper: Callable[[float], None], stop_requested: Callable[[], bool],
                 on_progress: Callable[[dict], None] | None = None) -> None:
        self.cfg, self.queue, self.cp, self.client = cfg, queue, cp, client
        self.sleep, self.stop_requested = sleeper, stop_requested
        self.on_progress = on_progress or (lambda _: None)
        c = cfg.collection
        self.size = int(c["page_size"])
        self.max_pages = int(c["max_pages_per_window"])
        self.min_days = int(c["min_window_days"])
        self.need_empty = int(c["empty_confirm_attempts"])
        self.max_attempts = int(c["max_window_attempts"])
        self.window_months = int(c.get("initial_window_months", 12))
        self.casefold = bool(c.get("casefold_request_dedup", True))
        n = cfg.network
        self.outage_threshold = int(n["outage_consecutive_failures"])
        self.outage_cooldown = float(n["outage_cooldown_sec"])
        self.outage_max = int(n["outage_max_cooldowns"])
        self.consecutive_failures = 0
        self.cooldowns = 0
        self.code: str | None = None
        self.current: dict = {}
        self.downloaded_records = 0

    # ------------------------------------------------------------------ helpers
    def _check_stop(self) -> None:
        if self.stop_requested():
            raise StopRun(STOPPED_BY_OPERATOR, "STOP file found or interrupt requested")

    def _after_call(self, res: CallResult) -> None:
        k = res.cls.kind
        if k == rc.AUTH:
            raise StopRun(STOPPED_AUTH, f"source requires authentication: {res.cls.detail}")
        if k in (rc.OK, rc.EMPTY):
            self.consecutive_failures, self.cooldowns = 0, 0
            return
        if rc.is_retryable(res.cls) or k == rc.API_ERROR:
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.outage_threshold:
                self.cooldowns += 1
                if self.cooldowns > self.outage_max:
                    raise StopRun(STOPPED_SOURCE_UNAVAILABLE,
                                  f"{self.consecutive_failures} consecutive failed requests after "
                                  f"{self.outage_max} cool-downs; last: {res.cls.detail}")
                wait = self.outage_cooldown * 2 ** (self.cooldowns - 1)
                log.warning("source looks unavailable (%d consecutive failures); cooling down %.0f s",
                            self.consecutive_failures, wait)
                self.on_progress({"process_status": f"COOLING_DOWN {wait:.0f}s"})
                self.sleep(wait)
                self.consecutive_failures = 0

    def _call(self, **kw) -> CallResult:
        try:
            res = self.client.call(**kw)
        except RainfallClient.BudgetReached as exc:
            raise StopRun(STOPPED_BUDGET, str(exc)) from exc
        self._after_call(res)
        return res

    # ------------------------------------------------------------------ discovery
    def _task(self, task_id: str, kind: str, path: str, payload: dict, rel_dir: str, *,
              echo: bool = True, **ctx) -> list[dict] | None:
        """Run one discovery task to a terminal state if possible; returns its rows when DONE."""
        t = self.cp.ensure_task(task_id, kind, payload, **ctx)
        while True:
            if t["status"] == ck.T_DONE:
                return json.loads(t["evidence"])["rows"]
            if t["status"] in (ck.T_EMPTY, ck.T_REVIEW):
                return [] if t["status"] == ck.T_EMPTY else None
            if t["status"] == ck.T_FAILED and t["attempts"] >= self.max_attempts:
                return None
            self._check_stop()
            res = self._call(kind=kind, path=path, json_body=payload, rel_dir=rel_dir, task_id=task_id)
            ev = {"raw_path": res.raw_path, "request_id": res.request_id}
            k = res.cls.kind
            if k == rc.OK:
                problems = rc.echo_problems(res.cls.records, self.code) if echo and self.code else []
                if problems:
                    self.cp.update_task(task_id, status=ck.T_REVIEW, error="; ".join(problems),
                                        evidence=json.dumps(ev))
                else:
                    self.cp.update_task(task_id, status=ck.T_DONE, rows=len(res.cls.records),
                                        evidence=json.dumps(dict(ev, rows=res.cls.records)))
            elif k == rc.EMPTY:
                n = t["empty_confirmations"] + 1
                self.cp.update_task(task_id, status=ck.T_EMPTY if n >= self.need_empty else ck.T_PENDING, rows=0,
                                    evidence=json.dumps(dict(ev, rows=[])), empty_confirmation=True)
            elif rc.is_retryable(res.cls) or k == rc.API_ERROR:
                self.cp.update_task(task_id, status=ck.T_FAILED, error=res.cls.detail, evidence=json.dumps(ev))
                return None
            else:
                self.cp.update_task(task_id, status=ck.T_REVIEW, error=f"{k}: {res.cls.detail}",
                                    evidence=json.dumps(ev))
                return None
            t = self.cp.task(task_id)

    def resolve_dataset_code(self) -> str:
        stored = self.cp.get_meta("dataset_code")
        if stored:
            self.code = stored
            return stored
        src = self.cfg.source
        rows = self._task("catalogue", "catalogue", src["catalogue_endpoint"], dict(src.get("catalogue_payload") or {}),
                          "discovery/catalogue", echo=False)
        if not rows:
            raise StopRun(BLOCKED_CONTRACT, "source dataset catalogue unavailable or empty; rainfall datasetcode "
                                            "cannot be established (see data/checkpoints rainfall discovery task "
                                            "'catalogue')")
        try:
            code, row = rc.select_dataset_code(rows, src.get("dataset_description_match", ["rainfall"]),
                                               src.get("dataset_code"))
        except rc.ContractBlocked as exc:
            raise StopRun(BLOCKED_CONTRACT, str(exc)) from exc
        self.cp.set_meta("dataset_code", code)
        self.cp.set_meta("dataset_catalogue_row", json.dumps(row, sort_keys=True, ensure_ascii=False))
        self.code = code
        log.info("rainfall datasetcode %s from source catalogue row %s", code, row)
        return code

    def discover(self) -> None:
        src = self.cfg.source["master_endpoints"]
        code = self.resolve_dataset_code()
        self.on_progress({"process_status": "DISCOVERY"})
        states = self._task(f"states:{code}", "master_states", src["states"], rc.payload_states(code),
                            "discovery/states")
        if states is None:
            raise StopRun(STOPPED_SOURCE_UNAVAILABLE, "rainfall state list could not be obtained")
        by_name = {}
        for r in states:
            name = str(r.get("state", ""))
            by_name.setdefault(name.strip().casefold(), []).append(r)
        missing = []
        for state in self.queue.states:
            hits = by_name.get(state.casefold(), [])
            codes = sorted({str(h.get("statecode")) for h in hits})
            if len(codes) != 1:
                missing.append({"state": state, "reason": "not in rainfall state list" if not codes
                                else f"ambiguous statecodes {codes}"})
                continue
            self._discover_state(state, codes[0])
        self.cp.set_meta("states_not_in_source", json.dumps(missing))

    def _discover_state(self, state: str, statecode: str) -> None:
        src, code = self.cfg.source["master_endpoints"], self.code
        self.current = {"state": state, "district": None, "agency": None, "date": None}
        self.on_progress({"process_status": "DISCOVERY"})
        rows = self._task(f"districts:{code}:{statecode}", "master_districts", src["districts"],
                          rc.payload_districts(code, statecode), f"discovery/districts/{slug(state)}",
                          state=state, statecode=statecode)
        if rows is None:
            return                                    # recorded as unresolved discovery; other states continue
        dists = sorted(((str(r.get("district_id")), str(r.get("districtname", ""))) for r in rows
                        if r.get("district_id") is not None), key=lambda x: (x[1].casefold(), x[0]))
        self.cp.add_districts([(state, statecode, did, name) for did, name in dists], f"districts:{code}:{statecode}")
        unrepresentable = json.loads(self.cp.get_meta("unrepresentable_units") or "[]")
        for did, dname in dists:
            self._check_stop()
            self.current["district"] = dname
            ags = self._task(f"agencies:{code}:{did}", "master_agencies", src["agencies"],
                             rc.payload_agencies(code, did), f"discovery/agencies/{slug(state)}",
                             state=state, statecode=statecode, district_id=did, district_name=dname)
            if not ags:
                continue
            units, windows = [], []
            for a in sorted(ags, key=lambda r: (str(r.get("agencyname", "")), str(r.get("agencyid", "")))):
                aname = str(a.get("agencyname", ""))
                if not dname or dname != dname.strip() or not aname or aname != aname.strip():
                    item = {"state": state, "district_id": did, "district": dname, "agency": aname,
                            "reason": "name empty or padded: cannot be sent verbatim"}
                    if item not in unrepresentable:
                        unrepresentable.append(item)
                    continue
                key = (dname.casefold(), aname.casefold()) if self.casefold else (dname, aname)
                uid = ck.unit_id(state, *key)
                units.append({"unit_id": uid, "state": state, "statecode": statecode, "district_id": did,
                              "district_name": dname, "agency_id": str(a.get("agencyid", "")),
                              "agency_name": aname, "alias_ids": [did]})
                windows += [(uid, s, e) for s, e in self._windows_for(uid)]
            self.cp.add_units_and_windows(units, windows)
        self.cp.set_meta("unrepresentable_units", json.dumps(unrepresentable, ensure_ascii=False))

    def _windows_for(self, uid: str) -> list[tuple[str, str]]:
        start, end = self.queue.start, self.queue.end
        prev = self.cp.unit_max_end(uid)
        if prev:
            start = max(start, date.fromisoformat(prev) + timedelta(days=1))
        return month_windows(start, end, self.window_months) if start <= end else []

    def extend_existing_units(self) -> None:
        """A later run with a later end date adds windows for the new months to every known unit."""
        rows = self.cp.conn.execute("SELECT unit_id FROM units").fetchall()
        add = [(r[0], s, e) for r in rows for s, e in self._windows_for(r[0])]
        if add:
            self.cp.add_units_and_windows([], add)

    # ------------------------------------------------------------------ windows
    def _rel_dir(self, w) -> str:
        return (f"rainfall/{slug(w['state'])}/{slug(w['district_name'])}_{w['district_id']}/"
                f"{slug(w['agency_name'])}/{w['start_date'][:4]}/{w['window_id']}")

    def _seen(self, wid: str, raw_root) -> tuple[set[str], set[str]]:
        """Signatures and row keys of the window's saved pages, rebuilt from the archived bodies (resume)."""
        import gzip
        sigs, keys = set(), set()
        for p in self.cp.pages(wid):
            sigs.add(p["signature"])
            body = gzip.decompress((raw_root / p["raw_path"]).read_bytes())
            for r in rc.decode_strict(body)["data"]:
                keys.add(rc.record_key(r))
        return sigs, keys

    def _split_or_review(self, w, reason: str) -> None:
        halves = split_halves(w["start_date"], w["end_date"])
        span = (date.fromisoformat(w["end_date"]) - date.fromisoformat(w["start_date"])).days + 1
        if halves is None or span <= self.min_days:
            self.cp.set_window(w["window_id"], ck.REVIEW_REQUIRED, f"{reason} at minimum span {span} day(s)")
            return
        kids = self.cp.split(w, halves, reason)
        log.info("window %s split (%s) into %s", w["window_id"], reason, kids)

    def _predicted_rows(self, w) -> float | None:
        """Rows expected in this window: rows per day of the same unit's three latest finished windows before it
        (empty ones included, so a silent period predicts few rows), times this window's span. None: no history."""
        past = self.cp.conn.execute(
            "SELECT records_saved, julianday(end_date)-julianday(start_date)+1 FROM windows WHERE unit_id=? AND "
            "status IN ('COMPLETE','CONFIRMED_EMPTY') AND end_date<? ORDER BY end_date DESC LIMIT 3",
            (w["unit_id"], w["start_date"])).fetchall()
        if not past:
            return None
        span = (date.fromisoformat(w["end_date"]) - date.fromisoformat(w["start_date"])).days + 1
        return sum(r[0] for r in past) / sum(r[1] for r in past) * span

    def _presplit(self, w) -> bool:
        """Split an untouched window expected to need more than one page, before spending requests on it.

        India-WRIS pagination often repeats earlier rows from page 1 on, which forces a split and discards the
        requests already made; single-page windows have not failed. A wrong prediction only changes window
        sizes: an underestimate takes the usual fetch-then-split path."""
        if w["pages_done"] or w["attempts"] or w["empty_confirmations"]:
            return False
        span = (date.fromisoformat(w["end_date"]) - date.fromisoformat(w["start_date"])).days + 1
        if span <= self.min_days or split_halves(w["start_date"], w["end_date"]) is None:
            return False
        rows = self._predicted_rows(w)
        if rows is None or rows <= self.size:
            return False
        self._split_or_review(w, f"predicted about {round(rows)} rows, more than one page "
                                 "(from this unit's earlier windows; not requested)")
        return True

    def run_window(self, w) -> str:
        wid = w["window_id"]
        if self._presplit(w):
            return self.cp.window(wid)["status"]
        self.current = {"state": w["state"], "district": w["district_name"], "agency": w["agency_name"],
                        "date": f"{w['start_date']}..{w['end_date']}"}
        sigs, keys = self._seen(wid, self.client.raw_dir)
        page = w["pages_done"]
        rel_dir = self._rel_dir(w)
        while True:
            self._check_stop()
            if page >= self.max_pages:
                self._split_or_review(self.cp.window(wid), f"more than {self.max_pages} pages")
                return self.cp.window(wid)["status"]
            query = rc.data_params(w["state"], w["district_name"], w["agency_name"], w["start_date"], w["end_date"],
                                   page, self.size, bool(self.cfg.collection.get("download_flag", False)))
            res = self._call(kind="data", path=self.cfg.source["data_endpoint"], query=query, rel_dir=rel_dir,
                             window_id=wid, page=page)
            k = res.cls.kind
            if k == rc.OK:
                recs = res.cls.records
                self.downloaded_records += len(recs)
                problems = rc.record_problems(recs)
                if len(recs) > self.size:
                    problems.append(f"page has {len(recs)} rows > size {self.size}")
                meta = rc.total_metadata(res.cls.body)
                if problems:
                    self.cp.set_window(wid, ck.REVIEW_REQUIRED, f"page {page}: " + "; ".join(problems))
                    return ck.REVIEW_REQUIRED
                sig = rc.page_signature(recs)
                page_keys = [rc.record_key(r) for r in recs]
                if sig in sigs or keys.intersection(page_keys):
                    self._split_or_review(self.cp.window(wid), f"unstable pagination: page {page} repeats earlier rows")
                    return self.cp.window(wid)["status"]
                self.cp.save_page(wid, page, records=len(recs), dups=len(page_keys) - len(set(page_keys)),
                                  signature=sig, sha=res.body_sha256, raw_path=res.raw_path,
                                  request_id=res.request_id, metadata=meta)
                sigs.add(sig)
                keys.update(page_keys)
                total = next((meta[f] for f in rc.TOTAL_RECORD_FIELDS if f in meta), None)
                if len(recs) < self.size:
                    saved = self.cp.window(wid)["records_saved"]
                    if total is not None and total != saved:
                        self.cp.set_window(wid, ck.REVIEW_REQUIRED, f"source total {total} != saved {saved}")
                        return ck.REVIEW_REQUIRED
                    self.cp.set_window(wid, ck.COMPLETE)
                    return ck.COMPLETE
                page += 1
            elif k == rc.EMPTY:
                if page > 0:
                    self.cp.set_window(wid, ck.COMPLETE)          # no-data envelope after an exact multiple
                    return ck.COMPLETE
                n = self.cp.window(wid)["empty_confirmations"] + 1
                done = n >= self.need_empty
                self.cp.set_window(wid, ck.CONFIRMED_EMPTY if done else ck.PENDING,
                                   None if done else f"no-data envelope {n}/{self.need_empty}", empty_confirmation=True)
                if done:
                    return ck.CONFIRMED_EMPTY
            elif rc.is_retryable(res.cls) or k == rc.API_ERROR:
                self.cp.set_window(wid, ck.FAILED, f"page {page}: {k}: {res.cls.detail}", attempt=True)
                return ck.FAILED
            else:
                self.cp.set_window(wid, ck.REVIEW_REQUIRED, f"page {page}: {k}: {res.cls.detail}", attempt=True)
                return ck.REVIEW_REQUIRED

    def collect(self) -> None:
        skip: set[str] = set()
        while True:
            self._check_stop()
            w = self.cp.next_window(self.queue.states, self.max_attempts, skip)
            if w is None:
                return
            status = self.run_window(w)
            if status == ck.FAILED:
                skip.add(w["window_id"])          # at most one attempt per window per pass, never back-to-back
            self.on_progress({"process_status": "COLLECTING"})

    def run(self) -> str:
        self.discover()
        self.extend_existing_units()
        self.collect()
        # a FAILED window whose attempts remain is retried once more (source may have recovered)
        if self.cp.scalar("SELECT COUNT(*) FROM windows WHERE status='FAILED' AND attempts < ?", (self.max_attempts,)):
            self.collect()
        return QUEUE_FINISHED
