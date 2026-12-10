"""Configuration loading and project paths for the NWDP pipeline."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "nwdp_bulk.json"
CODE_VERSION = "nwdp-bulk-0.1.6"


class ConfigError(ValueError):
    pass


@dataclass
class Settings:
    raw: dict
    path: Path
    sha256: str
    root: Path

    def p(self, key: str) -> Path:
        v = Path(self.raw["paths"][key])
        return v if v.is_absolute() else self.root / v

    @property
    def target_start(self) -> date:
        return date.fromisoformat(self.raw["target_period"]["start"])

    @property
    def pilot_states(self) -> list[str]:
        return list(self.raw["pilot_states"])

    @property
    def dl(self) -> dict:
        return self.raw["download"]


def load(path: Path | None = None, root: Path | None = None) -> Settings:
    path = Path(path or DEFAULT_CONFIG)
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))
    if raw.get("schema") != "aquaviz-nwdp-bulk-1":
        raise ConfigError(f"unexpected schema {raw.get('schema')!r}")
    hosts = raw["source"]["allowed_hosts"]
    if hosts != ["nwdp.nwic.gov.in"]:
        raise ConfigError("source.allowed_hosts must be exactly ['nwdp.nwic.gov.in'] (official portal only)")
    if int(raw["download"]["max_concurrent_downloads"]) != 1:
        raise ConfigError("max_concurrent_downloads must be 1: downloads run one at a time (no download floods)")
    date.fromisoformat(raw["target_period"]["start"])
    return Settings(raw, path, hashlib.sha256(data).hexdigest(), Path(root or PROJECT_ROOT))
