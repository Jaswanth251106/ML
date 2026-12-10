"""M3 disk-space preflight. Read-only: measures free space, writes nothing, sends nothing.

Before any live M3 request the space a phase can consume is estimated component by component:

- response bodies: ``planned_requests x bytes_per_response`` (retries included in planned_requests);
- sidecars: one ``.meta.json`` per attempt;
- raw files: per-file allocation overhead (each attempt writes a body and a sidecar; a partly used
  cluster is still allocated);
- checkpoint growth: ledger, page and status rows per attempt, plus SQLite journal headroom;
- audit output: reports written after the phase;
- a safety margin (a ratio of the subtotal) and a fixed reserve that must stay free on the drive.

When any input is an assumption rather than a measurement the estimate is UNCERTAIN: the phase may
proceed only with a recorded operator approval, and only if even the upper bound fits. When the space
is insufficient the phase is BLOCKED before any request, whatever the approval says.

``disk_usage`` is injectable so tests use mocked drives.
"""
from __future__ import annotations

import math
import os
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

PROCEED = "PROCEED"
NEEDS_APPROVAL = "NEEDS_OPERATOR_APPROVAL"
PROCEED_APPROVED = "PROCEED_WITH_OPERATOR_APPROVAL"
BLOCKED_SPACE = "BLOCKED_INSUFFICIENT_SPACE"
BLOCKED_INPUT = "BLOCKED_INVALID_INPUT"
GO = (PROCEED, PROCEED_APPROVED)

MEASURED, ASSUMED = "MEASURED", "ASSUMED"
DEFAULT_CLUSTER_BYTES = 4096
DEFAULT_RESERVE_BYTES = 5 * 1024 ** 3          # keep 5 GiB free on the drive in any case


@dataclass(frozen=True)
class SpaceInputs:
    planned_requests: int                      # every attempt the phase may reserve (cap incl. retries)
    bytes_per_response: float                  # body bytes per attempt
    sidecar_bytes: float = 2048.0              # one .meta.json per attempt
    files_per_request: int = 2                 # body + sidecar
    cluster_bytes: int = DEFAULT_CLUSTER_BYTES
    checkpoint_bytes_per_request: float = 4096.0
    checkpoint_journal_bytes: float = 64 * 1024 ** 2
    audit_bytes: float = 50 * 1024 ** 2
    safety_margin_ratio: float = 0.5
    reserve_bytes: int = DEFAULT_RESERVE_BYTES
    upper_bound_factor: float = 3.0            # applied to assumed per-request sizes for the upper bound
    basis: dict = field(default_factory=lambda: {"bytes_per_response": ASSUMED, "sidecar_bytes": ASSUMED,
                                                 "checkpoint_bytes_per_request": ASSUMED})


def _bad(inputs: SpaceInputs) -> list[str]:
    probs = []
    n = inputs.planned_requests
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        probs.append(f"planned_requests must be a non-negative integer, got {n!r}")
    for name in ("bytes_per_response", "sidecar_bytes", "checkpoint_bytes_per_request", "checkpoint_journal_bytes",
                 "audit_bytes", "safety_margin_ratio", "upper_bound_factor"):
        v = getattr(inputs, name)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or math.isnan(v) or math.isinf(v) or v < 0:
            probs.append(f"{name} must be a finite non-negative number, got {v!r}")
    for name in ("files_per_request", "cluster_bytes", "reserve_bytes"):
        v = getattr(inputs, name)
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            probs.append(f"{name} must be a non-negative integer, got {v!r}")
    f = inputs.upper_bound_factor
    if isinstance(f, (int, float)) and not isinstance(f, bool) and f < 1:
        probs.append("upper_bound_factor must be >= 1")
    return probs


def _components(i: SpaceInputs, scale: float) -> dict:
    n = i.planned_requests

    def alloc(nbytes: float) -> int:   # bytes allocated for one file of nbytes
        return math.ceil(nbytes / i.cluster_bytes) * i.cluster_bytes if i.cluster_bytes else math.ceil(nbytes)

    body = i.bytes_per_response * (scale if i.basis.get("bytes_per_response") != MEASURED else 1)
    side = i.sidecar_bytes * (scale if i.basis.get("sidecar_bytes") != MEASURED else 1)
    cpr = i.checkpoint_bytes_per_request * (scale if i.basis.get("checkpoint_bytes_per_request") != MEASURED else 1)
    c = {"responses": math.ceil(n * body), "sidecars": math.ceil(n * side),
         "raw_file_overhead": max(0, n * (alloc(body) + alloc(side)) - math.ceil(n * body) - math.ceil(n * side))
         if i.files_per_request else 0,
         "checkpoint_growth": math.ceil(n * cpr + i.checkpoint_journal_bytes),
         "audit_output": math.ceil(i.audit_bytes)}
    sub = sum(c.values())
    c["safety_margin"] = math.ceil(sub * i.safety_margin_ratio)
    c["total"] = sub + c["safety_margin"]
    return c


def estimate(inputs: SpaceInputs) -> dict:
    """Component-wise estimate, plus an upper bound when any per-request size is an assumption."""
    problems = _bad(inputs)
    if problems:
        return {"valid": False, "problems": problems}
    uncertain = sorted(k for k, v in inputs.basis.items() if v != MEASURED)
    expected = _components(inputs, 1.0)
    upper = _components(inputs, inputs.upper_bound_factor) if uncertain else expected
    return {"valid": True, "inputs": asdict(inputs), "expected": expected, "upper_bound": upper,
            "uncertain": bool(uncertain), "assumed_inputs": uncertain}


def _measure_point(path: Path) -> Path:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def _drive_key(p: Path) -> str:
    try:
        return f"dev:{os.stat(p).st_dev}"
    except OSError:
        return os.path.splitdrive(os.path.abspath(p))[0].upper() or str(p)


def preflight(targets: Iterable[Path], inputs: SpaceInputs, operator_approval: str | None = None,
              disk_usage: Callable = shutil.disk_usage) -> dict:
    """Decide, before any request, whether a phase may write ``inputs`` worth of data to ``targets``.

    ``targets`` are the folders the phase writes (raw archive, checkpoint folder, audit folder). All of
    them are measured; when several share one drive the whole requirement is charged to that drive
    once (the estimate is for the phase, not per folder). Decisions: PROCEED, NEEDS_OPERATOR_APPROVAL
    (uncertain estimate, no approval), PROCEED_WITH_OPERATOR_APPROVAL (uncertain, approved, the upper
    bound fits), BLOCKED_INSUFFICIENT_SPACE, BLOCKED_INVALID_INPUT.
    """
    est = estimate(inputs)
    targets = [Path(t) for t in targets]
    if not est["valid"] or not targets:
        return {"decision": BLOCKED_INPUT, "reasons": est.get("problems", []) + ([] if targets else ["no target folder"]),
                "estimate": est, "drives": []}
    drives: dict[str, dict] = {}
    for t in targets:
        point = _measure_point(t)
        key = _drive_key(point)
        d = drives.setdefault(key, {"drive": key, "measured_at": str(point), "targets": []})
        d["targets"].append(str(t))
        if "free_bytes" not in d:
            try:
                d["free_bytes"] = int(disk_usage(point).free)
            except OSError as exc:
                d["free_bytes"] = None
                d["error"] = f"{type(exc).__name__}: {exc}"
    expected = est["expected"]["total"] + inputs.reserve_bytes
    upper = est["upper_bound"]["total"] + inputs.reserve_bytes
    reasons: list[str] = []
    for d in drives.values():
        d["required_expected"], d["required_upper_bound"] = expected, upper
        if d["free_bytes"] is None:
            reasons.append(f"free space unknown at {d['measured_at']} ({d.get('error')})")
        elif d["free_bytes"] < expected:
            reasons.append(f"{d['measured_at']}: free {d['free_bytes']} < required {expected} bytes")
        elif est["uncertain"] and d["free_bytes"] < upper:
            reasons.append(f"{d['measured_at']}: free {d['free_bytes']} < uncertain upper bound {upper} bytes")
    if reasons:
        decision = BLOCKED_SPACE
    elif est["uncertain"] and not (isinstance(operator_approval, str) and operator_approval.strip()):
        decision, reasons = NEEDS_APPROVAL, [f"estimate uses assumed inputs {est['assumed_inputs']}: an operator "
                                             "approval reference is required"]
    elif est["uncertain"]:
        decision = PROCEED_APPROVED
    else:
        decision = PROCEED
    return {"decision": decision, "reasons": reasons, "operator_approval": operator_approval if est["uncertain"] else None,
            "estimate": est, "drives": sorted(drives.values(), key=lambda d: d["drive"])}
