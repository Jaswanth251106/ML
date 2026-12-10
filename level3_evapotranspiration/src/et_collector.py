"""ET discovery, window-span calibration, planning and window execution.

Discovery (source-driven, resumable, one task per exact payload):
  1. ``/DataSet/DataSetList``  -> the ET ``datasetcode`` (exactly one exact match, else BLOCKED; other
     ET-like catalogue rows are recorded as distinct products and reported, never merged);
  2. ``StateList`` -> statecodes; 3. ``getDistrictbyState`` -> ET districts; 4. ``AgencyListInAnyCase`` ->
     ET agencies/products per district. A unit = one (state, district name, agency) request identity.

Calibration (once, recorded in the checkpoint): the legacy archive shows Chennai / NRSC VIC MODEL values for
2024-02-02 (0.13) and 2024-02-03 (0.16). The first data step requests the calendar year 2024 for that unit;
if both values come back, calendar-year windows are verified (one district-year is ~366 rows, one page).
Otherwise the legacy-verified 31-day span is tried and calendar-month windows are used. If neither returns
the known values the run stops (BLOCKED_SOURCE_CONTRACT). If the calibration unit is not in the discovered
registry, calendar-month windows (the legacy-verified span) are used.

Window execution:
- pages of ``size=1000``; a short page ends the window; a no-data answer after a full page ends it too;
- rows are checked (date and dataValue present, requested state) and counted as in-window, end+1 (the
  archived source behaviour) or other out-of-window; nothing is edited; only in-window rows are exported;
- a no-data answer at page 0 on a window longer than the verified short span is **not** taken as empty:
  the window is split into calendar months (a long-window refusal must not hide months with data);
- at page 0 on a short window it becomes CONFIRMED_EMPTY only after ``empty_confirm_attempts`` identical
  answers (same kind and message); different answers -> REVIEW_REQUIRED; errors are never empty;
- repeated pages/rows (unstable pagination) or too many pages -> split in halves (REVIEW_REQUIRED at the
  minimum span); transient/API errors -> FAILED (retried in later passes); undocumented -> REVIEW_REQUIRED.
"""
from __future__ import annotations

import csv
import gzip
import json
import logging
import re
from datetime import date, timedelta
from typing import Callable

from . import et_checkpoint as ck
from . import et_contract as ec
from .et_client import CallResult, EtClient

log = logging.getLogger("et")

QUEUE_FINISHED = "QUEUE_FINISHED"
STOPPED_BY_OPERATOR = "STOPPED_BY_OPERATOR"
STOPPED_SOURCE_UNAVAILABLE = "STOPPED_SOURCE_UNAVAILABLE"
STOPPED_AUTH = "STOPPED_AUTH_REQUIRED"
BLOCKED_CONTRACT = "BLOCKED_SOURCE_CONTRACT"
STOPPED_BUDGET = "STOPPED_REQUEST_LIMIT"
POLICY_YEAR, POLICY_MONTH = "calendar_year", "calendar_month"


class StopRun(Exception):
    def __init__(self, outcome: str, detail: str) -> None:
        super().__init__(f"{outcome}: {detail}")
        self.outcome, self.detail = outcome, detail


def slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(text)).strip("_")
    return s[:60] or "_"


def month_windows(start: date, end: date, months: int) -> list[tuple[str, str]]:
    """Calendar-aligned windows of ``months`` months (12 = calendar years) covering [start, end]."""
    out, cur = [], start
    while cur <= end:
        if months >= 12:
            stop = min(date(cur.year, 12, 31), end)
        else:
            m = cur.month - 1 + months
            stop = min(date(cur.year + m // 12, m % 12 + 1, 1) - timedelta(days=1), end)
        out.append((cur.isoformat(), stop.isoformat()))
        cur = stop + timedelta(days=1)
    return out


def split_halves(start: str, end: str) -> list[tuple[str, str]] | None:
    s, e = date.fromisoformat(start), date.fromisoformat(end)
    if (e - s).days < 1:
        return None
    mid = s + timedelta(days=(e - s).days // 2)
    return [(s.isoformat(), mid.isoformat()), ((mid + timedelta(days=1)).isoformat(), e.isoformat())]


def span_days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


PROBE_META = "endpoint_identity_probe"


def evaluate_probe(kind: str, records: list[dict], cal: dict, *, http_status=None, raw_path=None, url=None) -> dict:
    """Judge the single contract-probe answer against the archived Chennai evidence. Nothing is assumed about the
    unit or about actual versus reference ET: both are only reported as supplied or not supplied."""
    recs = [r for r in records or [] if isinstance(r, dict)]
    fields = sorted({k for r in recs for k in r})
    states = sorted({str(r.get("stateName")) for r in recs})
    dists = sorted({str(r.get("districtName")) for r in recs})
    seen = {kd: [r.get("dataValue") for r in recs if ec.row_date(r) == kd] for kd, _v in cal["known_values"]}
    checks = {
        "answer_ok": kind == ec.OK,
        "rows_returned": len(recs) > 0,
        "rows_only_requested_state": bool(recs) and states == [cal["state"]],
        "rows_only_requested_district": bool(recs) and [d.casefold() for d in dists] == [cal["district"].casefold()],
        "archived_values_reproduced": bool(recs) and known_values_present(recs, cal["known_values"]),
    }
    return {"verdict": "VERIFIED" if all(checks.values()) else "NOT_VERIFIED", "checks": checks,
            "classification": kind, "http_status": http_status, "raw_path": raw_path, "url": url,
            "request": {"state": cal["state"], "district": cal["district"], "agency": cal["agency"],
                        "window": cal["short_window"]},
            "rows": len(recs), "row_fields": fields, "states_in_rows": states, "districts_in_rows": dists,
            "archived_known_values": cal["known_values"], "values_returned_for_known_dates": seen,
            "datasetcode_in_rows": sorted({str(r.get("datasetcode")) for r in recs if "datasetcode" in r}),
            "unit": "NOT SUPPLIED by the source" if not any("unit" in f.casefold() for f in fields)
                    else "a unit-like field is present: see row_fields (not interpreted)",
            "actual_or_reference_et": "UNVERIFIED (the source does not say)"}


def known_values_present(rows: list[dict], known: list) -> bool:
    pairs = {(ec.row_date(r), r.get("dataValue")) for r in rows}
    return all(any(d == kd and isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v - kv) < 1e-9
                   for d, v in pairs) for kd, kv in known)


class Collector:
    def __init__(self, cfg, queue, cp: ck.Checkpoint, client: EtClient, *,
                 sleeper: Callable[[float], None], stop_requested: Callable[[], bool],
                 on_progress: Callable[[dict], None] | None = None) -> None:
        self.cfg, self.queue, self.cp, self.client = cfg, queue, cp, client
        self.sleep, self.stop_requested = sleeper, stop_requested
        self.on_progress = on_progress or (lambda _: None)
        c = cfg.collection
        self.size = int(c["page_size"])
        self.max_pages = int(c["max_pages_per_window"])
        self.min_days = int(c["min_window_days"])
        self.short_days = int(c["verified_short_window_days"])
        self.need_empty = int(c["empty_confirm_attempts"])
        self.max_attempts = int(c["max_window_attempts"])
        self.casefold = bool(c.get("casefold_request_dedup", True))
        n = cfg.network
        self.outage_threshold = int(n["outage_consecutive_failures"])
        self.outage_cooldown = float(n["outage_cooldown_sec"])
        self.outage_max = int(n["outage_max_cooldowns"])
        self.consecutive_failures = 0
        self.cooldowns = 0
        self.code: str | None = None
        self.current: dict = {}

    # ------------------------------------------------------------------ helpers
    def _check_stop(self) -> None:
        if self.stop_requested():
            raise StopRun(STOPPED_BY_OPERATOR, "STOP file found or interrupt requested")

    def _after_call(self, res: CallResult) -> None:
        k = res.cls.kind
        if k == ec.AUTH:
            raise StopRun(STOPPED_AUTH, f"source requires authentication: {res.cls.detail}")
        if k == ec.OK or k in ec.NO_DATA_KINDS:
            self.consecutive_failures, self.cooldowns = 0, 0
            return
        if ec.is_retryable(res.cls) or k == ec.API_ERROR:
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.outage_threshold:
                self.cooldowns += 1
                if self.cooldowns > self.outage_max:
                    raise StopRun(STOPPED_SOURCE_UNAVAILABLE,
                                  f"{self.consecutive_failures} consecutive failed requests after {self.outage_max} "
                                  f"cool-downs; last: {res.cls.detail}")
                wait = self.outage_cooldown * 2 ** (self.cooldowns - 1)
                log.warning("source looks unavailable; cooling down %.0f s", wait)
                self.on_progress({"process_status": f"COOLING_DOWN {wait:.0f}s"})
                self.sleep(wait)
                self.consecutive_failures = 0

    def _call(self, **kw) -> CallResult:
        try:
            res = self.client.call(**kw)
        except EtClient.BudgetReached as exc:
            raise StopRun(STOPPED_BUDGET, str(exc)) from exc
        self._after_call(res)
        return res

    # ------------------------------------------------------------------ discovery
    def _task(self, task_id: str, kind: str, path: str, payload: dict, rel_dir: str, *,
              echo: bool = True, **ctx) -> list[dict] | None:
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
            if k == ec.OK:
                problems = ec.echo_problems(res.cls.records, self.code) if echo and self.code else []
                if problems:
                    self.cp.update_task(task_id, status=ck.T_REVIEW, error="; ".join(problems), evidence=json.dumps(ev))
                else:
                    self.cp.update_task(task_id, status=ck.T_DONE, rows=len(res.cls.records),
                                        evidence=json.dumps(dict(ev, rows=res.cls.records)))
            elif k in ec.NO_DATA_KINDS:
                n = t["empty_confirmations"] + 1
                self.cp.update_task(task_id, status=ck.T_EMPTY if n >= self.need_empty else ck.T_PENDING, rows=0,
                                    evidence=json.dumps(dict(ev, rows=[], no_data_kind=k)), empty_confirmation=True)
            elif ec.is_retryable(res.cls) or k == ec.API_ERROR:
                self.cp.update_task(task_id, status=ck.T_FAILED, error=res.cls.detail, evidence=json.dumps(ev))
                return None
            else:
                self.cp.update_task(task_id, status=ck.T_REVIEW, error=f"{k}: {res.cls.detail}", evidence=json.dumps(ev))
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
            raise StopRun(BLOCKED_CONTRACT, "source dataset catalogue unavailable or empty; the ET datasetcode cannot "
                                            "be established (discovery task 'catalogue')")
        try:
            code, row, others = ec.select_dataset_code(rows, src.get("dataset_description_match", []),
                                                       src.get("dataset_code"))
        except ec.NoCatalogueCode as exc:
            # Recorded as a fact (from the stored catalogue rows: no new request). The data endpoint has its own
            # documented identity, but discovery (state/district/agency lists) is keyed by a datasetcode.
            self.cp.set_meta("catalogue_status", json.dumps(
                {"et_dataset_code": None, "status": "NOT_LISTED", "evidence": "discovery task 'catalogue'",
                 "detail": str(exc)[:2500]}, ensure_ascii=False))
            ident = src.get("endpoint_identity")
            if not ident:
                raise StopRun(BLOCKED_CONTRACT, str(exc)) from exc
            probe = json.loads(self.cp.get_meta(PROBE_META) or "null") or {}
            pv = probe.get("verdict")
            ep = (f"VERIFIED live by the contract probe (evidence {probe.get('raw_path')})" if pv == "VERIFIED"
                  else f"live contract probe {pv}: {probe.get('checks')}" if pv
                  else "not yet probed live (collect_et.py --contract-probe)")
            raise StopRun(BLOCKED_CONTRACT,
                          f"ET has no dataset code in the India-WRIS catalogue (status NOT_LISTED; no other "
                          f"dataset's code is substituted). Data endpoint identity: {ident['operation_id']} "
                          f"POST '{ident['path']}', documented without a dataset code ({ident['evidence']}); {ep}. "
                          f"REMAINING BLOCKER: discovery needs the ET district and agency lists, and the master "
                          f"lists the collector uses are keyed by datasetcode; no verified source enumerates ET "
                          f"districts/agencies for {', '.join(self.queue.states)} ({ident['discovery_evidence']}). "
                          f"An operator decision on the district/agency source is required.") from exc
        except ec.ContractBlocked as exc:
            raise StopRun(BLOCKED_CONTRACT, str(exc)) from exc
        self.cp.set_meta("dataset_code", code)
        self.cp.set_meta("dataset_catalogue_row", json.dumps(row, sort_keys=True, ensure_ascii=False))
        self.cp.set_meta("other_et_catalogue_rows", json.dumps(others, sort_keys=True, ensure_ascii=False))
        self.code = code
        log.info("ET datasetcode %s (catalogue row %s); other ET-like rows not collected: %s", code, row, others)
        return code

    def _registry_path(self):
        rel = self.cfg.source.get("verified_registry_path", "data/processed/evapotranspiration/et_source_registry.csv")
        return self.cfg.root / rel

    def _discover_from_registry(self, add_states: set[str] | None = None) -> None:
        reg_path = self._registry_path()
        with reg_path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        wanted_states = set(self.queue.states)
        seen_keys: dict[tuple[str, str, str], dict] = {}
        unresolved = []
        for r in rows:
            st = (r.get("state") or "").strip()
            if st not in wanted_states:
                continue
            if (r.get("may_proceed") or "").strip().lower() != "true":
                unresolved.append({
                    "state": st,
                    "district_name": r.get("district_name", ""),
                    "validation_status": r.get("validation_status", ""),
                    "reason": r.get("unresolved_reason", ""),
                })
                continue
            dname = (r.get("source_district_name") or r.get("district_name") or "").strip()
            aname = (r.get("agency") or "").strip()
            if not dname or not aname:
                continue
            key = (st, dname.casefold(), aname.casefold()) if self.casefold else (st, dname, aname)
            prev = seen_keys.get(key)
            if prev is None or (not prev.get("district_source_id") and r.get("district_source_id")):
                seen_keys[key] = {**r, "_dname": dname, "_aname": aname}

        by_state: dict[str, list[tuple[str, str, str, str]]] = {}
        units = []
        for key, r in sorted(seen_keys.items()):
            st, dname, aname = r["state"].strip(), r["_dname"], r["_aname"]
            sc = (r.get("state_id") or slug(st)).strip()
            did = (r.get("district_source_id") or "").strip()
            if not did:
                lgd = (r.get("lgd_district_code") or "").strip()
                did = f"lgd:{lgd}" if lgd else f"name:{slug(dname)}"
            by_state.setdefault(st, []).append((st, sc, did, dname))
            ukey = (dname.casefold(), aname.casefold()) if self.casefold else (dname, aname)
            units.append({
                "unit_id": ck.unit_id(st, *ukey),
                "state": st,
                "statecode": sc,
                "district_id": did,
                "district_name": dname,
                "agency_id": aname,
                "agency_name": aname,
                "alias_ids": [did],
            })
        all_by_state = by_state
        if add_states is not None:           # extension: only the newly queued states get units; others are untouched
            by_state = {k: v for k, v in by_state.items() if k in add_states}
            units = [u for u in units if u["state"] in add_states]
        for st, dlist in by_state.items():
            self.cp.add_districts(dlist, f"verified_registry:{reg_path.name}")
        self.cp.add_units_and_windows(units, [])
        self.cp.set_meta("discovery_mode", "VERIFIED_SOURCE_REGISTRY")
        self.cp.set_meta("verified_registry_file", str(reg_path.relative_to(self.cfg.root)).replace("\\", "/"))
        self.cp.set_meta("states_not_in_source", json.dumps(
            [{"state": s, "reason": "no verified ET districts in source registry"} for s in self.queue.states if s not in all_by_state]
        ))
        self.cp.set_meta("unresolved_registry_candidates", json.dumps(unresolved, ensure_ascii=False))
        log.info("ET discovery from verified source registry %s: %d units across %d states (%d non-proceeding candidates)",
                 reg_path.name, len(units), len(by_state), len(unresolved))

    def discover(self) -> None:
        if self.cp.get_meta("discovery_mode") == "VERIFIED_SOURCE_REGISTRY" and self.cp.scalar("SELECT COUNT(*) FROM units") > 0:
            # a state added to the queue later gets its units from the verified registry (no request is sent here)
            have = {r[0] for r in self.cp.conn.execute("SELECT DISTINCT state FROM units")}
            new = {s for s in self.queue.states if s not in have}
            if new and self._registry_path().exists():
                self._discover_from_registry(add_states=new)
            return
        src = self.cfg.source["master_endpoints"]
        try:
            code = self.resolve_dataset_code()
        except StopRun as exc:
            if exc.outcome == BLOCKED_CONTRACT and self.cp.get_meta("catalogue_status") and self._registry_path().exists():
                self.on_progress({"process_status": "DISCOVERY"})
                self._discover_from_registry()
                return
            raise
        self.on_progress({"process_status": "DISCOVERY"})
        states = self._task(f"states:{code}", "master_states", src["states"], ec.payload_states(code), "discovery/states")
        if states is None:
            raise StopRun(STOPPED_SOURCE_UNAVAILABLE, "ET state list could not be obtained")
        by_name: dict[str, list] = {}
        for r in states:
            by_name.setdefault(str(r.get("state", "")).strip().casefold(), []).append(r)
        missing = []
        for state in self.queue.states:
            codes = sorted({str(h.get("statecode")) for h in by_name.get(state.casefold(), [])})
            if len(codes) != 1:
                missing.append({"state": state, "reason": "not in ET state list" if not codes
                                else f"ambiguous statecodes {codes}"})
                continue
            self._discover_state(state, codes[0])
        self.cp.set_meta("states_not_in_source", json.dumps(missing))

    def _discover_state(self, state: str, statecode: str) -> None:
        src, code = self.cfg.source["master_endpoints"], self.code
        self.current = {"state": state, "district": None, "product": None, "date": None}
        rows = self._task(f"districts:{code}:{statecode}", "master_districts", src["districts"],
                          ec.payload_districts(code, statecode), f"discovery/districts/{slug(state)}",
                          state=state, statecode=statecode)
        if rows is None:
            return
        dists = sorted(((str(r.get("district_id")), str(r.get("districtname", ""))) for r in rows
                        if r.get("district_id") is not None), key=lambda x: (x[1].casefold(), x[0]))
        self.cp.add_districts([(state, statecode, did, name) for did, name in dists], f"districts:{code}:{statecode}")
        unrepresentable = json.loads(self.cp.get_meta("unrepresentable_units") or "[]")
        for did, dname in dists:
            self._check_stop()
            self.current["district"] = dname
            ags = self._task(f"agencies:{code}:{did}", "master_agencies", src["agencies"],
                             ec.payload_agencies(code, did), f"discovery/agencies/{slug(state)}",
                             state=state, statecode=statecode, district_id=did, district_name=dname)
            if not ags:
                continue
            units = []
            for a in sorted(ags, key=lambda r: (str(r.get("agencyname", "")), str(r.get("agencyid", "")))):
                aname = str(a.get("agencyname", ""))
                if not dname or dname != dname.strip() or not aname or aname != aname.strip():
                    item = {"state": state, "district_id": did, "district": dname, "agency": aname,
                            "reason": "name empty or padded: cannot be sent verbatim"}
                    if item not in unrepresentable:
                        unrepresentable.append(item)
                    continue
                key = (dname.casefold(), aname.casefold()) if self.casefold else (dname, aname)
                units.append({"unit_id": ck.unit_id(state, *key), "state": state, "statecode": statecode,
                              "district_id": did, "district_name": dname, "agency_id": str(a.get("agencyid", "")),
                              "agency_name": aname, "alias_ids": [did]})
            self.cp.add_units_and_windows(units, [])        # windows are planned after calibration
        self.cp.set_meta("unrepresentable_units", json.dumps(unrepresentable, ensure_ascii=False))

    # ------------------------------------------------------------------ calibration and planning
    def _calibration_unit(self):
        cal = self.cfg.raw.get("calibration") or {}
        if not cal:
            return None, cal
        for u in self.cp.conn.execute("SELECT * FROM units WHERE state=?", (cal["state"],)):
            if u["district_name"].casefold() == cal["district"].casefold() and \
                    u["agency_name"].casefold() == cal["agency"].casefold():
                return u, cal
        return None, cal

    def calibrate(self) -> str:
        policy = self.cp.get_meta("window_policy")
        if policy:
            return policy
        unit, cal = self._calibration_unit()
        if unit is None:
            policy, note = POLICY_MONTH, ("calibration unit not in the discovered ET registry; using calendar-month "
                                          f"windows (legacy-verified span <= {self.short_days} days)")
        else:
            policy, note = None, ""
            for label, (s, e), pol in (("year", cal["year_window"], POLICY_YEAR),
                                       ("short", cal["short_window"], POLICY_MONTH)):
                self._check_stop()
                q = ec.data_params(unit["state"], unit["district_name"], unit["agency_name"], s, e, 0, self.size)
                res = self._call(kind="calibration", path=self.cfg.source["data_endpoint"], query=q,
                                 rel_dir=f"calibration/{label}", task_id=f"calibration:{label}", page=0)
                k = res.cls.kind
                if k == ec.OK and known_values_present(res.cls.records, cal["known_values"]):
                    policy, note = pol, f"{label} window {s}..{e} returned the known values (evidence {res.raw_path})"
                    break
                if ec.is_retryable(res.cls) or k == ec.API_ERROR:
                    raise StopRun(STOPPED_SOURCE_UNAVAILABLE, f"calibration request failed ({k}: {res.cls.detail}); "
                                                              f"the same command retries it")
                note += f"{label} window {s}..{e}: {k} without the known values (evidence {res.raw_path}); "
            if policy is None:
                raise StopRun(BLOCKED_CONTRACT, f"calibration did not reproduce the archived ET values: {note}")
        self.cp.set_meta("window_policy", policy)
        self.cp.set_meta("window_policy_evidence", note)
        log.info("window policy %s: %s", policy, note)
        return policy

    def _windows_for(self, uid: str, months: int) -> list[tuple[str, str]]:
        start, end = self.queue.start, self.queue.end
        prev = self.cp.unit_max_end(uid)
        if prev:
            start = max(start, date.fromisoformat(prev) + timedelta(days=1))
        return month_windows(start, end, months) if start <= end else []

    def plan(self) -> None:
        months = 12 if self.calibrate() == POLICY_YEAR else 1
        rows = self.cp.conn.execute("SELECT unit_id FROM units").fetchall()
        add = [(r[0], s, e) for r in rows for s, e in self._windows_for(r[0], months)]
        if add:
            self.cp.add_units_and_windows([], add)

    # ------------------------------------------------------------------ windows
    def _rel_dir(self, w) -> str:
        return (f"et/{slug(w['state'])}/{slug(w['district_name'])}_{slug(w['district_id'])}/{slug(w['agency_name'])}/"
                f"{w['start_date'][:4]}/{w['window_id']}")

    def _seen(self, wid: str) -> tuple[set[str], set[str]]:
        sigs, keys = set(), set()
        for p in self.cp.pages(wid):
            sigs.add(p["signature"])
            for r in ec.decode_strict(gzip.decompress((self.client.raw_dir / p["raw_path"]).read_bytes()))["data"]:
                keys.add(ec.record_key(r))
        return sigs, keys

    def _split_or_review(self, w, reason: str) -> str:
        halves = split_halves(w["start_date"], w["end_date"])
        span = span_days(w["start_date"], w["end_date"])
        if halves is None or span <= self.min_days:
            self.cp.set_window(w["window_id"], ck.REVIEW_REQUIRED, f"{reason} at minimum span {span} day(s)")
            return ck.REVIEW_REQUIRED
        self.cp.split(w, halves, reason)
        return ck.SPLIT

    def _no_data_page0(self, w, res: CallResult) -> str:
        wid = w["window_id"]
        if span_days(w["start_date"], w["end_date"]) > self.short_days:
            months = month_windows(date.fromisoformat(w["start_date"]), date.fromisoformat(w["end_date"]), 1)
            if len(months) > 1:
                self.cp.split(w, months, f"{res.cls.kind} on a {span_days(w['start_date'], w['end_date'])}-day window: "
                                         f"checked month by month, never assumed empty")
                return ck.SPLIT
        note = self.cp.conn.execute("SELECT * FROM window_notes WHERE window_id=?", (wid,)).fetchone()
        if note is not None and (note["empty_kind"], note["empty_message"]) != (res.cls.kind, res.cls.api_message):
            self.cp.set_window(wid, ck.REVIEW_REQUIRED, f"conflicting no-data answers: {note['empty_kind']} "
                                                       f"{note['empty_message']!r} then {res.cls.kind} {res.cls.api_message!r}")
            return ck.REVIEW_REQUIRED
        with self.cp.tx() as c:
            c.execute("INSERT OR IGNORE INTO window_notes(window_id, empty_kind, empty_message) VALUES(?,?,?)",
                      (wid, res.cls.kind, res.cls.api_message))
        n = self.cp.window(wid)["empty_confirmations"] + 1
        done = n >= self.need_empty
        self.cp.set_window(wid, ck.CONFIRMED_EMPTY if done else ck.PENDING,
                           f"{res.cls.kind} {res.cls.api_message!r} {n}/{self.need_empty}", empty_confirmation=True)
        return ck.CONFIRMED_EMPTY if done else ck.PENDING

    def run_window(self, w) -> str:
        wid = w["window_id"]
        self.current = {"state": w["state"], "district": w["district_name"], "product": w["agency_name"],
                        "date": f"{w['start_date']}..{w['end_date']}"}
        sigs, keys = self._seen(wid)
        page = w["pages_done"]
        while True:
            self._check_stop()
            if page >= self.max_pages:
                return self._split_or_review(self.cp.window(wid), f"more than {self.max_pages} pages")
            q = ec.data_params(w["state"], w["district_name"], w["agency_name"], w["start_date"], w["end_date"],
                               page, self.size, bool(self.cfg.collection.get("download_flag", False)))
            res = self._call(kind="data", path=self.cfg.source["data_endpoint"], query=q, rel_dir=self._rel_dir(w),
                             window_id=wid, page=page)
            k = res.cls.kind
            if k == ec.OK:
                recs = res.cls.records
                problems = ec.row_problems(recs, w["state"])
                if len(recs) > self.size:
                    problems.append(f"page has {len(recs)} rows > size {self.size}")
                if problems:
                    self.cp.set_window(wid, ck.REVIEW_REQUIRED, f"page {page}: " + "; ".join(problems))
                    return ck.REVIEW_REQUIRED
                sig = ec.page_signature(recs)
                pkeys = [ec.record_key(r) for r in recs]
                if sig in sigs or keys.intersection(pkeys):
                    return self._split_or_review(self.cp.window(wid), f"unstable pagination: page {page} repeats rows")
                inside, plus1, other = ec.window_split_rows(recs, w["start_date"], w["end_date"])
                meta = dict(ec.total_metadata(res.cls.body), in_window=inside, end_plus_1=plus1, other_outside=other)
                self.cp.save_page(wid, page, records=len(recs), saved=inside, dups=len(pkeys) - len(set(pkeys)),
                                  signature=sig, sha=res.body_sha256, raw_path=res.raw_path,
                                  request_id=res.request_id, metadata=meta)
                sigs.add(sig)
                keys.update(pkeys)
                if len(recs) < self.size:
                    self.cp.set_window(wid, ck.COMPLETE)
                    return ck.COMPLETE
                page += 1
            elif k in ec.NO_DATA_KINDS:
                if page > 0:
                    self.cp.set_window(wid, ck.COMPLETE)      # no-data answer after a full page: end of data
                    return ck.COMPLETE
                st = self._no_data_page0(self.cp.window(wid), res)
                if st != ck.PENDING:
                    return st
            elif ec.is_retryable(res.cls) or k == ec.API_ERROR:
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
            if self.run_window(w) == ck.FAILED:
                skip.add(w["window_id"])             # at most one attempt per window per pass
            self.on_progress({"process_status": "COLLECTING"})

    def run(self) -> str:
        self.discover()
        self.plan()
        self.collect()
        if self.cp.scalar("SELECT COUNT(*) FROM windows WHERE status='FAILED' AND attempts < ?", (self.max_attempts,)):
            self.collect()
        return QUEUE_FINISHED
