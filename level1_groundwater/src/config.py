"""Load and validate config/groundwater.json; keep every writable path inside the project."""
from __future__ import annotations

import hashlib
import json
import urllib.parse
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "groundwater.json"
PROJECT_CONFIG = PROJECT_ROOT / "config" / "project.json"


class ConfigError(ValueError):
    """The configuration is invalid or unsafe."""


class UnsafePathError(ConfigError):
    """A writable path would fall outside the project or inside a read-only legacy folder."""


def _resolved(p: Path) -> Path:
    return Path(p).expanduser().resolve(strict=False)


def _is_within(child: Path, parent: Path) -> bool:
    try:
        _resolved(child).relative_to(_resolved(parent))
        return True
    except ValueError:
        return False


def legacy_roots(project_cfg: dict | None = None) -> list[Path]:
    """Read-only legacy folders from config/project.json (plus the Recycle Bin copy noted there)."""
    if project_cfg is None:
        try:
            project_cfg = json.loads(PROJECT_CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            project_cfg = {}
    roots = [Path(p) for p in project_cfg.get("read_only_references", [])]
    for note in (project_cfg.get("read_only_reference_notes") or {}).values():
        for token in str(note).split():
            if "$RECYCLE.BIN" in token:
                roots.append(Path(token.strip(".,;")))
    for fixed in ("E:/Aqua", "E:/classification model", "E:/MODEL"):
        if Path(fixed) not in roots:
            roots.append(Path(fixed))
    return roots


def ensure_writable(path: Path, project_root: Path = PROJECT_ROOT, legacy: list[Path] | None = None) -> Path:
    """Return the absolute path if it is safe to write, else raise UnsafePathError."""
    p = _resolved(path if Path(path).is_absolute() else project_root / path)
    if not _is_within(p, project_root):
        raise UnsafePathError(f"refusing to write outside {project_root}: {p}")
    for root in legacy if legacy is not None else legacy_roots():
        if _is_within(p, root):
            raise UnsafePathError(f"refusing to write inside read-only legacy folder {root}: {p}")
    return p


@dataclass(frozen=True)
class Profile:
    name: str
    request_budget: int | None
    checkpoint_path: Path
    raw_dir: Path
    processed_dir: Path
    audit_dir: Path
    requires_m3_authorization: bool


@dataclass(frozen=True)
class GroundwaterConfig:
    raw: dict
    sha256: str
    path: Path
    project_root: Path = PROJECT_ROOT
    profiles: dict[str, Profile] = field(default_factory=dict)
    alias_entries: list = field(default_factory=list)   # from geography.request_alias_file (validated)
    alias_sha256: str | None = None

    # convenience accessors
    @property
    def source(self) -> dict:
        return self.raw["source"]

    @property
    def collection(self) -> dict:
        return self.raw["collection"]

    @property
    def network(self) -> dict:
        return self.raw["network"]

    @property
    def dataset_code(self) -> str:
        return self.raw["dataset_code"]

    @property
    def request_aliases(self) -> list[dict]:
        """All recorded alias entries; only status VERIFIED ones may suppress a request.

        They live in a separate evidence file (``geography.request_alias_file``) so the collector config
        itself names no state, district or agency.
        """
        return list(self.alias_entries)

    @property
    def config_version(self) -> str:
        return self.raw["config_version"]

    @property
    def log_dir(self) -> Path:
        return ensure_writable(Path(self.raw["log_dir"]), self.project_root)

    def start_date(self) -> date:
        return date.fromisoformat(self.collection["start_date"])

    def end_date(self, today: date | None = None) -> date:
        """Configured end date, never later than the execution date."""
        today = today or date.today()
        raw = self.collection["end_date"]
        end = today if raw == "today" else date.fromisoformat(raw)
        return min(end, today)

    def profile(self, name: str) -> Profile:
        if name not in self.profiles:
            raise ConfigError(f"unknown profile {name!r}; known: {sorted(self.profiles)}")
        return self.profiles[name]


REQUIRED = {
    "source": ["base_url", "data_endpoint", "data_method", "master_endpoints", "allowed_hosts"],
    "collection": ["start_date", "end_date", "window_months", "min_window_days", "page_size", "max_page_size",
                   "max_pages_per_window", "empty_confirm_attempts", "state_filters", "district_filters",
                   "agency_filters"],
    "network": ["request_timeout_sec", "max_retries", "retry_limit_per_window", "backoff_base_sec",
                "backoff_max_sec", "requests_per_second", "circuit_breaker_threshold",
                "circuit_breaker_cooldown_sec"],
}


def validate(raw: dict, project_root: Path = PROJECT_ROOT, legacy: list[Path] | None = None) -> dict[str, Profile]:
    for section, keys in REQUIRED.items():
        if section not in raw:
            raise ConfigError(f"missing section {section!r}")
        missing = [k for k in keys if k not in raw[section]]
        if missing:
            raise ConfigError(f"{section}: missing {missing}")
    col, net = raw["collection"], raw["network"]
    if date.fromisoformat(col["start_date"]) < date(2020, 1, 1):
        raise ConfigError("start_date earlier than the project start 2020-01-01")
    if col["end_date"] != "today":
        date.fromisoformat(col["end_date"])
    if not 1 <= int(col["page_size"]) <= int(col["max_page_size"]) <= 1000:
        raise ConfigError("page_size must be within 1..max_page_size and max_page_size <= 1000 (documented maximum)")
    if int(col["window_months"]) < 1 or int(col["min_window_days"]) < 1 or int(col["max_pages_per_window"]) < 1:
        raise ConfigError("window_months, min_window_days and max_pages_per_window must be >= 1")
    if int(col["empty_confirm_attempts"]) < 1:
        raise ConfigError("empty_confirm_attempts must be >= 1")
    if float(net["requests_per_second"]) <= 0 or float(net["requests_per_second"]) > 2:
        raise ConfigError("requests_per_second must be in (0, 2] (conservative pacing)")
    inline = float(net.get("max_inline_retry_wait_sec", 120.0))
    if not 0 <= inline <= 3600:
        raise ConfigError("max_inline_retry_wait_sec must be within 0..3600 (longer delays are deferred, not slept)")
    if int(net["max_retries"]) < 0 or int(net["retry_limit_per_window"]) < 1:
        raise ConfigError("max_retries must be >= 0 and retry_limit_per_window >= 1 (retries are bounded)")
    if float(net.get("uncertain_attempt_cooldown_sec", 900.0)) < 0:
        raise ConfigError("uncertain_attempt_cooldown_sec must be >= 0")
    geo_cfg = raw.get("geography", {})
    if "verified_request_aliases" in geo_cfg:
        raise ConfigError("geography.verified_request_aliases belongs in the file named by geography.request_alias_file")
    if not raw["source"]["base_url"].startswith("https://"):
        raise ConfigError("base_url must be HTTPS")
    host = urllib.parse.urlsplit(raw["source"]["base_url"]).hostname or ""
    if host.lower() not in {h.lower() for h in raw["source"].get("allowed_hosts", [])}:
        raise ConfigError(f"base_url host {host!r} is not in source.allowed_hosts")
    text = json.dumps(raw).lower()
    for marker in ("password", "api_key", "apikey", "secret", "token\""):
        if marker in text:
            raise ConfigError(f"configuration appears to contain a credential field ({marker})")
    profiles = {}
    for name, p in raw.get("profiles", {}).items():
        budget = p.get("request_budget")
        if budget is not None and int(budget) < 0:
            raise ConfigError(f"profile {name}: negative budget")
        profiles[name] = Profile(
            name=name,
            request_budget=None if budget is None else int(budget),
            checkpoint_path=ensure_writable(Path(p["checkpoint_path"]), project_root, legacy),
            raw_dir=ensure_writable(Path(p["raw_dir"]), project_root, legacy),
            processed_dir=ensure_writable(Path(p["processed_dir"]), project_root, legacy),
            audit_dir=ensure_writable(Path(p["audit_dir"]), project_root, legacy),
            requires_m3_authorization=bool(p.get("requires_m3_authorization", True)),
        )
    if "sample" not in profiles or profiles["sample"].request_budget is None:
        raise ConfigError("a 'sample' profile with a finite request_budget is required")
    paths = [pr.checkpoint_path for pr in profiles.values()]
    if len(set(paths)) != len(paths):
        raise ConfigError("profiles must not share a checkpoint")
    ensure_writable(Path(raw["log_dir"]), project_root, legacy)
    return profiles


ALIAS_STATUSES = ("VERIFIED", "UNVERIFIED", "REJECTED")


def validate_aliases(entries: list) -> None:
    """Request-alias evidence (M2 correction, Codex defect 10).

    Only an entry with status VERIFIED may suppress a request. It must name its exact geographic
    scope (state and agency as the source spells them), the source-spelled district variants, the
    variant kept as canonical, and the archived attempt UIDs that prove the variants return the
    same data.
    """
    if not isinstance(entries, list):
        raise ConfigError("request aliases must be a list")
    for i, e in enumerate(entries):
        for k in ("state", "agency", "district_variants", "canonical", "status", "evidence_attempt_uids", "scope"):
            if k not in e:
                raise ConfigError(f"request alias [{i}]: missing {k!r}")
        if e["status"] not in ALIAS_STATUSES:
            raise ConfigError(f"request alias [{i}]: status must be one of {ALIAS_STATUSES}")
        variants = e["district_variants"]
        if not isinstance(variants, list) or len(variants) < 2 or e["canonical"] not in variants:
            raise ConfigError(f"request alias [{i}]: needs >= 2 variants including the canonical one")
        if e["status"] == "VERIFIED" and len(e["evidence_attempt_uids"]) < 2:
            raise ConfigError(f"request alias [{i}]: VERIFIED needs archived evidence for each variant")


def load_config(path: Path | None = None, project_root: Path = PROJECT_ROOT,
                legacy: list[Path] | None = None) -> GroundwaterConfig:
    path = Path(path or DEFAULT_CONFIG)
    data = path.read_bytes()
    raw = json.loads(data.decode("utf-8"))
    profiles = validate(raw, project_root, legacy)
    entries, alias_sha = load_alias_file(raw, project_root)
    return GroundwaterConfig(raw=raw, sha256=hashlib.sha256(data).hexdigest(), path=path,
                             project_root=project_root, profiles=profiles, alias_entries=entries, alias_sha256=alias_sha)


def load_alias_file(raw: dict, project_root: Path = PROJECT_ROOT) -> tuple[list, str | None]:
    """Read and validate the request-alias evidence file (read-only; must be inside the project)."""
    rel = raw.get("geography", {}).get("request_alias_file")
    if not rel:
        return [], None
    p = _resolved(Path(rel) if Path(rel).is_absolute() else project_root / rel)
    if not _is_within(p, project_root):
        raise ConfigError(f"geography.request_alias_file must be inside {project_root}: {p}")
    try:
        data = p.read_bytes()
        doc = json.loads(data.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read geography.request_alias_file {p}: {exc}") from exc
    entries = doc.get("aliases") if isinstance(doc, dict) else None
    if entries is None:
        raise ConfigError(f"{p}: expected an object with an 'aliases' list")
    validate_aliases(entries)
    return list(entries), hashlib.sha256(data).hexdigest()


def m3_authorized(project_cfg_path: Path = PROJECT_CONFIG) -> tuple[bool, str]:
    """Nationwide collection needs M3 IN PROGRESS in config/project.json (set only on user authorization)."""
    try:
        cfg = json.loads(Path(project_cfg_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"cannot read project config: {exc}"
    status = {m["id"]: m["status"] for m in cfg.get("milestones", [])}
    if status.get("M3") != "IN PROGRESS":
        return False, f"M3 status is {status.get('M3')!r}, not 'IN PROGRESS'"
    return True, "M3 IN PROGRESS"


def as_dict(obj: Any) -> Any:
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {k: as_dict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [as_dict(v) for v in obj]
    return obj
