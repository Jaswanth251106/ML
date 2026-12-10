"""Read-only source-safety gate for parallel rainfall/ET collection.

``evaluate(root, dataset, queue_path)`` answers: may this dataset send India-WRIS requests now, and at what rate
may rainfall and ET (together) send them? It never writes, never signals a process and never sends a request.

Combined traffic bound (all India-WRIS endpoints count against one budget, none is assumed exempt):
    groundwater  <= its configured ceiling (config/groundwater.json network.requests_per_second), enforced by its
                    own per-process limiter; one groundwater writer at a time. ALWAYS reserved, running or not,
                    so a groundwater restart can never push the total over the ceiling between gate refreshes.
    rainfall+ET  <= shared_rate = min(new_traffic_max_rps, combined_ceiling_rps - groundwater ceiling),
                    enforced across both processes by ``shared_pacer``.
    total        <= combined_ceiling_rps, which the operator accepts explicitly (India-WRIS publishes no limit).

Refusals (no request may start): missing or invalid approval; parallel execution not accepted or accepted for a
different policy (hash); groundwater ceiling unreadable; groundwater observed above its own ceiling (unknown
extra traffic); shared rate below the useful minimum; disk or RAM below the reserve.
Pause (``pause_seconds``): groundwater recently reported rate limiting or an open circuit breaker.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from collection_parallel import procs as P
from collection_parallel.shared_pacer import SharedPacer

POLICY_FILE = "config/collection_parallel.json"
GW_ACTIVE_STATES = {"RUNNING", "STARTING", "COLLECTING", "WAITING"}
_SCAN = object()
LOG_START = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (\S+): collect --max-requests")
LOG_END = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (\S+): exit (-?\d+), run (\S+) (\S+), sent (\d+)")


def read_json(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_policy(root: Path) -> dict:
    doc = read_json(Path(root) / POLICY_FILE)
    if not isinstance(doc, dict) or not isinstance(doc.get("traffic_policy"), dict):
        raise ValueError(f"{POLICY_FILE} missing or without traffic_policy")
    return doc


def policy_sha256(policy_doc: dict) -> str:
    """Hash of exactly what the operator accepts: the traffic policy block."""
    blob = json.dumps(policy_doc["traffic_policy"], sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def parse_ts(s):
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------- approval records
def check_approval(queue_doc: dict, now: datetime) -> list[str]:
    a = (queue_doc or {}).get("live_collection_approval") or {}
    out = []
    if a.get("approved") is not True:
        out.append("live collection not approved (live_collection_approval.approved is not true)")
        return out
    if not str(a.get("approved_by") or "").strip():
        out.append("approval invalid: approved_by is empty")
    t = parse_ts(a.get("approved_on"))
    if t is None:
        out.append(f"approval invalid: approved_on {a.get('approved_on')!r} is not a timestamp")
    elif t > now + timedelta(minutes=5):
        out.append(f"approval invalid: approved_on {a.get('approved_on')} is in the future")
    return out


def check_parallel_acceptance(queue_doc: dict, sha: str, now: datetime) -> list[str]:
    pe = (((queue_doc or {}).get("live_collection_approval") or {}).get("parallel_execution")) or {}
    if pe.get("accepted") is not True:
        return ["parallel execution (concurrent traffic policy) not accepted by the operator"]
    out = []
    if not str(pe.get("accepted_by") or "").strip():
        out.append("parallel acceptance invalid: accepted_by is empty")
    t = parse_ts(pe.get("accepted_on"))
    if t is None or t > now + timedelta(minutes=5):
        out.append(f"parallel acceptance invalid: accepted_on {pe.get('accepted_on')!r}")
    if pe.get("policy_sha256") != sha:
        out.append(f"parallel acceptance is for another traffic policy (accepted {str(pe.get('policy_sha256'))[:12]}, "
                   f"current {sha[:12]}): the operator must accept the current {POLICY_FILE}")
    return out


# ---------------------------------------------------------------------- groundwater (read-only)
def groundwater_active(root: Path, mon: dict, procs) -> list[str]:
    root = Path(root)
    ev = []
    doc = read_json(root / mon["progress_file"])
    if isinstance(doc, dict) and str(doc.get("runner_state", "")).upper() in GW_ACTIVE_STATES \
            and P.pid_alive(doc.get("runner_pid")):
        ev.append(f"runner_state {doc.get('runner_state')}, PID {doc.get('runner_pid')} alive")
    for rel in mon.get("lock_files", []):
        pid = P.lock_pid(root / rel) if (root / rel).exists() else None
        if P.pid_alive(pid):
            ev.append(f"{rel} held by live PID {pid}")
    rx = re.compile(mon["process_regex"])
    for pid, cmd in procs or []:
        if rx.search(cmd or ""):
            ev.append(f"groundwater process PID {pid}")
    return ev


def groundwater_ceiling(root: Path, mon: dict) -> float | None:
    cfg = read_json(Path(root) / mon["config_file"])
    try:
        v = float(cfg["network"]["requests_per_second"])
    except (TypeError, KeyError, ValueError):
        return None
    return v if v > 0 else None


def groundwater_observed(root: Path, mon: dict, now_local: datetime, window_s: float) -> dict:
    """Requests per second actually sent by groundwater, from its runner logs (batch start/end lines)."""
    root = Path(root)
    logs = sorted(root.glob(mon["runner_log_glob"]), key=lambda p: p.stat().st_mtime)[-3:]
    starts, batches = {}, []
    for p in logs:
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-2000:]
        except OSError:
            continue
        for line in lines:
            m = LOG_START.match(line)
            if m:
                starts[m.group(2)] = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                continue
            m = LOG_END.match(line)
            if m and m.group(2) in starts:
                t1 = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
                t0 = starts.pop(m.group(2))
                batches.append((t0, t1, int(m.group(6)), m.group(5)))
    since = now_local - timedelta(seconds=window_s)
    recent = [b for b in batches if b[1] >= since]
    sent = sum(b[2] for b in recent)
    busy = sum(max(1.0, (b[1] - b[0]).total_seconds()) for b in recent if b[2] > 0)
    last = batches[-1] if batches else None
    return {"window_seconds": int(window_s), "batches_in_window": len(recent), "requests_in_window": sent,
            "rps_while_sending": round(sent / busy, 3) if busy else None,
            "rps_window_average": round(sent / window_s, 3),
            "last_batch_end_local": last[1].isoformat(sep=" ") if last else None,
            "last_batch_status": last[3] if last else None,
            "basis": "groundwater runner log batch lines (read-only; no checkpoint access)"}


def groundwater_overload(root: Path, mon: dict, pol: dict, now: datetime) -> str | None:
    doc = read_json(Path(root) / mon["progress_file"])
    if not isinstance(doc, dict):
        return None
    t = parse_ts(doc.get("updated_utc"))
    if t is None or (now - t).total_seconds() > float(pol["groundwater_overload_window_sec"]):
        return None
    bad = set(pol["groundwater_overload_statuses"])
    for aid, a in (doc.get("authorizations") or {}).items():
        if isinstance(a, dict) and a.get("last_run_status") in bad:
            return f"groundwater {aid} last run {a['last_run_status']} at {doc.get('updated_utc')}"
    b = str(doc.get("blocker") or "")
    if re.search(r"circuit|rate.?limit", b, re.I):
        return f"groundwater blocker: {b[:160]}"
    return None


# ---------------------------------------------------------------------- the gate
def evaluate(root: Path, dataset: str, queue_path: Path, *, procs=_SCAN, now: datetime | None = None,
             now_local: datetime | None = None) -> dict:
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    now_local = now_local or datetime.now()
    reasons: list[str] = []
    out = {"ok": False, "dataset": dataset, "rate_rps": None, "reasons": reasons, "pause_seconds": None,
           "evaluated_utc": now.isoformat(timespec="seconds"), "facts": {}}
    try:
        doc = load_policy(root)
        pol, mon, res = doc["traffic_policy"], doc["groundwater_monitor"], doc["resources"]
        sha = policy_sha256(doc)
        ceiling, new_max = float(pol["combined_ceiling_rps"]), float(pol["new_traffic_max_rps"])
        min_useful = float(pol["min_useful_rps"])
        if not (0 < new_max <= ceiling):
            raise ValueError("need 0 < new_traffic_max_rps <= combined_ceiling_rps")
    except (ValueError, KeyError, TypeError) as exc:
        reasons.append(f"traffic policy invalid: {exc}")
        return out
    out["facts"]["policy"] = {"file": POLICY_FILE, "sha256": sha, "combined_ceiling_rps": ceiling,
                              "new_traffic_max_rps": new_max}

    q = read_json(queue_path)
    if not isinstance(q, dict):
        reasons.append(f"queue {queue_path} unreadable")
    else:
        reasons += check_approval(q, now)
        reasons += check_parallel_acceptance(q, sha, now)

    if procs is _SCAN:
        procs = P.python_processes()
    gw_cap = groundwater_ceiling(root, mon)
    active = groundwater_active(root, mon, procs)
    observed = groundwater_observed(root, mon, now_local, float(pol["groundwater_observed_window_sec"]))
    out["facts"]["groundwater"] = {"active": bool(active), "active_evidence": active,
                                   "process_scan": "unavailable" if procs is None else "ok",
                                   "configured_ceiling_rps": gw_cap, "reserved_rps": gw_cap, "observed": observed}
    if gw_cap is None:
        reasons.append(f"groundwater request ceiling unreadable from {mon['config_file']}: combined traffic "
                       "cannot be bounded")
    else:
        tol = float(pol["groundwater_observed_tolerance"])
        seen = observed.get("rps_while_sending")
        if seen is not None and seen > gw_cap * tol:
            reasons.append(f"groundwater observed at {seen} requests/s, above its configured ceiling {gw_cap} "
                           f"(x{tol}): unexplained traffic, combined bound not established")
    shared = None if gw_cap is None else round(min(new_max, ceiling - gw_cap), 4)
    out["facts"]["shared_rate_rps"] = shared
    out["facts"]["combined_bound_rps"] = None if gw_cap is None or shared is None else round(gw_cap + max(shared, 0), 4)
    if shared is not None and shared < min_useful:
        reasons.append(f"remaining capacity for rainfall+ET {shared} requests/s is below the useful minimum "
                       f"{min_useful} (ceiling {ceiling} - groundwater {gw_cap})")

    free_gib = shutil.disk_usage(root).free / 1024 ** 3
    need_gib = float((res.get("min_free_disk_gib") or {}).get(dataset, 5))
    ram = P.free_ram_mib()
    need_ram = float(res.get("min_free_ram_mib", 1024))
    out["facts"]["resources"] = {"disk_free_gib": round(free_gib, 1), "disk_needed_gib": need_gib,
                                 "ram_free_mib": None if ram is None else int(ram), "ram_needed_mib": need_ram}
    if free_gib < need_gib:
        reasons.append(f"disk: {free_gib:.1f} GiB free, {need_gib:g} GiB required before new traffic")
    if ram is not None and ram < need_ram:
        reasons.append(f"RAM: {ram:.0f} MiB available, {need_ram:.0f} MiB required")

    over = groundwater_overload(root, mon, pol, now)
    out["facts"]["groundwater_overload_signal"] = over
    if reasons:
        return out
    if over:
        out.update(pause_seconds=float(pol["overload_pause_sec"]), reasons=[f"source-wide pause: {over}"])
        return out
    out.update(ok=True, rate_rps=shared,
               basis=f"min({new_max}, {ceiling} - groundwater {gw_cap}) = {shared} req/s for rainfall+ET")
    return out


def make_pacer(root: Path, dataset: str, queue_path: Path, *, stop_check=None, log=None) -> SharedPacer:
    doc = load_policy(root)
    pol = doc["traffic_policy"]
    return SharedPacer(Path(root) / doc["pacer_state_file"], Path(root) / doc["pacer_lock_file"], dataset,
                       lambda: evaluate(root, dataset, queue_path),
                       refresh_seconds=float(pol["refresh_seconds"]),
                       base_cooldown=float(pol["overload_base_cooldown_sec"]),
                       max_cooldown=float(pol["overload_max_cooldown_sec"]),
                       streak_reset=float(pol["overload_streak_reset_sec"]), stop_check=stop_check, log=log)


def is_overload(http_status, api_status, retry_after) -> bool:
    """Signs the source is overloaded: HTTP 429/5xx, application 429/503, or any Retry-After."""
    return (retry_after is not None or (isinstance(http_status, int) and (http_status == 429 or http_status >= 500))
            or api_status in (429, 503, "429", "503"))
