"""Cross-process request pacer shared by the rainfall and ET collectors (parallel mode only).

How it works
- One JSON state file holds ``next_slot`` (wall-clock time of the next permitted request start, for ALL holders
  together) and ``cooldown_until`` (source-wide pause). Every change happens under an OS byte-range lock on a
  separate lock file (``msvcrt.locking`` on Windows, ``fcntl.flock`` elsewhere). The OS releases that lock when a
  holder process dies, so a crashed collector can never wedge the other one.
- ``acquire()`` reserves the next slot (``max(now, next_slot, cooldown_until)``), advances ``next_slot`` by
  ``1 / rate``, releases the lock and only then sleeps until its slot. Request starts of all holders together are
  therefore at least ``1 / rate`` seconds apart.
- The rate is not chosen here: ``rate_provider()`` (the source-safety gate) is consulted at start and every
  ``refresh_seconds``. A gate that refuses stops the collector cleanly (``SourceSafetyStop``); a gate that asks
  for a pause (groundwater reported overload) sets a source-wide cool-down instead.
- ``report_overload()`` (HTTP 429/5xx, application 429/503, Retry-After) sets a shared cool-down for both
  collectors, doubling on repeated overload (bounded), at least as long as the server's Retry-After.

Limitation (stated, not hidden): groundwater does not take part. Its own limiter caps it independently; the
gate accounts for that ceiling when it sets this pacer's rate.
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

SCHEMA = "aquaviz.collection_parallel.shared_pacer.v1"
LOCK_WAIT_MAX_S = 120.0
CLOCK_RESET_S = 3600.0        # a next_slot this far ahead with no cool-down means the clock moved: re-anchor


class SourceSafetyStop(RuntimeError):
    """New traffic must stop (gate refused, pacer unusable). The collector ends its run cleanly; resumable."""


class PacerStopRequested(RuntimeError):
    """The operator asked the collector to stop while it waited for a shared slot."""


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def read_state(path: Path) -> dict:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


class SharedPacer:
    def __init__(self, state_path: Path, lock_path: Path, holder: str,
                 rate_provider: Callable[[], dict], *, refresh_seconds: float = 300.0,
                 base_cooldown: float = 60.0, max_cooldown: float = 1800.0, streak_reset: float = 900.0,
                 clock: Callable[[], float] = time.time, sleeper: Callable[[float], None] = time.sleep,
                 stop_check: Callable[[], bool] | None = None, log: Callable[[str], None] | None = None) -> None:
        self.state_path, self.lock_path = Path(state_path), Path(lock_path)
        self.holder, self.rate_provider = holder, rate_provider
        self.refresh_seconds = float(refresh_seconds)
        self.base_cooldown, self.max_cooldown, self.streak_reset = map(float, (base_cooldown, max_cooldown, streak_reset))
        self.clock, self.sleeper = clock, sleeper
        self.stop_check = stop_check or (lambda: False)
        self.log = log or (lambda m: None)
        self.rate: float | None = None
        self._refreshed_at: float | None = None
        self._overloaded_locally = False
        self.grants = 0

    # ------------------------------------------------------------------ locking and state
    @contextmanager
    def _locked(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.lock_path, "a+b")
        try:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"\0")
                fh.flush()
            fh.seek(0)
            t0 = time.monotonic()
            while True:
                try:
                    if sys.platform == "win32":
                        import msvcrt
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() - t0 > LOCK_WAIT_MAX_S:
                        raise SourceSafetyStop(f"shared pacer lock {self.lock_path} not obtainable in "
                                               f"{LOCK_WAIT_MAX_S:.0f} s")
                    time.sleep(0.02)
            try:
                yield
            finally:
                if sys.platform == "win32":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()

    def _read(self) -> dict:
        st = read_state(self.state_path)
        st.setdefault("schema", SCHEMA)
        for k in ("next_slot", "cooldown_until", "last_overload", "overload_streak"):
            st.setdefault(k, 0)
        st.setdefault("holders", {})
        st.setdefault("events", [])
        return st

    def _write(self, st: dict) -> None:
        st["updated_utc"] = iso(self.clock())
        st["events"] = st.get("events", [])[-40:]
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_name(self.state_path.name + f".tmp{os.getpid()}")
        tmp.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8")
        for i in range(50):                     # a status reader may hold the file open for an instant (Windows)
            try:
                os.replace(tmp, self.state_path)
                return
            except PermissionError:
                time.sleep(0.02 * (i + 1))
        raise SourceSafetyStop(f"shared pacer state {self.state_path} could not be replaced")

    def _holder(self, st: dict) -> dict:
        return st["holders"].setdefault(self.holder, {"grants": 0})

    # ------------------------------------------------------------------ policy refresh
    def refresh(self, force: bool = False) -> None:
        now = self.clock()
        if not force and self.rate is not None and self._refreshed_at is not None \
                and now - self._refreshed_at < self.refresh_seconds:
            return
        while True:
            d = self.rate_provider()
            if d.get("ok"):
                rate = float(d["rate_rps"])
                if rate <= 0:
                    raise SourceSafetyStop(f"gate returned a non-positive rate {rate}")
                if self.rate != rate:
                    self.log(f"shared India-WRIS rate for rainfall+ET: {rate:g} requests/s ({d.get('basis', '')})")
                self.rate, self._refreshed_at = rate, self.clock()
                with self._locked():
                    st = self._read()
                    h = self._holder(st)
                    h.update(pid=os.getpid(), rate_rps=rate, refreshed_utc=iso(self._refreshed_at),
                             basis=d.get("basis"))
                    st["shared_rate_rps"] = rate
                    self._write(st)
                return
            pause = d.get("pause_seconds")
            reasons = "; ".join(d.get("reasons") or ["source-safety gate refused"])
            if not pause:
                raise SourceSafetyStop(reasons)
            self.log(f"source-wide pause {float(pause):.0f} s: {reasons}")
            self._set_cooldown(float(pause), f"gate pause: {reasons}")
            self._sleep_until(self.clock() + float(pause))

    # ------------------------------------------------------------------ main operations
    def acquire(self) -> float:
        """Block until this holder may start one request. Returns the granted slot time."""
        self.refresh()
        with self._locked():
            st = self._read()
            now = self.clock()
            if st["next_slot"] > now + CLOCK_RESET_S and st["cooldown_until"] <= now:
                st["events"].append(f"{iso(now)} next_slot re-anchored (was {iso(st['next_slot'])})")
                st["next_slot"] = now
            slot = max(now, float(st["next_slot"]), float(st["cooldown_until"]))
            st["next_slot"] = slot + 1.0 / self.rate
            h = self._holder(st)
            h["grants"] = int(h.get("grants", 0)) + 1
            h.update(pid=os.getpid(), last_slot_utc=iso(slot), rate_rps=self.rate)
            self._write(st)
        self.grants += 1
        self._sleep_until(slot)
        return slot

    def _sleep_until(self, t: float) -> None:
        while True:
            left = t - self.clock()
            if left <= 0:
                return
            if self.stop_check():
                raise PacerStopRequested("stop requested while waiting for a shared India-WRIS slot")
            self.sleeper(min(5.0, left))

    def _set_cooldown(self, seconds: float, reason: str) -> None:
        with self._locked():
            st = self._read()
            now = self.clock()
            until = now + seconds
            if until > st["cooldown_until"]:
                st["cooldown_until"] = until
            st["events"].append(f"{iso(now)} {self.holder}: cool-down {seconds:.0f} s until "
                                f"{iso(st['cooldown_until'])}: {reason}"[:300])
            self._write(st)

    def report_overload(self, reason: str, retry_after: float | None = None) -> float:
        """Source showed overload (429/5xx/Retry-After): pause BOTH collectors. Returns the cool-down applied."""
        with self._locked():
            st = self._read()
            now = self.clock()
            streak = int(st["overload_streak"]) + 1 if now - float(st["last_overload"]) < self.streak_reset else 1
            cool = min(self.max_cooldown, self.base_cooldown * 2 ** (streak - 1))
            if retry_after is not None:
                cool = max(cool, min(float(retry_after), self.max_cooldown))
            st.update(overload_streak=streak, last_overload=now)
            st["cooldown_until"] = max(float(st["cooldown_until"]), now + cool)
            st["events"].append(f"{iso(now)} {self.holder}: overload ({reason}); shared cool-down {cool:.0f} s "
                                f"(streak {streak})"[:300])
            self._write(st)
        self._overloaded_locally = True
        self.log(f"source overload reported ({reason}); rainfall and ET pause {cool:.0f} s")
        return cool

    def report_ok(self) -> None:
        if not self._overloaded_locally:
            return
        with self._locked():
            st = self._read()
            st["overload_streak"] = 0
            self._write(st)
        self._overloaded_locally = False
