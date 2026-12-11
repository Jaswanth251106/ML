"""Level 7A: the old M8 baseline script is retired and must refuse to run (it lacks label_posted <= C(T*))."""
from __future__ import annotations

import contextlib
import io
import unittest

from model3_classification.experiments import train_baseline


class RetiredScriptTests(unittest.TestCase):
    def test_train_baseline_refuses_every_command(self):
        for argv in (["--plan"], ["--train"], []):
            with self.subTest(argv=argv):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(train_baseline.main(argv), 2)
                self.assertIn("RETIRED", err.getvalue())


if __name__ == "__main__":
    unittest.main()
