"""Rainfall configuration (``config/rainfall.json``) and the collection queue (``config/rainfall_*_queue.json``).

Every output path is resolved inside the project root and refused otherwise (workspace rule: only
E:\\classification is writable). The collection end date is never later than the last completed
calendar month at run time.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "rainfall.json"
DEFAULT_QUEUE = ROOT / "config" / "rainfall_four_state_queue.json"


class ConfigError(ValueError):
    pass


def last_completed_month_end(today: date) -> date:
    return today.replace(day=1) - timedelta(days=1)


def resolve_end(value: str, today: date) -> date:
    cap = last_completed_month_end(today)
    if value in ("last_completed_month", "latest"):
        return cap
    try:
        d = date.fromisoformat(value)
    except ValueError as exc:
        raise ConfigError(f"queue end must be YYYY-MM-DD or 'last_completed_month', got {value!r}") from exc
    return min(d, cap)


def inside_root(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if not p.is_relative_to(root.resolve()):
        raise ConfigError(f"path {rel!r} resolves outside the project root {root}")
    return p


@dataclass
class RainfallConfig:
    root: Path
    raw: dict
    source: dict = field(init=False)
    collection: dict = field(init=False)
    network: dict = field(init=False)
    storage: dict = field(init=False)

    def __post_init__(self) -> None:
        for key in ("source", "collection", "network", "storage"):
            if not isinstance(self.raw.get(key), dict):
                raise ConfigError(f"config section {key!r} missing")
        self.source, self.collection = self.raw["source"], self.raw["collection"]
        self.network, self.storage = self.raw["network"], self.raw["storage"]
        if not 1 <= int(self.collection["page_size"]) <= int(self.collection["max_page_size"]) <= 1000:
            raise ConfigError("page_size must be within 1..max_page_size<=1000 (documented maximum)")
        if int(self.collection["empty_confirm_attempts"]) < 1:
            raise ConfigError("empty_confirm_attempts must be >= 1")
        if float(self.network["requests_per_second"]) <= 0 or float(self.network["requests_per_second"]) > 2:
            raise ConfigError("requests_per_second must be in (0, 2]: conservative pacing for a public service")

    def path(self, key: str) -> Path:
        return inside_root(self.root, self.storage[key])

    @property
    def guard(self) -> dict:
        return self.raw.get("groundwater_guard") or {}


@dataclass
class Queue:
    path: Path
    raw: dict
    states: list[str]
    start: date
    end: date
    end_setting: str
    progress_file: Path
    summary_file: Path
    approval: dict

    @property
    def approved(self) -> bool:
        return self.approval.get("approved") is True


def load_config(path: Path | None = None, root: Path = ROOT) -> RainfallConfig:
    p = Path(path) if path else DEFAULT_CONFIG
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read rainfall config {p}: {exc}") from exc
    return RainfallConfig(root=root, raw=raw)


def load_queue(path: Path | None = None, root: Path = ROOT, today: date | None = None) -> Queue:
    p = Path(path) if path else DEFAULT_QUEUE
    if not p.is_absolute():
        p = root / p
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read rainfall queue {p}: {exc}") from exc
    states = raw.get("states")
    if not isinstance(states, list) or not states or not all(isinstance(s, str) and s.strip() == s and s
                                                              for s in states):
        raise ConfigError("queue 'states' must be a non-empty list of exact state names")
    if len({s.casefold() for s in states}) != len(states):
        raise ConfigError("queue 'states' contains duplicates")
    start = date.fromisoformat(raw.get("start", "2020-01-01"))
    end_setting = str(raw.get("end", "last_completed_month"))
    end = resolve_end(end_setting, today or date.today())
    if end < start:
        raise ConfigError(f"collection end {end} is before start {start}")
    return Queue(path=p, raw=raw, states=states, start=start, end=end, end_setting=end_setting,
                 progress_file=inside_root(root, raw.get("progress_file", "data/audit/rainfall_four_state_progress.json")),
                 summary_file=inside_root(root, raw.get("summary_file", "data/audit/rainfall_four_state_summary.json")),
                 approval=raw.get("live_collection_approval") or {})


def load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))
