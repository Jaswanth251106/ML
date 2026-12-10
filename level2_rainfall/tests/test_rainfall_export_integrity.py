"""Export integrity tests (Step 3 v2 correction, 2026-12-10): manifest, row accounting, no partial publication,
previous export kept. Offline: in-process fake source only."""
from __future__ import annotations

import gzip
import hashlib
import json
import unittest
from unittest import mock

from level2_rainfall.src import rainfall_coverage as cov
from level2_rainfall.tests.fake_wris import FakeWris, Sandbox
from level2_rainfall.tests.test_rainfall_collector import run


class ExportIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def _export(self, cp):
        return cov.export(cp, self.sb.cfg, self.sb.queue, 4)

    def test_manifest_rows_and_hashes_match(self):
        _, cp = run(self.sb, FakeWris(2500))
        try:
            self._export(cp)
        finally:
            cp.close()
        part_dir = self.sb.cfg.path("partitions_dir")
        man = json.loads((part_dir / "export_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man["schema"], "aquaviz.rainfall.export_manifest.v1")
        self.assertEqual(man["rows"], 2500)
        self.assertEqual(man["expected_rows_from_checkpoint"], 2500)
        self.assertTrue(man["files"])
        for f in man["files"]:
            p = part_dir / f["path"]
            data = p.read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), f["sha256"])
            self.assertEqual(len(gzip.decompress(data).decode("utf-8").splitlines()), f["rows"])
        self.assertFalse(part_dir.with_name(part_dir.name + ".__building__").exists())
        self.assertFalse(list(part_dir.rglob("*.part")))

    def test_previous_export_is_kept_not_deleted(self):
        _, cp = run(self.sb, FakeWris(2500))
        try:
            self._export(cp)
            part_dir = self.sb.cfg.path("partitions_dir")
            (part_dir / "marker.txt").write_text("old", encoding="utf-8")
            self._export(cp)
        finally:
            cp.close()
        previous = [p for p in part_dir.parent.iterdir() if p.name.startswith(part_dir.name + ".__previous_")]
        self.assertEqual(len(previous), 1)
        self.assertEqual((previous[0] / "marker.txt").read_text(encoding="utf-8"), "old")
        self.assertTrue((part_dir / "export_manifest.json").exists())
        self.assertFalse((part_dir / "marker.txt").exists())

    def test_row_mismatch_refuses_to_publish(self):
        _, cp = run(self.sb, FakeWris(2500))
        part_dir = self.sb.cfg.path("partitions_dir")
        try:
            real = cov._Partitions.manifest

            def short(self_):
                m = real(self_)
                m["rows"] -= 1
                return m
            with mock.patch.object(cov._Partitions, "manifest", short):
                with self.assertRaises(RuntimeError):
                    self._export(cp)
        finally:
            cp.close()
        self.assertFalse(part_dir.exists())                       # nothing published
        self.assertTrue(part_dir.with_name(part_dir.name + ".__building__").exists())   # left for inspection


if __name__ == "__main__":
    unittest.main()
