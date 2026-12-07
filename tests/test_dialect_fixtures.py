"""Golden tests: real-world SQL per dialect, annotated inline with the findings it must produce.

Every line that should be reported carries '-- expect: SEVERITY rule-id'. The scanner must
report exactly those findings: nothing missing (false negatives) and nothing extra (noise).
"""
import unittest
from pathlib import Path

from helpers import FIXTURES, expected_findings

import sql_guard

DIALECT_DIR = FIXTURES / "dialects"


class DialectFixtureTests(unittest.TestCase):
    def check(self, path: Path, dialect: str):
        text = path.read_text(encoding="utf-8")
        expected = expected_findings(text)
        got = {(f["line"], f["severity"], f["rule"]) for f in sql_guard.scan_text(text, str(path), dialect)}
        self.assertEqual(
            got, expected,
            f"\n{path.relative_to(FIXTURES)} [{dialect}]\n  missing: {sorted(expected - got)}\n  extra:   {sorted(got - expected)}")

    def test_fixtures_with_explicit_dialect(self):
        files = sorted(DIALECT_DIR.rglob("*.sql"))
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            with self.subTest(path=path.name):
                self.check(path, path.parent.name)

    def test_fixtures_with_auto_dialect_detection(self):
        for path in sorted(DIALECT_DIR.rglob("*.sql")):
            with self.subTest(path=path.name):
                self.assertEqual(sql_guard.detect_dialect(path.read_text(encoding="utf-8")), path.parent.name)
                self.check(path, "auto")


if __name__ == "__main__":
    unittest.main()
