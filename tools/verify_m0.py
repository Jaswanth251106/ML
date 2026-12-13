"""AquaViz M0 foundation verifier.

Standard library only. Read-only: it never writes project files, never deletes anything and
never accesses the network. It may run local `git check-ignore` / `git remote` and ask the
project virtual environment's interpreter for its version.

Usage:
    .venv\\Scripts\\python.exe tools\\verify_m0.py [--json]

Exit codes: 0 = PASS, 1 = FAIL, 2 = BLOCKED.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ROOT = Path("E:/classification")
LEGACY_ROOTS = (Path("E:/Aqua"), Path("E:/classification model"), Path("E:/MODEL"))

REQUIRED_FILES = (
    "AGENTS.md", "CLAUDE.md", "README.md", "PROJECT_SCOPE.md", "MILESTONES.md",
    "DATA_POLICY.md", "pyproject.toml", ".gitignore", ".vscode/settings.json",
    "config/project.json", "docs/handoffs/HANDOFF_TEMPLATE.md",
    "docs/handoffs/M0_implementation_report.md",
    "docs/decisions/ADR-0001-workspace-and-boundaries.md",
    "docs/decisions/ADR-0002-workspace-local-python.md",
    "level1_groundwater/README.md", "level2_rainfall/README.md",
    "level3_evapotranspiration/README.md", "gec_labels/README.md",
    "model3_classification/README.md", "tools/verify_m0.py",
)
REQUIRED_DIRS = (
    ".vscode", "config", "docs/architecture", "docs/decisions", "docs/handoffs",
    "docs/milestone_reports",
    "level1_groundwater/src", "level1_groundwater/tests",
    "level2_rainfall/src", "level2_rainfall/tests",
    "level3_evapotranspiration/src", "level3_evapotranspiration/tests",
    "gec_labels/src", "gec_labels/tests",
    "model3_classification/src", "model3_classification/tests", "model3_classification/experiments",
    "data/raw/groundwater", "data/raw/rainfall", "data/raw/evapotranspiration",
    "data/raw/gec_labels", "data/processed", "data/checkpoints", "data/audit",
    "models", "logs", "tools",
)
MILESTONES = (
    ("M0", "Project Foundation"),
    ("M1", "Existing Code and Data Reuse"),
    ("M2", "Groundwater Collector Development"),
    ("M3", "Nationwide Groundwater Collection"),
    ("M4", "Nationwide Rainfall Collection"),
    ("M5", "Nationwide Evapotranspiration Collection"),
    ("M6", "Official GEC Label Collection"),
    ("M7", "Geographic and Assessment-Unit Matching"),
    ("M8", "Cleaning and Feature Engineering"),
    ("M9", "Baseline Classification Training"),
    ("M10", "Model Improvement"),
    ("M11", "Independent Model Validation"),
    ("M12", "Model Packaging and Integration"),
)
ALLOWED_STATUSES = {"NOT STARTED", "IN PROGRESS", "BLOCKED", "REVIEW PENDING", "COMPLETED"}
M0_ALLOWED = {"IN PROGRESS", "REVIEW PENDING", "COMPLETED"}
TARGET_CLASSES = ["Safe", "Semi-Critical", "Critical", "Over-Exploited"]
INPUTS = {"groundwater_level", "rainfall", "evapotranspiration"}
REQUIRED_CONFIG_KEYS = (
    "schema_version", "project_name", "root_directory", "objective", "geographic_scope",
    "temporal_scope", "target_classes", "environmental_inputs", "label_source",
    "collection_stages", "paths", "read_only_references", "current_milestone",
    "collection_status", "training_status", "milestones",
)
# Each collection stage: exact milestone and exact raw-data destination.
EXPECTED_STAGES = {
    "level1_groundwater": ("M3", "data/raw/groundwater"),
    "level2_rainfall": ("M4", "data/raw/rainfall"),
    "level3_evapotranspiration": ("M5", "data/raw/evapotranspiration"),
    "gec_labels": ("M6", "data/raw/gec_labels"),
}
# Path keys that must exist with exactly these values (keeps datasets and outputs separated).
EXPECTED_PATHS = {
    "raw_groundwater": "data/raw/groundwater",
    "raw_rainfall": "data/raw/rainfall",
    "raw_evapotranspiration": "data/raw/evapotranspiration",
    "raw_gec_labels": "data/raw/gec_labels",
    "processed": "data/processed",
    "checkpoints": "data/checkpoints",
    "audit": "data/audit",
    "models": "models",
    "logs": "logs",
    "level1_code": "level1_groundwater",
    "level2_code": "level2_rainfall",
    "level3_code": "level3_evapotranspiration",
    "gec_labels_code": "gec_labels",
    "model3_code": "model3_classification",
}
# Folders that must hold no observations, checkpoints or model artifacts at M0.
DATA_AREAS = ("data", "models", "logs")
PLACEHOLDERS = {".gitkeep", "README.md"}
DATA_EXTENSIONS = {".sqlite", ".sqlite3", ".db", ".parquet", ".feather", ".jsonl", ".csv",
                   ".nc", ".h5", ".hdf5", ".joblib", ".pkl", ".pickle", ".pt", ".pth", ".onnx"}
# .python313 is the workspace-local base interpreter for .venv (git-ignored, not project code).
LOCAL_PYTHON = ".python313"
# .venv_geo is the isolated geometry environment (shapely/pyproj; git-ignored third-party packages, like .venv).
GEO_VENV = ".venv_geo"
# .venv_ml is the isolated ML environment (scikit-learn, FastAPI, nbconvert; git-ignored third-party packages,
# operator-approved in Levels 3, 5 and 6). Exempt like .venv and .venv_geo (ADR-0018 amendment, Level 7A).
ML_VENV = ".venv_ml"
# .venv_graphify is the git-ignored environment of the graphify tool (third-party packages, not project code).
# Exempt exactly like .venv_ml (operator ruling, ALL-INDIA final audit decisions, 2026-12-12).
GRAPHIFY_VENV = ".venv_graphify"
SKIP_DIRS = {".venv", GEO_VENV, ML_VENV, GRAPHIFY_VENV, ".git", "__pycache__", LOCAL_PYTHON}
# ADR-0018 (Level 1 remediation): once collection has started (collection_status not NOT STARTED and M3 started),
# collected data may live anywhere under the git-ignored data/ and logs/ trees and in the git-ignored top-level
# data_backup/ (validated checkpoint backups) and Manual/ (manual portal downloads). check_gitignore proves these
# areas are ignored. Model artifacts stay forbidden everywhere while training has not started; models/ may hold
# only small plan files; data files in any other folder and executables anywhere are still reported.
POST_COLLECTION_TREES = ("data", "logs")
POST_COLLECTION_EXTRA_ROOTS = ("data_backup", "Manual")
MODEL_ARTIFACT_SUFFIXES = {".joblib", ".pkl", ".pickle", ".pt", ".pth", ".onnx", ".ckpt", ".safetensors"}
MODEL_PLAN_SUFFIXES = {".json", ".md", ".csv", ".txt"}
COLLECTION_MILESTONES = ("M3", "M4", "M5")
# ADR-0018 amendment (Level 7A, training phase): training_status is derived from M9-M12 like collection_status from
# M3-M5. Once training has started (consistent config), model artifacts are allowed ONLY as the packaged model's
# exact files (and model.joblib must match the SHA-256 in its metadata.json), the git-ignored Colab demo bundle may
# hold its copies, and small report tables may live under reports/. Everything else stays forbidden.
TRAINING_MILESTONES = ("M9", "M10", "M11", "M12")
MODEL_PACKAGE_DIR = "models/model3_h12_v1"
# Level 7E: the v2 package (persistence + change-risk score) follows the same three-file rule.
MODEL_PACKAGE_DIRS = ("models/model3_h12_v1", "models/model3_h12_v2")
MODEL_PACKAGE_FILES = ("model.joblib", "metadata.json", "MODEL_CARD.md")
# ALL-INDIA Level 5: the tiered v3 package. Its exact files; TIER_A_model.joblib must match metadata tiers.A. The
# only other copies allowed are the estimator that wrote the frozen 2026 predictions (git-ignored data/) and the
# git-ignored Colab demo copy, both byte-identical to the packaged model.
V3_PACKAGE_DIR = "models/model3_allindia_v3"
V3_PACKAGE_FILES = ("TIER_A_model.joblib", "metadata.json", "MODEL_CARD.md", "units.csv", "golden_requests.json")
V3_MODEL_COPIES = ("data/processed/allindia/prospective_2026/TIER_A_model.joblib", "demo_bundle/model/TIER_A_model.joblib")
# API v3.1.0 (operator-approved): the Hugging Face Space folder carries the v3 package, byte-identical files only.
V3_SPACE_DIR = "deploy/hf_space/" + V3_PACKAGE_DIR
DEMO_BUNDLE_ROOT = "demo_bundle"
REPORT_TABLE_SUFFIXES = {".csv"}
M0_VERIFICATION_REPORT = "docs/milestone_reports/M0_verification_report.md"
# After M0 (decision recorded in docs/decisions/ADR-0003-milestone-aware-foundation-checks.md):
# a milestone that has started may write small audit reports under data/audit/m<N>/, and
# execution logs may exist under logs/. Raw data, checkpoints and models remain forbidden.
AUDIT_REPORT_SUFFIXES = {".csv", ".json", ".md"}
LOG_SUFFIXES = {".log", ".txt"}
REPORT_FILE_MAX_BYTES = 25 * 1024 * 1024
SHARED_BEGIN, SHARED_END = "<!-- SHARED-RULES:BEGIN -->", "<!-- SHARED-RULES:END -->"
# ADR-0004: once M2 has started, its bounded live-sample outputs (sample profile of
# config/groundwater.json, at most 30 requests) may exist in exactly these places. Nationwide
# collection paths (data/raw/groundwater/collection, data/checkpoints/groundwater.sqlite) stay forbidden.
M2_SAMPLE_DIRS = {
    "data/raw/groundwater/m2_sample/": {".body", ".json"},
    "data/processed/groundwater/m2_sample/": {".csv", ".json"},
}
M2_SAMPLE_FILES = {"data/checkpoints/groundwater_m2_sample.sqlite"}
M2_SAMPLE_MAX_TOTAL_BYTES = 200 * 1024 * 1024
# ADR-0012 (M3 integration; applies ADR-0009's proposal): once M3 has started (current milestone >= M3,
# M3 not NOT STARTED), nationwide collection outputs may exist in exactly these places. Same rules as
# level1_groundwater/src/m3_paths.py. Transient SQLite files (-journal, -wal, -shm, .lock) stay reported:
# run this verifier after collection invocations end. Before M3 starts none of this is allowed.
M3_COLLECTION_DIRS = {
    "data/raw/groundwater/collection/": {".body", ".json"},
    "data/processed/groundwater/collection/": {".csv", ".json"},
}
M3_REVISIT_DIR_RE = re.compile(r"^data/raw/groundwater/revisit/R(0[1-9]|[1-9][0-9])/")
M3_REVISIT_SUFFIXES = {".body", ".json"}
M3_CHECKPOINT_FILES = {"data/checkpoints/groundwater.sqlite"}
M3_REVISIT_CHECKPOINT_RE = re.compile(r"^data/checkpoints/groundwater_revisit_R(0[1-9]|[1-9][0-9])\.sqlite$")
# Codex M0 finding H3 (2026-12-03): generated planning bundles (plan_m3.py --out) may hold exactly their
# five documented deliverables; any other name, type or nested path in such a folder is reported.
GENERATED_BUNDLE_PARENT = "docs/architecture/m3_planning/"
GENERATED_BUNDLE_PREFIX = "dry_run"
GENERATED_BUNDLE_FILES = {"collection_manifest.json", "coverage_matrix.json", "discovery_tasks.json",
                          "dry_run_report.md", "dry_run_summary.json"}
GENERATED_BUNDLE_MAX_BYTES = 25 * 1024 * 1024
# Executables and scripts have no place in this project outside the skipped interpreter folders.
EXECUTABLE_SUFFIXES = {".exe", ".dll", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".wsf", ".hta",
                       ".msi", ".scr", ".cpl", ".sys", ".jar", ".lnk", ".so", ".dylib", ".pyd"}

PASS, WARN, FAIL, BLOCKED = "PASS", "WARN", "FAIL", "BLOCKED"


# ---------------------------------------------------------------- pure checks (unit-tested)

def same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def is_within(child: Path, parent: Path) -> bool:
    child = Path(os.path.normcase(os.path.abspath(child)))
    parent = Path(os.path.normcase(os.path.abspath(parent)))
    return child == parent or parent in child.parents


def link_components(root: Path, rel: Path) -> list[str]:
    """Existing components of root/rel that are symlinks or junctions."""
    found, current = [], root
    for part in rel.parts:
        current = current / part
        if not current.exists() and not current.is_symlink():
            break
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            found.append(str(current))
    return found


def check_config_path(root: Path, value: str, legacy=LEGACY_ROOTS) -> list[str]:
    """A config path must be relative, resolve inside root and not reach a legacy folder."""
    errors = []
    if not isinstance(value, str) or not value.strip():
        return [f"path {value!r} is empty or not a string"]
    rel = Path(value)
    if rel.is_absolute() or rel.drive or value.startswith(("/", "\\")):
        errors.append(f"path {value!r} must be relative to the project root")
        return errors
    if ".." in rel.parts:
        errors.append(f"path {value!r} must not contain '..'")
    target = root / rel
    resolved = target.resolve(strict=False)
    if not is_within(resolved, root.resolve()):
        errors.append(f"path {value!r} resolves outside the project root ({resolved})")
    for old in legacy:
        if is_within(resolved, old):
            errors.append(f"path {value!r} resolves into read-only legacy folder {old}")
    links = link_components(root, rel)
    if links:
        errors.append(f"path {value!r} passes through a symlink/junction: {links}")
    return errors


def milestone_index(mid) -> int:
    """'M7' -> 7; anything that is not a registered milestone id -> -1."""
    ids = [m for m, _ in MILESTONES]
    return ids.index(mid) if mid in ids else -1


def validate_milestones(milestones, current: str = "M0") -> list[str]:
    """Milestones up to `current` may have progressed; every later one must be NOT STARTED."""
    errors = []
    if not isinstance(milestones, list):
        return ["milestones must be a list"]
    got = [(m.get("id"), m.get("name")) for m in milestones if isinstance(m, dict)]
    if got != list(MILESTONES):
        errors.append(f"milestones must be exactly M0..M12 with the registered names; got {got}")
    cur = milestone_index(current)
    if cur < 0:
        return errors + [f"current milestone {current!r} is not a registered milestone id"]
    for m in milestones:
        if not isinstance(m, dict):
            errors.append(f"milestone entry {m!r} is not an object")
            continue
        status, idx = m.get("status"), milestone_index(m.get("id"))
        if status not in ALLOWED_STATUSES:
            errors.append(f"{m.get('id')}: invalid status {status!r}")
        elif m.get("id") == "M0" and status not in M0_ALLOWED:
            errors.append(f"M0: status {status!r} is not valid after M0 implementation")
        elif idx > cur and status != "NOT STARTED":
            errors.append(f"{m.get('id')}: must be NOT STARTED while the current milestone is {current} "
                          f"(found {status!r})")
        elif idx == cur and cur > 0 and status == "NOT STARTED":
            errors.append(f"{m.get('id')}: is the current milestone but is NOT STARTED")
    return errors


def validate_config(cfg, root: Path) -> list[str]:
    """Structural and semantic validation of config/project.json. Never raises."""
    if not isinstance(cfg, dict):
        return [f"config root must be a JSON object (found {type(cfg).__name__})"]
    errors = [f"missing key: {k}" for k in REQUIRED_CONFIG_KEYS if k not in cfg]
    if errors:
        return errors
    try:
        return _validate_config_fields(cfg, root)
    except (TypeError, AttributeError, ValueError, KeyError) as exc:
        return [f"config has a value of the wrong type or shape: {type(exc).__name__}: {exc}"]


def _validate_config_fields(cfg: dict, root: Path) -> list[str]:
    errors: list[str] = []
    if cfg["schema_version"] != 1:
        errors.append("schema_version must be 1")
    if not same_path(Path(cfg["root_directory"]), root):
        errors.append(f"root_directory {cfg['root_directory']!r} does not match project root {root}")
    if cfg["target_classes"] != TARGET_CLASSES:
        errors.append(f"target_classes must be {TARGET_CLASSES}")
    if set(cfg["environmental_inputs"]) != INPUTS or len(cfg["environmental_inputs"]) != 3:
        errors.append(f"environmental_inputs must be {sorted(INPUTS)}")
    geo = cfg["geographic_scope"]
    if not isinstance(geo, dict) or geo.get("country") != "India":
        errors.append("geographic_scope.country must be India")
    temporal = cfg["temporal_scope"]
    try:
        start = date.fromisoformat(temporal["collection_start_date"])
        if start != date(2020, 1, 1):
            errors.append("collection_start_date must be 2020-01-01")
    except (KeyError, TypeError, ValueError):
        errors.append("temporal_scope.collection_start_date must be an ISO date")
    if not isinstance(temporal, dict) or temporal.get("collection_end_date") != "LATEST_AVAILABLE":
        errors.append("collection_end_date must be LATEST_AVAILABLE (no assumed common end date)")
    expected_collection = expected_collection_status(cfg["milestones"])
    if cfg["collection_status"] != expected_collection:
        errors.append(f"collection_status must be {expected_collection!r}, derived from the collection milestones "
                      f"{list(COLLECTION_MILESTONES)} (found {cfg['collection_status']!r}; ADR-0018)")
    expected_training = expected_training_status(cfg["milestones"])
    if cfg["training_status"] != expected_training:
        errors.append(f"training_status must be {expected_training!r}, derived from the training milestones "
                      f"{list(TRAINING_MILESTONES)} (found {cfg['training_status']!r}; ADR-0018 amendment)")
    if milestone_index(cfg["current_milestone"]) < 0:
        errors.append(f"current_milestone {cfg['current_milestone']!r} must be a registered milestone id")
    label = cfg["label_source"]
    if not isinstance(label, dict):
        errors.append("label_source must be an object")
    else:
        if "official" not in str(label.get("name", "")).lower() or "gec" not in str(label.get("name", "")).lower():
            errors.append("label_source.name must identify the official GEC assessment")
        if label.get("status") not in ("NOT VERIFIED", "VERIFIED"):
            errors.append("label_source.status must be NOT VERIFIED or VERIFIED")
    paths = cfg["paths"]
    if not isinstance(paths, dict) or not paths:
        errors.append("paths must be a non-empty object")
        paths = {}
    for name, value in paths.items():
        errors.extend(f"paths.{name}: {e}" for e in check_config_path(root, value))
    for name, expected in EXPECTED_PATHS.items():
        if paths.get(name) != expected:
            errors.append(f"paths.{name} must be {expected!r} (found {paths.get(name)!r})")
    stages = cfg["collection_stages"]
    if not isinstance(stages, list) or not all(isinstance(s, dict) for s in stages):
        errors.append("collection_stages must be a list of objects")
        stages = []
    ids = [s.get("id") for s in stages]
    if sorted(map(str, ids)) != sorted(EXPECTED_STAGES) or len(ids) != len(set(ids)):
        errors.append(f"collection_stages must be exactly {sorted(EXPECTED_STAGES)} (found {ids})")
    milestone_status = ({m.get("id"): m.get("status") for m in cfg["milestones"] if isinstance(m, dict)}
                        if isinstance(cfg["milestones"], list) else {})
    for stage in stages:
        sid = stage.get("id")
        # ADR-0018: a stage's status is its milestone's status (NOT STARTED at M0, when nothing has started)
        want = milestone_status.get(stage.get("milestone"), "NOT STARTED")
        if stage.get("status") != want:
            errors.append(f"collection stage {sid}: status must equal its milestone's status {want!r} "
                          f"(found {stage.get('status')!r})")
        errors.extend(f"collection stage {sid}: {e}"
                      for e in check_config_path(root, stage.get("data_dir")))
        if sid in EXPECTED_STAGES:
            milestone, data_dir = EXPECTED_STAGES[sid]
            if stage.get("milestone") != milestone:
                errors.append(f"collection stage {sid}: milestone must be {milestone}")
            if stage.get("data_dir") != data_dir:
                errors.append(f"collection stage {sid}: data_dir must be {data_dir!r} "
                              f"(found {stage.get('data_dir')!r})")
    refs = cfg["read_only_references"]
    if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
        errors.append("read_only_references must be a list of strings")
    else:
        for r in refs:
            if is_within(Path(r), root) or is_within(root, Path(r)):
                errors.append(f"read-only reference {r!r} overlaps the project root")
        missing = [str(old) for old in LEGACY_ROOTS if not any(same_path(Path(r), old) for r in refs)]
        if missing:
            errors.append(f"read_only_references must protect every legacy folder; missing {missing}")
    errors.extend(validate_milestones(cfg["milestones"], cfg["current_milestone"]))
    text = json.dumps(cfg).lower()
    for marker in ("api_key", "apikey", "password", "token", "secret", "@"):
        if marker in text:
            errors.append(f"config contains a possible credential or personal data marker: {marker!r}")
    return errors


def parse_milestones_md(text: str) -> dict[str, tuple[str, str]]:
    """Map milestone id -> (name, status) from '## Mx — Name' sections and their Status line."""
    result: dict[str, tuple[str, str]] = {}
    sections = re.split(r"^## ", text, flags=re.M)[1:]
    for section in sections:
        head = re.match(r"(M\d+)\s+[—-]\s+(.+)", section.splitlines()[0])
        status = re.search(r"^- \*\*Status:\*\*\s*(.+?)\s*$", section, flags=re.M)
        if head:
            result[head.group(1)] = (head.group(2).strip(), status.group(1).strip() if status else "")
    return result


def parse_milestone_table(text: str) -> dict[str, tuple[str, str]]:
    rows = re.findall(r"^\|\s*(M\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$", text, flags=re.M)
    return {mid: (name, status) for mid, name, status in rows}


def compare_milestone_docs(text: str, cfg_milestones) -> list[str]:
    errors = []
    expected = {m["id"]: (m["name"], m["status"]) for m in cfg_milestones}
    for label, parsed in (("sections", parse_milestones_md(text)), ("table", parse_milestone_table(text))):
        if parsed != expected:
            diff = {k: (parsed.get(k), expected.get(k)) for k in set(parsed) | set(expected)
                    if parsed.get(k) != expected.get(k)}
            errors.append(f"MILESTONES.md {label} disagree with config (md, config): {diff}")
    return errors


def shared_rules_block(text: str) -> str | None:
    start, end = text.find(SHARED_BEGIN), text.find(SHARED_END)
    if start < 0 or end < 0 or end < start:
        return None
    return text[start + len(SHARED_BEGIN):end].replace("\r\n", "\n").strip()


def walk_files(base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            yield Path(dirpath) / name


def allowed_report_areas(root: Path) -> tuple[set[str], bool]:
    """Audit-report folders (e.g. {'m1'}) and whether run logs are allowed, from config/project.json.

    Strict (nothing allowed) if the config is missing or unreadable, or the project is still at M0.
    A folder data/audit/m<N>/ is allowed once milestone M<N> (N >= 1, N <= current) has started.
    """
    try:
        cfg = json.loads((root / "config" / "project.json").read_text(encoding="utf-8"))
        current = milestone_index(cfg.get("current_milestone"))
        started = {m["id"] for m in cfg["milestones"] if m.get("status") != "NOT STARTED"}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return set(), False
    if current < 1:
        return set(), False
    dirs = {f"m{i}" for i in range(1, current + 1) if f"M{i}" in started}
    return dirs, True


def m2_sample_allowed(root: Path) -> bool:
    """True once M2 has started (current milestone M2 or later, M2 not NOT STARTED) per config/project.json."""
    try:
        cfg = json.loads((root / "config" / "project.json").read_text(encoding="utf-8"))
        current = milestone_index(cfg.get("current_milestone"))
        status = {m["id"]: m.get("status") for m in cfg["milestones"]}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False
    return current >= 2 and status.get("M2") not in (None, "NOT STARTED")


def m3_collection_allowed(root: Path) -> bool:
    """True once M3 has started (current milestone M3 or later, M3 not NOT STARTED) per config/project.json."""
    try:
        cfg = json.loads((root / "config" / "project.json").read_text(encoding="utf-8"))
        current = milestone_index(cfg.get("current_milestone"))
        status = {m["id"]: m.get("status") for m in cfg["milestones"]}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False
    return current >= 3 and status.get("M3") not in (None, "NOT STARTED")


def expected_collection_status(milestones) -> str:
    """ADR-0018: NOT STARTED until M3 has started; COMPLETED only when M3, M4 and M5 are all COMPLETED;
    otherwise IN PROGRESS. Malformed milestones give NOT STARTED (they are reported by validate_milestones)."""
    try:
        st = {m["id"]: m.get("status") for m in milestones}
    except (TypeError, KeyError, AttributeError):
        return "NOT STARTED"
    if st.get("M3") in (None, "NOT STARTED"):
        return "NOT STARTED"
    if all(st.get(m) == "COMPLETED" for m in COLLECTION_MILESTONES):
        return "COMPLETED"
    return "IN PROGRESS"


def expected_training_status(milestones) -> str:
    """ADR-0018 amendment (Level 7A): NOT STARTED until M9 has started; COMPLETED only when M9-M12 are all
    COMPLETED; otherwise IN PROGRESS. Malformed milestones give NOT STARTED."""
    try:
        st = {m["id"]: m.get("status") for m in milestones}
    except (TypeError, KeyError, AttributeError):
        return "NOT STARTED"
    if st.get("M9") in (None, "NOT STARTED"):
        return "NOT STARTED"
    if all(st.get(m) == "COMPLETED" for m in TRAINING_MILESTONES):
        return "COMPLETED"
    return "IN PROGRESS"


def training_started(root: Path) -> bool:
    """True once training is recorded as started: training_status consistent with M9-M12 and not NOT STARTED,
    and M12 (packaging) started. Strict otherwise (model artifacts forbidden everywhere)."""
    try:
        cfg = json.loads((root / "config" / "project.json").read_text(encoding="utf-8"))
        status = {m["id"]: m.get("status") for m in cfg["milestones"]}
        expected = expected_training_status(cfg["milestones"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False
    return (cfg.get("training_status") == expected != "NOT STARTED"
            and status.get("M12") not in (None, "NOT STARTED"))


def model_package_problems(root: Path) -> list[str]:
    """Each packaged model's files must be exactly MODEL_PACKAGE_FILES, and model.joblib must match metadata.json."""
    problems = []
    for pkg in MODEL_PACKAGE_DIRS:
        base = root / pkg
        if not base.is_dir():
            continue
        names = sorted(p.name for p in base.iterdir() if p.is_file())
        extra = [n for n in names if n not in MODEL_PACKAGE_FILES and n not in PLACEHOLDERS]
        if extra:
            problems.append(f"{pkg}: unexpected files {extra}")
        try:
            meta = json.loads((base / "metadata.json").read_text(encoding="utf-8"))
            h = hashlib.sha256((base / meta["model_file"]).read_bytes()).hexdigest()
            if meta.get("model_file") != "model.joblib" or h != meta.get("model_sha256"):
                problems.append(f"{pkg}/model.joblib: SHA-256 differs from metadata.json")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{pkg}: metadata/model unreadable ({type(exc).__name__}: {exc})")
    base = root / V3_PACKAGE_DIR
    if base.is_dir():
        extra = sorted(p.name for p in base.iterdir() if p.is_file() and p.name not in V3_PACKAGE_FILES + tuple(PLACEHOLDERS))
        if extra:
            problems.append(f"{V3_PACKAGE_DIR}: unexpected files {extra}")
        try:
            a = json.loads((base / "metadata.json").read_text(encoding="utf-8"))["tiers"]["A"]
            if a["model_file"] != "TIER_A_model.joblib" or \
                    hashlib.sha256((base / a["model_file"]).read_bytes()).hexdigest() != a["model_sha256"]:
                problems.append(f"{V3_PACKAGE_DIR}/TIER_A_model.joblib: SHA-256 differs from metadata.json")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append(f"{V3_PACKAGE_DIR}: metadata/model unreadable ({type(exc).__name__}: {exc})")
    return problems


def is_v3_model_copy(root: Path, rel: str, path: Path) -> bool:
    return rel in V3_MODEL_COPIES and same_bytes_hash(path, root / V3_PACKAGE_DIR / "TIER_A_model.joblib")


def post_collection_allowed(root: Path) -> bool:
    """True once collection is recorded as started (ADR-0018): config/project.json readable, M3 started and
    collection_status consistent with the collection milestones and not NOT STARTED. Strict otherwise."""
    try:
        cfg = json.loads((root / "config" / "project.json").read_text(encoding="utf-8"))
        status = cfg.get("collection_status")
        expected = expected_collection_status(cfg["milestones"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False
    return m3_collection_allowed(root) and status == expected and status != "NOT STARTED"


def is_m3_collection_path(rel: str) -> bool:
    """An M3 collection output location (see M3_COLLECTION_DIRS); transient SQLite files never are."""
    suffix = Path(rel).suffix.lower()
    if rel in M3_CHECKPOINT_FILES or M3_REVISIT_CHECKPOINT_RE.match(rel):
        return True
    if any(rel.startswith(d) and len(rel) > len(d) and suffix in sfx for d, sfx in M3_COLLECTION_DIRS.items()):
        return True
    return bool(M3_REVISIT_DIR_RE.match(rel)) and suffix in M3_REVISIT_SUFFIXES


def generated_bundle_problems(root: Path) -> list[tuple[str, str]]:
    """Unexpected content in generated planning bundles (docs/architecture/m3_planning/dry_run*/).

    Returns (project-relative path, reason) for every offending file: an unexpected name or type, any
    nested path, a non-regular file, an oversized file, or a deliverable that does not parse.
    """
    base = root / GENERATED_BUNDLE_PARENT
    found: list[tuple[str, str]] = []
    if not base.is_dir():
        return found
    for bundle in sorted(p for p in base.iterdir() if p.name.startswith(GENERATED_BUNDLE_PREFIX)):
        if not bundle.is_dir():
            found.append((bundle.relative_to(root).as_posix(), "a generated bundle must be a folder"))
            continue
        for dirpath, dirnames, filenames in os.walk(bundle):
            here = Path(dirpath)
            for name in filenames:
                path = here / name
                rel = path.relative_to(root).as_posix()
                if here != bundle:
                    found.append((rel, "nested path in a generated bundle"))
                elif name not in GENERATED_BUNDLE_FILES:
                    found.append((rel, "unexpected file in a generated bundle"))
                elif path.is_symlink() or not path.is_file():
                    found.append((rel, "not a regular file"))
                elif path.stat().st_size > GENERATED_BUNDLE_MAX_BYTES:
                    found.append((rel, f"larger than {GENERATED_BUNDLE_MAX_BYTES} bytes"))
                else:
                    try:
                        text = path.read_text(encoding="utf-8")
                        if name.endswith(".json"):
                            json.loads(text)
                    except (OSError, UnicodeDecodeError, ValueError):
                        found.append((rel, "deliverable does not parse"))
            if not filenames and not dirnames and here != bundle:
                found.append((here.relative_to(root).as_posix() + "/", "empty nested folder in a generated bundle"))
    return found


def is_v3_space_file(root: Path, rel: str, path: Path) -> bool:
    folder, _, name = rel.rpartition("/")
    return folder == V3_SPACE_DIR and name in V3_PACKAGE_FILES and same_bytes_hash(path, root / V3_PACKAGE_DIR / name)


def find_unexpected_data_files(root: Path, report_areas: tuple[set[str], bool] | None = None,
                               sample_allowed: bool | None = None, m3_allowed: bool | None = None,
                               post_collection: bool | None = None, training: bool | None = None) -> list[str]:
    """Files that look like collected data, checkpoints or model artifacts, or do not belong at all.

    Placeholders and data/audit/*.schema.json are always allowed. After M0, small report files
    (.csv/.json/.md) under data/audit/m<N>/ of a started milestone, and run logs under logs/,
    are allowed (see allowed_report_areas). M2 sample outputs are allowed once M2 has started and M3
    collection outputs once M3 has started (exact locations only). Anything else under data/, models/
    or logs/ is reported, as are data files elsewhere, executables anywhere, and unexpected content in
    generated planning bundles. After collection has started (ADR-0018, post_collection_allowed) the git-ignored
    data/ and logs/ trees, data_backup/ and Manual/ may hold collected data; model artifacts, data files in other
    folders and executables are still reported.
    """
    audit_dirs, logs_ok = allowed_report_areas(root) if report_areas is None else report_areas
    m2_ok = m2_sample_allowed(root) if sample_allowed is None else sample_allowed
    m3_ok = m3_collection_allowed(root) if m3_allowed is None else m3_allowed
    post_ok = post_collection_allowed(root) if post_collection is None else post_collection
    train_ok = training_started(root) if training is None else training
    m2_total = 0
    found = []
    for area in DATA_AREAS:
        base = root / area
        if not base.is_dir():
            continue
        for path in walk_files(base):
            rel = path.relative_to(root).as_posix()
            if path.name in PLACEHOLDERS:
                if path.name == ".gitkeep" and path.stat().st_size:
                    found.append(rel + " (non-empty placeholder)")
                continue
            if rel.startswith("data/audit/") and path.name.endswith(".schema.json"):
                continue
            parts = rel.split("/")
            small = path.stat().st_size <= REPORT_FILE_MAX_BYTES
            if (len(parts) > 3 and parts[:2] == ["data", "audit"] and parts[2] in audit_dirs
                    and path.suffix.lower() in AUDIT_REPORT_SUFFIXES and small):
                continue
            if logs_ok and parts[0] == "logs" and path.suffix.lower() in LOG_SUFFIXES and small:
                continue
            if m2_ok and (rel in M2_SAMPLE_FILES or any(
                    rel.startswith(d) and path.suffix.lower() in sfx for d, sfx in M2_SAMPLE_DIRS.items())):
                m2_total += path.stat().st_size
                continue
            if m3_ok and is_m3_collection_path(rel):
                continue
            suffix = path.suffix.lower()
            if post_ok and parts[0] in POST_COLLECTION_TREES and suffix not in MODEL_ARTIFACT_SUFFIXES \
                    and suffix not in EXECUTABLE_SUFFIXES:
                continue
            if post_ok and parts[0] == "models" and suffix in MODEL_PLAN_SUFFIXES and small:
                continue
            if train_ok and "/".join(parts[:-1]) in MODEL_PACKAGE_DIRS and parts[-1] in MODEL_PACKAGE_FILES:
                continue                                    # integrity checked by model_package_problems
            if train_ok and ("/".join(parts[:-1]) == V3_PACKAGE_DIR and parts[-1] in V3_PACKAGE_FILES
                             or is_v3_model_copy(root, rel, path)):
                continue                                    # v3 package (checked below) or an identical copy
            found.append(rel)
    if m2_total > M2_SAMPLE_MAX_TOTAL_BYTES:
        found.append(f"M2 sample outputs total {m2_total} bytes > cap {M2_SAMPLE_MAX_TOTAL_BYTES}")
    for path in walk_files(root):
        rel = path.relative_to(root)
        # Compare the exact first path component, not a string prefix
        # (e.g. "database_backup/x.csv" is NOT inside "data").
        if path.suffix.lower() in DATA_EXTENSIONS and rel.parts[0] not in DATA_AREAS:
            suffix = path.suffix.lower()
            small = path.stat().st_size <= REPORT_FILE_MAX_BYTES
            if post_ok and rel.parts[0] in POST_COLLECTION_EXTRA_ROOTS and suffix not in MODEL_ARTIFACT_SUFFIXES:
                pass
            elif train_ok and rel.parts[0] == DEMO_BUNDLE_ROOT and git_ignored(root, rel.as_posix()) and (
                    suffix not in MODEL_ARTIFACT_SUFFIXES or rel.as_posix() == f"{DEMO_BUNDLE_ROOT}/model.joblib"
                    and same_bytes_hash(path, root / MODEL_PACKAGE_DIR / "model.joblib")):
                pass                                        # Level 6 demo copy (git-ignored), model identical
            elif train_ok and git_ignored(root, rel.as_posix()) and is_v3_model_copy(root, rel.as_posix(), path):
                pass                                        # ALL-INDIA v3 demo copy (git-ignored), model identical
            elif train_ok and is_v3_space_file(root, rel.as_posix(), path):
                pass                                        # Space copy of the v3 package, bytes identical
            elif train_ok and rel.parts[0] == "reports" and suffix in REPORT_TABLE_SUFFIXES and small:
                pass                                        # generated report tables (e.g. level3_metrics.csv)
            else:
                found.append(rel.as_posix())
        if path.suffix.lower() in EXECUTABLE_SUFFIXES:
            found.append(rel.as_posix())
    found += [rel for rel, _why in generated_bundle_problems(root)]
    if train_ok:
        found += model_package_problems(root)
    return sorted(set(found))


def same_bytes_hash(a: Path, b: Path) -> bool:
    try:
        return hashlib.sha256(a.read_bytes()).hexdigest() == hashlib.sha256(b.read_bytes()).hexdigest()
    except OSError:
        return False


def compile_sources(root: Path) -> list[str]:
    """Syntax-check every project .py file in memory (no bytecode is written)."""
    errors = []
    for path in walk_files(root):
        if path.suffix == ".py":
            try:
                compile(path.read_text(encoding="utf-8"), str(path), "exec")
            except (SyntaxError, UnicodeDecodeError) as exc:
                errors.append(f"{path.relative_to(root).as_posix()}: {exc}")
    return errors


# Paths that must / must not be ignored by Git (they need not exist).
GIT_MUST_IGNORE = (
    ".venv/Scripts/python.exe", "tools/__pycache__/x.cpython-313.pyc", "x.pyc",
    "data/raw/groundwater/page.json", "data/raw/rainfall/r.csv", "data/raw/gec_labels/l.csv",
    "data/processed/features.csv", "data/checkpoints/collection.sqlite",
    "data/audit/coverage.json", "models/model.joblib", "models/weights.pt",
    "logs/run.log", "logs/requests.jsonl", ".env", ".env.local", "credentials.json",
    ".python313/python.exe", ".python313/Lib/os.py", "data/checkpoints/collection.sqlite-shm",
    "secrets.json", "config/key.pem", "tmp/scratch.txt", "level1_groundwater/out.sqlite",
    # ADR-0018: the post-collection data areas must stay out of Git
    "data_backup/20261210T213657+0530/checkpoints/rainfall.sqlite", "data_backup/x/backup_manifest.json",
    "Manual/gw/export.csv", ".venv_geo/Lib/site-packages/x.py", "data/interim/x.csv", "data/coverage/x.csv",
    "data/checkpoints/rainfall.sqlite-wal", "logs/level1/run.json",
)
GIT_MUST_TRACK = (
    "README.md", "AGENTS.md", "CLAUDE.md", "MILESTONES.md", "DATA_POLICY.md",
    "PROJECT_SCOPE.md", "pyproject.toml", ".gitignore", ".vscode/settings.json",
    "config/project.json", "tools/verify_m0.py", "tools/tests/test_m0_foundation.py",
    "level1_groundwater/src/collector.py", "level1_groundwater/README.md",
    "docs/handoffs/M0_implementation_report.md", "data/raw/groundwater/.gitkeep",
    "data/checkpoints/.gitkeep", "data/audit/coverage.schema.json", "data/README.md",
    "models/.gitkeep", "logs/.gitkeep", ".env.example",
)


ALLOWED_REMOTE = "origin"


def remote_problems(remote_v: str) -> list[str]:
    """ADR-0018 (replaces the M0 "no git remotes" rule): at most one remote, named origin, over https, with no
    credentials embedded in its URL and the same URL for fetch and push. ``remote_v`` is `git remote -v` output."""
    urls: dict[str, set[str]] = {}
    problems = []
    for line in remote_v.splitlines():
        parts = line.split()
        if not parts:
            continue
        if len(parts) != 3 or parts[2] not in ("(fetch)", "(push)"):
            problems.append(f"unparseable remote line: {line!r}")
            continue
        urls.setdefault(parts[0], set()).add(parts[1])
    for name, us in sorted(urls.items()):
        if name != ALLOWED_REMOTE:
            problems.append(f"remote {name!r} is not the recorded remote {ALLOWED_REMOTE!r}")
        if len(us) != 1:
            problems.append(f"remote {name!r} has different fetch and push URLs")
        for u in us:
            if not u.startswith("https://"):
                problems.append(f"remote {name!r} does not use https")
            elif "@" in u.split("://", 1)[1].split("/", 1)[0]:
                problems.append(f"remote {name!r} URL embeds credentials")
    return problems


def git_ignored(root: Path, rel: str) -> bool:
    proc = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", "--no-index", rel],
                          capture_output=True)
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stderr.decode(errors="replace").strip())
    return proc.returncode == 0


def check_gitignore(root: Path) -> list[str]:
    errors = [f"should be ignored but is not: {p}" for p in GIT_MUST_IGNORE if not git_ignored(root, p)]
    errors += [f"should be tracked but is ignored: {p}" for p in GIT_MUST_TRACK if git_ignored(root, p)]
    return errors


# ---------------------------------------------------------------- runner

class Results:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, status: str, check: str, detail: str = ""):
        self.items.append(dict(status=status, check=check, detail=detail))

    def expect(self, ok: bool, check: str, detail_ok: str = "", detail_fail: str = ""):
        self.add(PASS if ok else FAIL, check, detail_ok if ok else detail_fail)

    @property
    def overall(self) -> str:
        statuses = {i["status"] for i in self.items}
        return FAIL if FAIL in statuses else BLOCKED if BLOCKED in statuses else PASS


CONFIG_CHECK = "config structure, paths and statuses"
MILESTONE_CHECK = "MILESTONES.md matches config"


def check_config_file(r: Results, root: Path):
    """Parse and validate config/project.json. Always records a result for both the parse
    and the structure check. Returns the config dict, or None if it is unusable."""
    try:
        cfg = json.loads((root / "config/project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        r.add(FAIL, "config/project.json parses", str(exc))
        r.add(FAIL, CONFIG_CHECK, "not checked: config could not be read or parsed")
        return None
    r.add(PASS, "config/project.json parses", "valid JSON")
    errors = validate_config(cfg, root)
    if errors:
        r.add(FAIL, CONFIG_CHECK, "; ".join(errors))
    else:
        r.add(PASS, CONFIG_CHECK, f"{len(cfg['paths'])} paths inside workspace; stages, labels "
              "and legacy protections as required")
    return cfg if isinstance(cfg, dict) else None


def check_milestone_register(r: Results, root: Path, cfg) -> None:
    """Always records a result for the milestone check, even if the config is unusable."""
    milestones = cfg.get("milestones") if isinstance(cfg, dict) else None
    current = cfg.get("current_milestone", "M0") if isinstance(cfg, dict) else "M0"
    errors = validate_milestones(milestones, current) if milestones is not None else []
    if milestones is None or errors:
        r.add(FAIL, MILESTONE_CHECK, "not checked: config has no valid milestone list"
              + (f" ({'; '.join(errors)})" if errors else ""))
        return
    try:
        text = (root / "MILESTONES.md").read_text(encoding="utf-8")
    except OSError as exc:
        r.add(FAIL, MILESTONE_CHECK, str(exc))
        return
    errors = compare_milestone_docs(text, milestones)
    m0 = next(m["status"] for m in milestones if m["id"] == "M0")
    for m in milestones:
        report = f"docs/milestone_reports/{m['id']}_verification_report.md"
        if m["status"] == "COMPLETED" and not (root / report).is_file():
            errors.append(f"{m['id']} is COMPLETED but the independent verification report "
                          f"{report} does not exist")
    progressed = ", ".join(f"{m['id']} = {m['status']}" for m in milestones if m["status"] != "NOT STARTED")
    r.expect(not errors, MILESTONE_CHECK,
             f"13 milestones; current {current}; {progressed}; later milestones NOT STARTED",
             "; ".join(errors))


def read_pyvenv_cfg(venv: Path) -> dict[str, str]:
    values = {}
    for line in (venv / "pyvenv.cfg").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            values[key.strip().lower()] = value.strip()
    return values


def venv_base_problems(root: Path) -> list[str]:
    """The venv's base interpreter must live inside the workspace, so every agent account
    that can read E:\\classification can start it. A per-user Microsoft Store app-execution
    alias cannot be started from another account or sandbox (Windows error 1920)."""
    venv = root / ".venv"
    try:
        cfg = read_pyvenv_cfg(venv)
    except OSError as exc:
        return [f"cannot read .venv/pyvenv.cfg: {exc}"]
    problems = []
    for key in ("home", "executable"):
        value = cfg.get(key)
        if not value:
            problems.append(f"pyvenv.cfg has no {key}")
            continue
        if not is_within(Path(value), root):
            problems.append(f"pyvenv.cfg {key} is outside the workspace: {value}")
        if "windowsapps" in value.lower():
            problems.append(f"pyvenv.cfg {key} uses a Microsoft Store WindowsApps path: {value}")
    base = Path(cfg.get("home", "")) / "python.exe"
    if cfg.get("home") and not base.is_file():
        problems.append(f"base interpreter missing: {base}")
    return problems


def run_checks(root: Path = ROOT) -> Results:
    r = Results()

    # 1. Project root
    r.expect(same_path(root, EXPECTED_ROOT), "project root",
             f"{root}", f"verifier is at {root}, expected {EXPECTED_ROOT}")
    r.expect(not root.is_symlink() and not (hasattr(root, "is_junction") and root.is_junction()),
             "root is a real directory", "not a symlink/junction", "root is a symlink or junction")
    r.expect(os.access(root, os.W_OK), "root writable", "os.access W_OK", "root is not writable")

    # 2-3. Directories and files
    missing_dirs = [d for d in REQUIRED_DIRS if not (root / d).is_dir()]
    r.expect(not missing_dirs, "required directories", f"{len(REQUIRED_DIRS)} present",
             f"missing: {missing_dirs}")
    missing_files = [f for f in REQUIRED_FILES if not (root / f).is_file()]
    r.expect(not missing_files, "required files", f"{len(REQUIRED_FILES)} present",
             f"missing: {missing_files}")
    links = [d for d in REQUIRED_DIRS if link_components(root, Path(d))]
    r.expect(not links, "no symlinks/junctions in project folders", "none found", f"found: {links}")

    # 4-6. Configuration and milestones
    cfg = check_config_file(r, root)
    check_milestone_register(r, root, cfg)

    # Shared agent rules
    try:
        a = shared_rules_block((root / "AGENTS.md").read_text(encoding="utf-8"))
        c = shared_rules_block((root / "CLAUDE.md").read_text(encoding="utf-8"))
        r.expect(a is not None and a == c, "AGENTS.md / CLAUDE.md shared rules identical",
                 f"{len(a or '')} chars", "shared rules block missing or different")
    except OSError as exc:
        r.add(FAIL, "AGENTS.md / CLAUDE.md shared rules identical", str(exc))

    # 7. Python environment
    r.add(PASS if sys.version_info >= (3, 11) else FAIL, "running interpreter",
          f"{sys.executable} ({sys.version.split()[0]})")
    venv_python = root / ".venv" / "Scripts" / "python.exe"
    if not (root / ".venv" / "pyvenv.cfg").is_file() or not venv_python.is_file():
        r.add(BLOCKED, "project virtual environment", ".venv missing or incomplete")
    else:
        try:
            proc = subprocess.run([str(venv_python), "-c",
                                   "import sys; print(sys.version.split()[0]); print(sys.prefix != sys.base_prefix)"],
                                  capture_output=True, text=True)
        except OSError as exc:
            proc = subprocess.CompletedProcess([], 1, "", f"cannot start: {exc}")
        lines = proc.stdout.split()
        ok = proc.returncode == 0 and len(lines) == 2 and lines[1] == "True"
        r.expect(ok, "project virtual environment", f".venv works (Python {lines[0] if lines else '?'})",
                 f"venv interpreter failed: {proc.stderr.strip()}")
        problems = venv_base_problems(root)
        r.expect(not problems, "venv base interpreter inside workspace",
                 f"base = {LOCAL_PYTHON} (no per-user Store alias)", "; ".join(problems))
        in_venv = same_path(Path(sys.prefix), root / ".venv")
        r.add(PASS if in_venv else WARN, "verifier running inside .venv",
              "yes" if in_venv else f"no (sys.prefix={sys.prefix}); use .venv\\Scripts\\python.exe")

    # 8. No collected data / artifacts
    unexpected = find_unexpected_data_files(root)
    shown = unexpected[:50] + ([f"... and {len(unexpected) - 50} more"] if len(unexpected) > 50 else [])
    r.expect(not unexpected, "collected data only in allowed git-ignored areas; no model artifacts",
             "placeholders, started milestones' outputs and (after collection starts, ADR-0018) the git-ignored "
             "data/, logs/, data_backup/ and Manual/ areas only",
             f"unexpected files ({len(unexpected)}): {shown}")

    # 9. Source compile check
    errors = compile_sources(root)
    r.expect(not errors, "Python sources compile", "all project .py files compile", "; ".join(errors))

    # Git
    if shutil.which("git") is None:
        r.add(BLOCKED, "git available", "git executable not found")
    elif not (root / ".git").is_dir():
        r.add(BLOCKED, "git repository", "no .git directory in project root")
    else:
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True)
        r.expect(top.returncode == 0 and same_path(Path(top.stdout.strip()), root), "git repository",
                 "repository root is the project root", f"unexpected toplevel: {top.stdout.strip()}")
        remotes = subprocess.run(["git", "-C", str(root), "remote", "-v"], capture_output=True, text=True)
        problems = remote_problems(remotes.stdout) if remotes.returncode == 0 else [remotes.stderr.strip()]
        names = sorted({ln.split()[0] for ln in remotes.stdout.splitlines() if ln.split()})
        r.expect(not problems, "git remotes: only the recorded https origin (ADR-0018)",
                 f"remotes: {names or 'none'}", "; ".join(problems))
        try:
            errors = check_gitignore(root)
            r.expect(not errors, ".gitignore protects data/secrets and keeps source",
                     f"{len(GIT_MUST_IGNORE)} ignored, {len(GIT_MUST_TRACK)} tracked as expected",
                     "; ".join(errors))
        except RuntimeError as exc:
            r.add(FAIL, ".gitignore protects data/secrets and keeps source", str(exc))
    return r


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print machine-readable results")
    args = parser.parse_args(argv)
    results = run_checks(ROOT)
    if args.json:
        print(json.dumps(dict(result=results.overall, checks=results.items), indent=2))
    else:
        for item in results.items:
            print(f"[{item['status']:<7}] {item['check']}" + (f": {item['detail']}" if item["detail"] else ""))
        reasons = [i for i in results.items if i["status"] in (FAIL, BLOCKED)]
        print()
        print(f"RESULT: {results.overall}")
        for item in reasons:
            print(f"  - {item['status']}: {item['check']}: {item['detail']}")
    return {PASS: 0, FAIL: 1, BLOCKED: 2}[results.overall]


if __name__ == "__main__":
    sys.exit(main())
