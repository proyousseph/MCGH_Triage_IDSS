"""Confirm the tests run on the supported Python 3.13 environment."""

import sys
import unittest
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class EnvironmentTests(unittest.TestCase):
    def test_python_313_and_pinned_requirements(self):
        self.assertEqual(sys.version_info[:2], (3, 13))
        self.assertGreaterEqual(sys.version_info[2], 2)
        missing = []
        mismatched = []
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
            name, operator, pinned = line.partition("==")
            if operator != "==" or not name.strip():
                continue
            package = name.strip()
            try:
                installed = version(package)
            except PackageNotFoundError:
                missing.append(package)
                continue
            if installed != pinned.strip():
                mismatched.append(f"{package} {installed} != {pinned.strip()}")
        self.assertEqual(missing, [])
        self.assertEqual(mismatched, [])
