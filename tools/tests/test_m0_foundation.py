"""Offline M0 foundation tests (standard-library unittest).

Run from the project root:
    .venv\\Scripts\\python.exe -m unittest discover -s tools/tests -t . -v

Temporary fixtures are created under the project's git-ignored `logs/` folder and removed
after each test, so nothing is written outside E:\\classification.
"""
import copy
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from tools import verify_m0 as v

ROOT = v.ROOT


def load_config():
    return json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))


class TempRootMixin:
    def make_temp_root(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="m0test_", dir=ROOT / "logs")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)


class ConfigTests(unittest.TestCase):
    def test_project_config_is_valid(self):
        self.assertEqual(v.validate_config(load_config(), ROOT), [])

    def test_all_config_paths_resolve_inside_workspace(self):
        cfg = load_config()
        for name, rel in cfg["paths"].items():
            with self.subTest(path=name):
                resolved = (ROOT / rel).resolve()
                self.assertTrue(v.is_within(resolved, ROOT), resolved)
                self.assertTrue(resolved.is_dir(), f"{rel} does not exist")

    def test_collection_and_training_status_match_milestones(self):
        # ADR-0018: collection_status and each stage status follow the milestone register (they were
        # NOT STARTED only while M3 had not begun). ADR-0018 amendment (Level 7A): training_status follows M9-M12.
        cfg = load_config()
        status = {m["id"]: m["status"] for m in cfg["milestones"]}
        self.assertEqual(cfg["collection_status"], v.expected_collection_status(cfg["milestones"]))
        self.assertEqual(cfg["training_status"], v.expected_training_status(cfg["milestones"]))
        for stage in cfg["collection_stages"]:
            self.assertEqual(stage["status"], status[stage["milestone"]], stage["id"])

    def test_expected_collection_status(self):
        def ms(m3, m4, m5):
            return [{"id": "M3", "status": m3}, {"id": "M4", "status": m4}, {"id": "M5", "status": m5}]
        self.assertEqual(v.expected_collection_status(ms("NOT STARTED", "NOT STARTED", "NOT STARTED")), "NOT STARTED")
        self.assertEqual(v.expected_collection_status(ms("IN PROGRESS", "REVIEW PENDING", "NOT STARTED")),
                         "IN PROGRESS")
        self.assertEqual(v.expected_collection_status(ms("COMPLETED", "COMPLETED", "REVIEW PENDING")), "IN PROGRESS")
        self.assertEqual(v.expected_collection_status(ms("COMPLETED", "COMPLETED", "COMPLETED")), "COMPLETED")
        self.assertEqual(v.expected_collection_status(None), "NOT STARTED")

    def test_expected_training_status(self):
        def ms(*st):
            return [{"id": m, "status": s} for m, s in zip(v.TRAINING_MILESTONES, st)]
        self.assertEqual(v.expected_training_status(ms(*["NOT STARTED"] * 4)), "NOT STARTED")
        self.assertEqual(v.expected_training_status(ms("REVIEW PENDING", "IN PROGRESS", "NOT STARTED", "NOT STARTED")),
                         "IN PROGRESS")
        self.assertEqual(v.expected_training_status(ms("COMPLETED", "COMPLETED", "COMPLETED", "REVIEW PENDING")),
                         "IN PROGRESS")
        self.assertEqual(v.expected_training_status(ms(*["COMPLETED"] * 4)), "COMPLETED")
        self.assertEqual(v.expected_training_status(None), "NOT STARTED")

    def test_invalid_configs_are_rejected(self):
        base = load_config()
        cases = {
            "missing key": lambda c: c.pop("paths"),
            "wrong classes": lambda c: c.__setitem__("target_classes", ["Safe", "Unsafe"]),
            "bad start date": lambda c: c["temporal_scope"].__setitem__("collection_start_date", "2020-13-01"),
            "assumed end date": lambda c: c["temporal_scope"].__setitem__("collection_end_date", "2025-12-31"),
            # ADR-0018: collection_status / stage status must agree with the milestone register
            "collection status reset": lambda c: c.__setitem__("collection_status", "NOT STARTED"),
            "collection falsely completed": lambda c: c.__setitem__("collection_status", "COMPLETED"),
            "stage status disagrees with milestone": lambda c: c["collection_stages"][0].__setitem__("status",
                                                                                                    "COMPLETED"),
            "stage reset": lambda c: c["collection_stages"][1].__setitem__("status", "NOT STARTED"),
            # 2026-12-11 (Level 7A): the current milestone is M12, the last one; moving it back to M8 makes the
            # started M9-M12 "future" milestones
            "future milestone started": lambda c: c.__setitem__("current_milestone", "M8"),
            # ADR-0018 amendment: training_status must agree with M9-M12
            "training status reset": lambda c: c.__setitem__("training_status", "NOT STARTED"),
            "training falsely completed": lambda c: c.__setitem__("training_status", "COMPLETED"),
            "invalid status": lambda c: c["milestones"][0].__setitem__("status", "DONE"),
            "milestone missing": lambda c: c["milestones"].pop(),
            "path escapes root": lambda c: c["paths"].__setitem__("raw_groundwater", "../outside"),
            "absolute legacy path": lambda c: c["paths"].__setitem__("raw_groundwater", "E:/Aqua/data"),
            "wrong root": lambda c: c.__setitem__("root_directory", "E:/Aqua"),
            "credential field": lambda c: c.__setitem__("api_key", "x"),
            # Regression cases reproduced by the Codex M0 review:
            "label_source removed": lambda c: c.pop("label_source"),
            "label_source not official": lambda c: c.__setitem__("label_source", {"name": "threshold rule", "status": "VERIFIED"}),
            "legacy references emptied": lambda c: c.__setitem__("read_only_references", []),
            "one legacy reference dropped": lambda c: c["read_only_references"].remove("E:/Aqua"),
            "three stages removed": lambda c: c.__setitem__("collection_stages", c["collection_stages"][:1]),
            "groundwater stage to models": lambda c: c["collection_stages"][0].__setitem__("data_dir", "models"),
            "stage milestone changed": lambda c: c["collection_stages"][1].__setitem__("milestone", "M9"),
            "duplicate stage id": lambda c: c["collection_stages"].append(dict(c["collection_stages"][0])),
            "raw groundwater path to models": lambda c: c["paths"].__setitem__("raw_groundwater", "models"),
            "checkpoints path removed": lambda c: c["paths"].pop("checkpoints"),
            "inputs null": lambda c: c.__setitem__("environmental_inputs", None),
            "temporal scope null": lambda c: c.__setitem__("temporal_scope", None),
            "stages not a list": lambda c: c.__setitem__("collection_stages", {"a": 1}),
            "milestones not a list": lambda c: c.__setitem__("milestones", None),
        }
        for label, mutate in cases.items():
            with self.subTest(case=label):
                cfg = copy.deepcopy(base)
                mutate(cfg)
                self.assertNotEqual(v.validate_config(cfg, ROOT), [], label)

    def test_config_path_checker(self):
        self.assertEqual(v.check_config_path(ROOT, "data/raw/groundwater"), [])
        for bad in ("../x", "data/../../x", "E:/Aqua", "C:/Windows", "/data", "\\data", "", None):
            with self.subTest(path=bad):
                self.assertNotEqual(v.check_config_path(ROOT, bad), [])


class MilestoneTests(unittest.TestCase):
    def test_thirteen_milestones_registered_in_order(self):
        cfg = load_config()
        self.assertEqual([(m["id"], m["name"]) for m in cfg["milestones"]], list(v.MILESTONES))
        self.assertEqual(v.validate_milestones(cfg["milestones"], cfg["current_milestone"]), [])

    def test_only_milestones_up_to_current_have_progressed(self):
        # Same policy as the verifier (ADR-0003): M0 is IN PROGRESS, REVIEW PENDING or COMPLETED;
        # milestones after current_milestone are NOT STARTED; COMPLETED needs its verification report.
        cfg = load_config()
        current = v.milestone_index(cfg["current_milestone"])
        self.assertGreaterEqual(current, 0)
        for m in cfg["milestones"]:
            idx = v.milestone_index(m["id"])
            if m["id"] == "M0":
                self.assertIn(m["status"], v.M0_ALLOWED)
            if idx > current:
                self.assertEqual(m["status"], "NOT STARTED", m["id"])
            if m["status"] == "COMPLETED":
                self.assertTrue((ROOT / f"docs/milestone_reports/{m['id']}_verification_report.md").is_file())
        self.assertEqual(v.validate_milestones(cfg["milestones"], cfg["current_milestone"]), [])

    def test_later_milestone_progress_rejected(self):
        ms = copy.deepcopy(load_config()["milestones"])
        ms[2]["status"] = "IN PROGRESS"  # M2
        self.assertNotEqual(v.validate_milestones(ms, "M1"), [])
        ms[2]["status"] = "NOT STARTED"
        ms[1]["status"] = "REVIEW PENDING"
        for later in ms[3:]:          # 2026-12-03: the real config has M3 IN PROGRESS; this case models current M1
            later["status"] = "NOT STARTED"
        self.assertEqual(v.validate_milestones(ms, "M1"), [])
        self.assertNotEqual(v.validate_milestones(ms, "M0"), [])  # M1 progressed while current is M0
        self.assertNotEqual(v.validate_milestones(ms, "M99"), [])

    def test_m0_completed_policy_matches_verifier(self):
        cfg = load_config()
        base, current = cfg["milestones"], cfg["current_milestone"]
        for status in ("IN PROGRESS", "REVIEW PENDING", "COMPLETED"):
            with self.subTest(status=status):
                ms = copy.deepcopy(base)
                ms[0]["status"] = status
                self.assertEqual(v.validate_milestones(ms, current), [])
        for status in ("NOT STARTED", "BLOCKED"):
            with self.subTest(status=status):
                ms = copy.deepcopy(base)
                ms[0]["status"] = status
                self.assertNotEqual(v.validate_milestones(ms, current), [])

    def test_milestones_md_matches_config(self):
        text = (ROOT / "MILESTONES.md").read_text(encoding="utf-8")
        self.assertEqual(v.compare_milestone_docs(text, load_config()["milestones"]), [])
        self.assertEqual(len(v.parse_milestones_md(text)), 13)

    def test_milestones_md_mismatch_detected(self):
        text = (ROOT / "MILESTONES.md").read_text(encoding="utf-8")
        # 2026-12-03: M3 is IN PROGRESS; the tampered row was M4, then NOT STARTED.
        # 2026-12-10 (Level 1): M4-M8 have progressed; the tampered row was M9, then NOT STARTED
        # 2026-12-11 (Level 7A): M9 is REVIEW PENDING
        tampered = text.replace("| M9 | Baseline Classification Training | REVIEW PENDING |",
                                "| M9 | Baseline Classification Training | COMPLETED |")
        self.assertNotEqual(tampered, text)
        self.assertNotEqual(v.compare_milestone_docs(tampered, load_config()["milestones"]), [])


class StructureTests(TempRootMixin, unittest.TestCase):
    def test_required_directories_exist(self):
        missing = [d for d in v.REQUIRED_DIRS if not (ROOT / d).is_dir()]
        self.assertEqual(missing, [])

    def test_required_files_exist(self):
        missing = [f for f in v.REQUIRED_FILES if not (ROOT / f).is_file()]
        self.assertEqual(missing, [])

    def test_agent_instruction_files_share_identical_rules(self):
        agents = v.shared_rules_block((ROOT / "AGENTS.md").read_text(encoding="utf-8"))
        claude = v.shared_rules_block((ROOT / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertIsNotNone(agents)
        self.assertEqual(agents, claude)
        for phrase in ("read-only", "E:\\classification", "Macro-F1", "R²", "NOT STARTED",
                       "same data file or SQLite checkpoint"):
            self.assertIn(phrase, agents)

    def test_no_collected_data_in_project(self):
        self.assertEqual(v.find_unexpected_data_files(ROOT), [])

    def test_unexpected_data_is_detected(self):
        root = self.make_temp_root()
        (root / "data/raw/groundwater").mkdir(parents=True)
        (root / "data/raw/groundwater/.gitkeep").write_text("")
        (root / "data/audit").mkdir(parents=True)
        (root / "data/audit/coverage.schema.json").write_text("{}")
        self.assertEqual(v.find_unexpected_data_files(root), [])
        (root / "data/raw/groundwater/page0.json").write_text("{}")
        (root / "level1_groundwater").mkdir()
        (root / "level1_groundwater/checkpoint.sqlite").write_bytes(b"")
        self.assertEqual(v.find_unexpected_data_files(root),
                         ["data/raw/groundwater/page0.json", "level1_groundwater/checkpoint.sqlite"])

    def test_started_milestone_reports_allowed_but_data_still_flagged(self):
        root = self.make_temp_root()
        (root / "data/audit/m1/work").mkdir(parents=True)
        (root / "data/audit/m1/manifest.csv").write_text("a\n")
        (root / "data/audit/m1/work/profile.json").write_text("{}")
        (root / "data/audit/m2").mkdir(parents=True)
        (root / "data/audit/m2/early.csv").write_text("a\n")
        (root / "data/audit/m1/copy.sqlite").write_bytes(b"")
        (root / "data/raw/groundwater").mkdir(parents=True)
        (root / "data/raw/groundwater/page0.json").write_text("{}")
        (root / "logs").mkdir()
        (root / "logs/run.log").write_text("x")
        # strict without a config (M0 behaviour): everything flagged
        self.assertEqual(len(v.find_unexpected_data_files(root)), 6)
        # with M1 started: only m1 reports and logs are allowed
        allowed = v.find_unexpected_data_files(root, ({"m1"}, True))
        self.assertEqual(allowed, ["data/audit/m1/copy.sqlite", "data/audit/m2/early.csv",
                                   "data/raw/groundwater/page0.json"])

    def test_m2_sample_areas_allowed_only_after_m2_started(self):
        root = self.make_temp_root()
        files = {
            "data/raw/groundwater/m2_sample/responses/data/w1/a.body": b"{}",
            "data/raw/groundwater/m2_sample/responses/data/w1/a.meta.json": b"{}",
            "data/processed/groundwater/m2_sample/observations_manual.csv": b"a,b",
            "data/checkpoints/groundwater_m2_sample.sqlite": b"",
            # never allowed, even with M2 started:
            "data/checkpoints/groundwater.sqlite": b"",
            "data/raw/groundwater/collection/responses/x.body": b"{}",
            "data/raw/groundwater/m2_sample/copy.sqlite": b"",
            "data/raw/rainfall/m2_sample/r.json": b"{}",
        }
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        never = ["data/checkpoints/groundwater.sqlite", "data/raw/groundwater/collection/responses/x.body",
                 "data/raw/groundwater/m2_sample/copy.sqlite", "data/raw/rainfall/m2_sample/r.json"]
        self.assertEqual(v.find_unexpected_data_files(root, (set(), False), False), sorted(files))
        self.assertEqual(v.find_unexpected_data_files(root, (set(), False), True), sorted(never))
        self.assertFalse(v.m2_sample_allowed(root))          # no config: strict
        (root / "config").mkdir()
        cfg = load_config()
        for m in cfg["milestones"]:
            if m["id"] == "M2":
                m["status"] = "NOT STARTED"
        cfg["current_milestone"] = "M1"
        (root / "config/project.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.assertFalse(v.m2_sample_allowed(root))
        cfg["current_milestone"] = "M2"
        for m in cfg["milestones"]:
            if m["id"] == "M2":
                m["status"] = "IN PROGRESS"
        (root / "config/project.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.assertTrue(v.m2_sample_allowed(root))

    def test_report_areas_follow_config(self):
        root = self.make_temp_root()
        (root / "config").mkdir()
        cfg = load_config()
        (root / "config/project.json").write_text(json.dumps(cfg), encoding="utf-8")
        dirs, logs_ok = v.allowed_report_areas(root)
        current = v.milestone_index(cfg["current_milestone"])
        self.assertEqual(logs_ok, current >= 1)
        cfg0 = copy.deepcopy(cfg)
        cfg0["current_milestone"] = "M0"
        (root / "config/project.json").write_text(json.dumps(cfg0), encoding="utf-8")
        self.assertEqual(v.allowed_report_areas(root), (set(), False))

    def _post_collection_fixture(self):
        root = self.make_temp_root()
        files = {
            # allowed once collection has started (git-ignored data areas)
            "data/raw/rainfall/x.json.gz": b"x", "data/interim/a.csv": b"a", "data/checkpoints/rainfall.sqlite": b"",
            "data/checkpoints/rainfall.sqlite-wal": b"", "logs/level1/big.json": b"{}",
            "data_backup/s/checkpoints/rainfall.sqlite": b"", "data_backup/s/backup_manifest.json": b"{}",
            "Manual/gw/export.csv": b"a", "models/m8_plan.json": b"{}",
            # never allowed
            "data/models/rf.joblib": b"x", "data_backup/s/model.pkl": b"x", "logs/tool.exe": b"x",
            "level1_groundwater/stray.csv": b"a", "models/rf.joblib": b"x", "database_backup/x.csv": b"a",
        }
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        never = ["data/models/rf.joblib", "data_backup/s/model.pkl", "database_backup/x.csv",
                 "level1_groundwater/stray.csv", "logs/tool.exe", "models/rf.joblib"]
        return root, files, never

    def test_post_collection_areas_allowed_but_models_and_strays_flagged(self):
        root, files, never = self._post_collection_fixture()
        args = ((set(), False), False, False)
        self.assertEqual(v.find_unexpected_data_files(root, *args, post_collection=True), never)
        strict = v.find_unexpected_data_files(root, *args, post_collection=False)
        # M0 rule: outside data/, models/, logs/ only data-file suffixes are flagged (a .json manifest is not)
        self.assertEqual(strict, sorted(f for f in files if f != "data_backup/s/backup_manifest.json"))

    def test_post_collection_allowance_follows_config(self):
        root, _files, _never = self._post_collection_fixture()
        self.assertFalse(v.post_collection_allowed(root))          # no config: strict
        (root / "config").mkdir()
        cfg = load_config()
        (root / "config/project.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.assertEqual(v.post_collection_allowed(root), v.m3_collection_allowed(root))
        cfg_bad = copy.deepcopy(cfg)
        cfg_bad["collection_status"] = "NOT STARTED"           # inconsistent with M3 IN PROGRESS: strict
        (root / "config/project.json").write_text(json.dumps(cfg_bad), encoding="utf-8")
        self.assertFalse(v.post_collection_allowed(root))
        cfg0 = copy.deepcopy(cfg)
        for m in cfg0["milestones"]:
            if v.milestone_index(m["id"]) >= 3:
                m["status"] = "NOT STARTED"
        cfg0["current_milestone"], cfg0["collection_status"] = "M2", "NOT STARTED"
        (root / "config/project.json").write_text(json.dumps(cfg0), encoding="utf-8")
        self.assertFalse(v.post_collection_allowed(root))      # before M3: strict

    def _training_fixture(self):
        root = self.make_temp_root()
        model = b"model-bytes"
        meta = {"model_file": "model.joblib", "model_sha256": hashlib.sha256(model).hexdigest()}
        files = {"models/model3_h12_v1/model.joblib": model,
                 "models/model3_h12_v1/metadata.json": json.dumps(meta).encode(),
                 "models/model3_h12_v1/MODEL_CARD.md": b"# card",
                 "reports/level3_metrics.csv": b"a,b\n",
                 # never allowed, even after training started
                 "models/other/rf.joblib": b"x", "models/model3_h12_v1/extra.pkl": b"x", "reports/big.parquet": b"x"}
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        return root, files

    def test_training_allows_only_the_packaged_model(self):
        root, files = self._training_fixture()
        args = ((set(), False), False, False)
        got = v.find_unexpected_data_files(root, *args, post_collection=True, training=True)
        self.assertEqual(got, ["models/model3_h12_v1/extra.pkl", "models/model3_h12_v1: unexpected files ['extra.pkl']",
                               "models/other/rf.joblib", "reports/big.parquet"])
        strict = v.find_unexpected_data_files(root, *args, post_collection=True, training=False)
        for rel in ("models/model3_h12_v1/model.joblib", "reports/level3_metrics.csv"):
            self.assertIn(rel, strict)

    def test_packaged_model_hash_must_match_metadata(self):
        root, _ = self._training_fixture()
        (root / "models/model3_h12_v1/extra.pkl").unlink()
        self.assertEqual(v.model_package_problems(root), [])
        (root / "models/model3_h12_v1/model.joblib").write_bytes(b"changed")
        self.assertEqual(v.model_package_problems(root),
                         ["models/model3_h12_v1/model.joblib: SHA-256 differs from metadata.json"])

    def test_v3_package_and_identical_copies_only(self):
        root, _ = self._training_fixture()
        (root / "models/model3_h12_v1/extra.pkl").unlink()
        model = b"v3-model"
        pkg = root / v.V3_PACKAGE_DIR
        pkg.mkdir(parents=True)
        (pkg / "TIER_A_model.joblib").write_bytes(model)
        (pkg / "metadata.json").write_text(json.dumps({"tiers": {"A": {
            "model_file": "TIER_A_model.joblib", "model_sha256": hashlib.sha256(model).hexdigest()}}}), encoding="utf-8")
        copy_ = root / v.V3_MODEL_COPIES[0]
        copy_.parent.mkdir(parents=True)
        copy_.write_bytes(model)
        args = ((set(), False), False, False)
        self.assertEqual(v.find_unexpected_data_files(root, *args, post_collection=True, training=True),
                         ["models/other/rf.joblib", "reports/big.parquet"])
        copy_.write_bytes(b"other model")                       # a different estimator under data/ is reported
        (pkg / "TIER_A_model.joblib").write_bytes(b"changed")
        got = v.find_unexpected_data_files(root, *args, post_collection=True, training=True)
        self.assertIn(v.V3_MODEL_COPIES[0], got)
        self.assertIn(f"{v.V3_PACKAGE_DIR}/TIER_A_model.joblib: SHA-256 differs from metadata.json", got)

    def test_space_copy_must_be_identical_to_the_v3_package(self):
        root, _ = self._training_fixture()
        for base in (root / v.V3_PACKAGE_DIR, root / v.V3_SPACE_DIR):
            base.mkdir(parents=True)
            (base / "units.csv").write_bytes(b"a\r\n")
        args = ((set(), False), False, False)

        def found():
            return [f for f in v.find_unexpected_data_files(root, *args, post_collection=True, training=True)
                    if f.startswith("deploy/")]

        self.assertEqual(found(), [])
        (root / v.V3_SPACE_DIR / "units.csv").write_bytes(b"a\n")
        (root / v.V3_SPACE_DIR / "other.csv").write_bytes(b"x")
        self.assertEqual(found(), [f"{v.V3_SPACE_DIR}/other.csv", f"{v.V3_SPACE_DIR}/units.csv"])

    def test_training_allowance_follows_config(self):
        root = self.make_temp_root()
        self.assertFalse(v.training_started(root))              # no config: strict
        (root / "config").mkdir()
        cfg = load_config()
        (root / "config/project.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.assertEqual(v.training_started(root), cfg["training_status"] != "NOT STARTED")
        bad = copy.deepcopy(cfg)
        bad["training_status"] = "NOT STARTED"                  # inconsistent: strict
        (root / "config/project.json").write_text(json.dumps(bad), encoding="utf-8")
        self.assertFalse(v.training_started(root))

    def test_data_area_prefix_collision_detected(self):
        # "database_backup" starts with "data" but is not the data area (Codex review finding).
        root = self.make_temp_root()
        for folder in ("database_backup", "models_old", "logs2"):
            (root / folder).mkdir()
            (root / folder / "observations.csv").write_text("x\n")
        self.assertEqual(v.find_unexpected_data_files(root),
                         ["database_backup/observations.csv", "logs2/observations.csv",
                          "models_old/observations.csv"])

    def test_python_sources_compile(self):
        self.assertEqual(v.compile_sources(ROOT), [])

    def test_compile_error_is_detected(self):
        root = self.make_temp_root()
        (root / "broken.py").write_text("def x(:\n", encoding="utf-8")
        self.assertEqual(len(v.compile_sources(root)), 1)

    def test_vscode_settings_valid_json(self):
        settings = json.loads((ROOT / ".vscode/settings.json").read_text(encoding="utf-8"))
        self.assertIn(".venv", settings["python.defaultInterpreterPath"])


class ConfigDocumentTests(TempRootMixin, unittest.TestCase):
    """End-to-end handling of unusable config documents (Codex review finding: a JSON null
    config previously skipped every config and milestone check)."""

    def run_config_checks(self, config_text: str) -> dict:
        root = self.make_temp_root()
        (root / "config").mkdir()
        (root / "config/project.json").write_text(config_text, encoding="utf-8")
        shutil.copy(ROOT / "MILESTONES.md", root / "MILESTONES.md")
        results = v.Results()
        cfg = v.check_config_file(results, root)
        v.check_milestone_register(results, root, cfg)
        return {item["check"]: item["status"] for item in results.items}

    def test_non_object_and_unparseable_configs_fail_both_checks(self):
        for text in ("null", "[]", "[1, 2]", "42", "3.5", '"text"', "true", "{not json", ""):
            with self.subTest(config=text):
                statuses = self.run_config_checks(text)
                self.assertEqual(statuses[v.CONFIG_CHECK], "FAIL")
                self.assertEqual(statuses[v.MILESTONE_CHECK], "FAIL")

    def test_validate_config_rejects_non_object_roots(self):
        for value in (None, [], [1], 42, 3.5, "text", True):
            with self.subTest(value=value):
                self.assertNotEqual(v.validate_config(value, ROOT), [])

    def test_object_with_wrong_types_fails_without_crashing(self):
        cfg = load_config()
        cfg["milestones"] = [None, "M1", 3]
        cfg["paths"] = None
        statuses = self.run_config_checks(json.dumps(cfg))
        self.assertEqual(statuses[v.CONFIG_CHECK], "FAIL")
        self.assertEqual(statuses[v.MILESTONE_CHECK], "FAIL")

    def test_m0_completed_requires_verification_report(self):
        cfg = load_config()
        current = cfg["milestones"][0]["status"]
        cfg["milestones"][0]["status"] = "COMPLETED"
        text = (ROOT / "MILESTONES.md").read_text(encoding="utf-8")
        md = text.replace(f"| M0 | Project Foundation | {current} |", "| M0 | Project Foundation | COMPLETED |")
        md = md.replace(f"- **Status:** {current}\n", "- **Status:** COMPLETED\n", 1)
        self.assertNotEqual(md, text)
        root = self.make_temp_root()
        (root / "MILESTONES.md").write_text(md, encoding="utf-8")
        # Milestones already COMPLETED in the live config keep their reports in the temp root,
        # so only M0's missing report is under test.
        (root / "docs/milestone_reports").mkdir(parents=True)
        for m in cfg["milestones"][1:]:
            if m["status"] == "COMPLETED":
                (root / f"docs/milestone_reports/{m['id']}_verification_report.md").write_text("verified", encoding="utf-8")
        results = v.Results()
        v.check_milestone_register(results, root, cfg)
        self.assertEqual(results.items[-1]["status"], "FAIL")
        self.assertIn("M0 is COMPLETED but", results.items[-1]["detail"])
        (root / v.M0_VERIFICATION_REPORT).write_text("verified", encoding="utf-8")
        results = v.Results()
        v.check_milestone_register(results, root, cfg)
        self.assertEqual(results.items[-1]["status"], "PASS", results.items[-1]["detail"])


class VenvBaseTests(TempRootMixin, unittest.TestCase):
    def test_project_venv_base_is_inside_workspace(self):
        self.assertEqual(v.venv_base_problems(ROOT), [])
        cfg = v.read_pyvenv_cfg(ROOT / ".venv")
        self.assertTrue(v.same_path(Path(cfg["home"]), ROOT / v.LOCAL_PYTHON))

    def test_store_alias_base_is_rejected(self):
        root = self.make_temp_root()
        (root / ".venv").mkdir()
        alias = r"C:\Users\someone\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.13_x"
        (root / ".venv/pyvenv.cfg").write_text(f"home = {alias}\nexecutable = {alias}\\python.exe\n",
                                               encoding="utf-8")
        problems = v.venv_base_problems(root)
        self.assertTrue(any("outside the workspace" in p for p in problems))
        self.assertTrue(any("WindowsApps" in p for p in problems))


@unittest.skipIf(shutil.which("git") is None, "git not installed")
class GitTests(unittest.TestCase):
    def test_repository_root_and_only_recorded_remote(self):
        # ADR-0018 replaces the M0 "no remotes" rule: only the recorded https origin, no credentials.
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, check=True).stdout.strip()
        self.assertTrue(v.same_path(Path(top), ROOT))
        remotes = subprocess.run(["git", "-C", str(ROOT), "remote", "-v"], capture_output=True,
                                 text=True, check=True).stdout
        self.assertEqual(v.remote_problems(remotes), [])

    def test_remote_problems_detected(self):
        ok = "origin\thttps://example.org/a/b.git (fetch)\norigin\thttps://example.org/a/b.git (push)\n"
        self.assertEqual(v.remote_problems(ok), [])
        self.assertEqual(v.remote_problems(""), [])
        bad = {
            "second remote": ok + "backup\thttps://example.org/c.git (fetch)\n",
            "ssh url": "origin\tgit@example.org:a/b.git (fetch)\n",
            "credentials": "origin\thttps://user:tok@example.org/a.git (fetch)\n",
            "fetch push differ": "origin\thttps://example.org/a.git (fetch)\norigin\thttps://example.org/b.git (push)\n",
            "garbage": "origin\n",
        }
        for label, text in bad.items():
            with self.subTest(case=label):
                self.assertNotEqual(v.remote_problems(text), [], label)

    def test_gitignore_protects_data_and_secrets(self):
        self.assertEqual(v.check_gitignore(ROOT), [])


class EnvironmentTests(unittest.TestCase):
    def test_interpreter_version(self):
        self.assertGreaterEqual(sys.version_info[:2], (3, 11))

    def test_virtual_environment_present(self):
        self.assertTrue((ROOT / ".venv/pyvenv.cfg").is_file())
        self.assertTrue((ROOT / ".venv/Scripts/python.exe").is_file())


BUNDLE = "docs/architecture/m3_planning/dry_run_rev2/"


class GeneratedBundleAndM3AllowanceTests(TempRootMixin, unittest.TestCase):
    """IR-4: Codex M0 finding H3 (generated bundles) and the M3 collection allowance (ADR-0012)."""

    def write(self, root: Path, rel: str, data: bytes | str = b"{}") -> Path:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            p.write_text(data, encoding="utf-8")
        else:
            p.write_bytes(data)
        return p

    def valid_bundle(self, root: Path, folder: str = BUNDLE) -> None:
        for name in sorted(v.GENERATED_BUNDLE_FILES):
            self.write(root, folder + name, "# report\n" if name.endswith(".md") else '{"ok": true}\n')

    def test_real_generated_bundles_hold_only_their_deliverables(self):
        self.assertEqual(v.generated_bundle_problems(ROOT), [])
        for folder in ("dry_run", "dry_run_rev2"):
            names = {p.name for p in (ROOT / "docs/architecture/m3_planning" / folder).iterdir()}
            self.assertEqual(names, v.GENERATED_BUNDLE_FILES, folder)

    def test_codex_h3_fixture_is_now_rejected(self):
        # The exact fixture of logs/independent_20261203045102/extra-input.log (valid JSON in the manifest).
        root = self.make_temp_root()
        inputs = ["logs/m3_offline/collector_suite.start.log", BUNDLE + "collection_manifest.json", BUNDLE + "extra.exe",
                  BUNDLE + "nested/unlisted.json", BUNDLE + "extra.sqlite", "logs/m3_offline/nested/raw.json",
                  "logs/m3_offline/tool.exe", "data/raw/groundwater/collection/extra.body",
                  "data/checkpoints/groundwater.sqlite", "data/audit/m3/custom.json"]
        for rel in inputs:
            self.write(root, rel, "{}" if rel.endswith("manifest.json") else "fixture")
        rejected = v.find_unexpected_data_files(root, ({"m1", "m2"}, True), True)
        self.assertEqual([p for p in inputs if p not in rejected],
                         ["logs/m3_offline/collector_suite.start.log", BUNDLE + "collection_manifest.json"])

    def test_valid_bundle_accepted_and_every_deviation_rejected(self):
        root = self.make_temp_root()
        self.valid_bundle(root)
        self.valid_bundle(root, "docs/architecture/m3_planning/dry_run_rev3/")      # future bundles: same rule
        self.assertEqual(v.find_unexpected_data_files(root, (set(), True), False, False), [])
        bad = {BUNDLE + "notes.txt": "x", BUNDLE + "extra.json": "{}", BUNDLE + "deep/a/b.json": "{}",
               "docs/architecture/m3_planning/dry_run_rev3/run.ps1": "x"}
        for rel, data in bad.items():
            self.write(root, rel, data)
        (root / BUNDLE / "empty_dir").mkdir()
        self.write(root, BUNDLE + "coverage_matrix.json", "not json")
        self.write(root, BUNDLE + "dry_run_report.md", b"\xff\xfe\x00broken")
        problems = dict(v.generated_bundle_problems(root))
        for rel in bad:
            self.assertIn(rel, problems)
        self.assertIn(BUNDLE + "empty_dir/", problems)
        self.assertIn(BUNDLE + "coverage_matrix.json", problems)
        self.assertIn(BUNDLE + "dry_run_report.md", problems)
        self.assertNotIn(BUNDLE + "dry_run_summary.json", problems)
        self.assertEqual(set(v.find_unexpected_data_files(root, (set(), True), False, False)) - set(problems),
                         set(), "every bundle problem is a verifier finding")

    def test_oversized_deliverable_and_bundle_file_rejected(self):
        root = self.make_temp_root()
        self.valid_bundle(root)
        self.write(root, BUNDLE + "discovery_tasks.json", '{"x": "' + "a" * 200 + '"}')
        self.write(root, "docs/architecture/m3_planning/dry_run_file", "x")
        with unittest.mock.patch.object(v, "GENERATED_BUNDLE_MAX_BYTES", 100):
            problems = dict(v.generated_bundle_problems(root))
        self.assertIn(BUNDLE + "discovery_tasks.json", problems)
        self.assertIn("docs/architecture/m3_planning/dry_run_file", problems)

    def test_other_documentation_is_not_restricted_by_the_bundle_rule(self):
        root = self.make_temp_root()
        self.write(root, "docs/architecture/m3_planning/M3_notes.json", "{}")
        self.write(root, "docs/architecture/m3_planning/plans/extra.md", "x")
        self.assertEqual(v.generated_bundle_problems(root), [])

    def test_executables_rejected_anywhere_except_the_interpreter_folders(self):
        root = self.make_temp_root()
        for rel in ("tools/helper.ps1", "docs/run.bat", "level1_groundwater/x.dll", "config/a.exe", "x.lnk"):
            self.write(root, rel, "x")
        self.write(root, ".venv/Scripts/python.exe", "x")
        self.write(root, ".python313/python.exe", "x")
        self.assertEqual(v.find_unexpected_data_files(root, (set(), True), False, False),
                         sorted(["tools/helper.ps1", "docs/run.bat", "level1_groundwater/x.dll", "config/a.exe", "x.lnk"]))

    def test_m3_collection_outputs_allowed_only_after_m3_started(self):
        root = self.make_temp_root()
        ok = ["data/raw/groundwater/collection/responses/data/w1/a.body",
              "data/raw/groundwater/collection/responses/data/w1/a.meta.json",
              "data/processed/groundwater/collection/observations_manual.csv",
              "data/checkpoints/groundwater.sqlite", "data/checkpoints/groundwater_revisit_R01.sqlite",
              "data/raw/groundwater/revisit/R12/responses/data/w/a.body", "data/audit/m3/discovery/phase_A_x_run000001.json"]
        never = ["data/checkpoints/groundwater.sqlite-journal", "data/checkpoints/groundwater.sqlite-wal",
                 "data/checkpoints/groundwater.sqlite.lock", "data/checkpoints/groundwater_revisit_R00.sqlite",
                 "data/checkpoints/groundwater_revisit_R100.sqlite", "data/raw/groundwater/revisit/R00/a.body",
                 "data/raw/groundwater/revisit/R1/a.body", "data/raw/groundwater/collection/copy.sqlite",
                 "data/processed/groundwater/collection/a.body", "data/raw/rainfall/collection/a.json",
                 "data/raw/groundwater/collection.body", "data/audit/m3/discovery/report.md.partial"]
        for rel in ok + never:
            self.write(root, rel, b"x")
        self.assertEqual(v.find_unexpected_data_files(root, (set(), True), False, False), sorted(ok + never))
        self.assertEqual(v.find_unexpected_data_files(root, ({"m1", "m2", "m3"}, True), False, True), sorted(never))
        self.assertFalse(v.m3_collection_allowed(root))                       # no config: strict
        (root / "config").mkdir()
        cfg = load_config()
        for current, status, expected in (("M2", "NOT STARTED", False), ("M3", "NOT STARTED", False),
                                          ("M2", "IN PROGRESS", False), ("M3", "IN PROGRESS", True),
                                          ("M4", "REVIEW PENDING", True)):
            cfg["current_milestone"] = current
            for m in cfg["milestones"]:
                if m["id"] == "M3":
                    m["status"] = status
            (root / "config/project.json").write_text(json.dumps(cfg), encoding="utf-8")
            self.assertEqual(v.m3_collection_allowed(root), expected, (current, status))

    def test_the_real_project_allows_m3_paths_only_while_m3_has_started(self):
        # 2026-12-03 (was: "has not started m3"): the user started M3 for Phase A. The allowance must follow
        # the real config exactly: current milestone M3 or later and M3 not NOT STARTED.
        cfg = load_config()
        st = {m["id"]: m["status"] for m in cfg["milestones"]}
        started = v.milestone_index(cfg["current_milestone"]) >= 3 and st["M3"] != "NOT STARTED"
        self.assertEqual(v.m3_collection_allowed(ROOT), started)
        self.assertEqual((started, st["M3"]), (True, "IN PROGRESS"))

    def test_allowance_matches_the_m3_runtime_path_rules(self):
        from level1_groundwater.src import m3_paths
        samples = ["data/raw/groundwater/collection/responses/a.body", "data/raw/groundwater/collection/a.json",
                   "data/raw/groundwater/collection/a.csv", "data/processed/groundwater/collection/a.csv",
                   "data/processed/groundwater/collection/a.body", "data/checkpoints/groundwater.sqlite",
                   "data/checkpoints/groundwater_revisit_R07.sqlite", "data/checkpoints/groundwater_revisit_R7.sqlite",
                   "data/raw/groundwater/revisit/R07/a.body", "data/raw/groundwater/revisit/R00/a.body",
                   "data/raw/groundwater/m2_sample/a.body", "data/checkpoints/groundwater.sqlite-wal"]
        for rel in samples:
            self.assertEqual(v.is_m3_collection_path(rel), m3_paths.m3_path_allowed(rel), rel)


class VerifierEndToEndTests(unittest.TestCase):
    def test_verify_m0_reports_pass(self):
        proc = subprocess.run([sys.executable, str(ROOT / "tools/verify_m0.py"), "--json"],
                              capture_output=True, text=True, cwd=ROOT)
        report = json.loads(proc.stdout)
        failing = [c for c in report["checks"] if c["status"] in ("FAIL", "BLOCKED")]
        self.assertEqual(failing, [])
        self.assertEqual(report["result"], "PASS")
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
