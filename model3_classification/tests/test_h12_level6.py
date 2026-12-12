"""Level 6 tests: demo bundle contents and rules, zip/manifest integrity, notebook structure.
Skip when the bundle has not been built (h12_level6_demo bundle). No network."""
from __future__ import annotations

import csv
import hashlib
import json
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "demo_bundle"
ZIP = ROOT / "demo_bundle.zip"
NB = ROOT / "notebooks" / "aquaviz_model3_demo.ipynb"
MODEL_DIR = ROOT / "models" / "model3_h12_v1"
HAVE = (BUNDLE / "manifest.json").is_file() and ZIP.is_file()
# Level 5 replaced the v1 bundle with v3 (checked by allindia_l5.demo check and allindia_l5 tests).
if HAVE and json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8")).get("bundle") == "aquaviz_model3_demo_v3":
    HAVE = False


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@unittest.skipUnless(HAVE, "demo bundle not built (run h12_level6_demo bundle)")
class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.man = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
        cls.meta = json.loads((MODEL_DIR / "metadata.json").read_text(encoding="utf-8"))

    def test_model_files_identical_to_package(self):
        for n in ("model.joblib", "metadata.json"):
            self.assertEqual((BUNDLE / n).read_bytes(), (MODEL_DIR / n).read_bytes(), n)
        # Level 7E prepends only a SUPERSEDED banner to the v1 card; the rest stays byte-identical to the bundle
        from model3_classification.src.h12_level7e_package import strip_banner
        card = (MODEL_DIR / "MODEL_CARD.md").read_text(encoding="utf-8")
        self.assertEqual(strip_banner(card), (BUNDLE / "MODEL_CARD.md").read_text(encoding="utf-8"))
        self.assertEqual(sha((BUNDLE / "model.joblib").read_bytes()), self.meta["model_sha256"])

    def test_zip_matches_manifest_and_is_small(self):
        self.assertLess(ZIP.stat().st_size, 50 * 1024 * 1024)
        with zipfile.ZipFile(ZIP) as z:
            names = {n.removeprefix("demo_bundle/") for n in z.namelist()}
            self.assertEqual(names, set(self.man["files"]) | {"manifest.json"})
            for n, f in self.man["files"].items():
                self.assertEqual(sha(z.read("demo_bundle/" + n)), f["sha256"], n)

    def test_required_contents(self):
        for n in ("model.joblib", "metadata.json", "MODEL_CARD.md", "sample_rows.csv",
                  "reports/level4_test2025_metrics.csv", "reports/level4_cv_metrics.csv",
                  "reports/final_model_metrics.csv", "figures/confusion_model.png", "figures/feature_importance.png",
                  "code/model3_classification/src/predict.py"):
            self.assertIn(n, self.man["files"])
        # the bundle ships the Level 6 (v1) predict.py; Level 7E extended the working copy for v2, so compare with
        # the Level 6 commit instead of the working copy
        import subprocess
        lvl6 = subprocess.run(["git", "show", "30ff016:model3_classification/src/predict.py"], cwd=ROOT,
                              capture_output=True).stdout
        if not lvl6:
            self.skipTest("git history not available")
        self.assertEqual((BUNDLE / "code/model3_classification/src/predict.py").read_bytes().replace(b"\r\n", b"\n"),
                         lvl6.replace(b"\r\n", b"\n"))

    def test_sample_rows_rules(self):
        with open(BUNDLE / "sample_rows.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertLessEqual(len(rows), 30)
        cols = list(rows[0])
        self.assertEqual(cols, ["block_name", "district_name", "state", "block_lgd", "district_lgd_code",
                                "target_year", *self.meta["feature_names"], "true_label"])
        for c in cols:
            low = c.lower()
            self.assertFalse(any(w in low.split("_") for w in ("lat", "lon", "longitude", "latitude", "coord",
                                                                "id", "reading")), c)
        self.assertTrue(all(r["block_name"] for r in rows))
        self.assertEqual({r["true_label"] for r in rows}, set(self.meta["class_order"]))

    def test_no_checkpoint_or_raw_files(self):
        for n in self.man["files"]:
            self.assertFalse(n.endswith((".sqlite", ".sqlite-wal", ".db", ".gz", ".parquet")), n)
            self.assertNotIn("checkpoint", n.lower())
            self.assertNotIn("raw", n.lower().split("/"))

    def test_final_metrics_equal_level4_json(self):
        t = json.loads((ROOT / "reports" / "level4_test2025.json").read_text(encoding="utf-8"))
        s = t["datasets"]["MANUAL_GE2"]["scores"]
        with open(BUNDLE / "reports" / "final_model_metrics.csv", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                self.assertEqual(float(r["macro_f1"]), s[r["method"]]["overall"]["macro_f1"])
                self.assertEqual(float(r["balanced_accuracy"]), s[r["method"]]["overall"]["balanced_accuracy"])


@unittest.skipUnless(NB.is_file() and "classification-allindia-v3" not in NB.read_text(encoding="utf-8"),
                     "v1 notebook not present (Level 5 replaced it with v3; see allindia_l5.demo check)")
class NotebookTests(unittest.TestCase):
    def test_structure(self):
        nb = json.loads(NB.read_text(encoding="utf-8"))
        src = ["".join(c["source"]) for c in nb["cells"]]
        config = [s for s in src if "BUNDLE_SOURCE =" in s]
        self.assertEqual(len(config), 1, "exactly one configuration cell sets BUNDLE_SOURCE")
        self.assertIn("CONFIGURATION", config[0])
        self.assertEqual(src.index(config[0]), 1, "configuration cell is at the top")
        joined = "\n".join(src)
        for needle in ("pip", "model_sha256", "final_model_metrics.csv", "confusion_model.png",
                       "SAMPLE_INDEX", "ABSTAIN_INSUFFICIENT_DATA", "Limitations", "from model3_classification.src import predict"):
            self.assertIn(needle, joined)
        self.assertTrue(all(c.get("outputs", []) == [] for c in nb["cells"] if c["cell_type"] == "code"),
                        "the committed source notebook has no outputs (the executed copy is separate)")


if __name__ == "__main__":
    unittest.main()
