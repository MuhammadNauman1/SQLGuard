"""SQLGlot/SQLFluff integration. Tests needing the tools skip when they are not installed;
the 'not installed' path is tested by hiding the modules."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import run_cli

import external_checks as ext
import sql_guard

HAS_SQLGLOT = importlib.util.find_spec("sqlglot") is not None
HAS_SQLFLUFF = importlib.util.find_spec("sqlfluff") is not None


class NotInstalledTests(unittest.TestCase):
    def test_missing_tools_are_skipped_not_fatal(self):
        with mock.patch.dict(sys.modules, {"sqlglot": None, "sqlglot.errors": None, "sqlfluff": None, "sqlfluff.core": None}):
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "a.sql"
                f.write_text("SELECT a FROM t WHERE id = 1;", encoding="utf-8")
                code, out, _ = run_cli(sql_guard.main, "--sqlglot", "--sqlfluff", "--format", "json", f)
                data = json.loads(out)
                self.assertEqual(code, 0)
                self.assertEqual(data["tools"], {"sqlglot": "not installed", "sqlfluff": "not installed"})
                code, _, err = run_cli(sql_guard.main, "--sqlglot", "--require-tools", f)
                self.assertEqual(code, 2)
                self.assertIn("pip install sqlglot", err)


@unittest.skipUnless(HAS_SQLGLOT, "sqlglot not installed")
class SqlglotTests(unittest.TestCase):
    def test_parse_error_line_across_go_batches(self):
        text = "SELECT a FROM dbo.t;\nGO\nSELECT a\nFROM dbo.t WHERE\n"
        found = ext.sqlglot_findings(text, "a.sql", "sqlserver")
        self.assertEqual([(f["line"], f["rule"]) for f in found], [(4, "sqlglot-parse-error")])

    def test_valid_tsql_procedure_parses(self):
        text = "CREATE OR ALTER PROCEDURE dbo.p @a INT AS BEGIN SET NOCOUNT ON; SELECT a FROM t WITH (NOLOCK) WHERE x = @a; END\nGO\n"
        self.assertEqual(ext.sqlglot_findings(text, "a.sql", "sqlserver"), [])


@unittest.skipUnless(HAS_SQLFLUFF, "sqlfluff not installed")
class SqlfluffTests(unittest.TestCase):
    def test_default_correctness_rules_without_repo_config(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.sql"
            text = "select a from t where b = null\n"  # lower-case keywords: layout rules must stay quiet
            f.write_text(text, encoding="utf-8")
            rules = [x["rule"] for x in ext.sqlfluff_findings(text, str(f), "postgres")]
            self.assertEqual(rules, ["sqlfluff-CV05"])

    def test_repo_config_is_respected(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".sqlfluff").write_text("[sqlfluff]\nrules = CP01\n", encoding="utf-8")
            f = Path(d) / "a.sql"
            text = "SELECT a from t where b = null\n"
            f.write_text(text, encoding="utf-8")
            rules = {x["rule"] for x in ext.sqlfluff_findings(text, str(f), "postgres")}
            self.assertEqual(rules, {"sqlfluff-CP01"})

    def test_cli_integration(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.sql"
            f.write_text("SELECT a FROM dbo.t WHERE b = NULL\nGO\n", encoding="utf-8")
            code, out, _ = run_cli(sql_guard.main, "--sqlfluff", "--sqlglot", "--format", "json", f)
            data = json.loads(out)
            self.assertIn("sqlfluff-CV05", {x["rule"] for x in data["findings"]})
            self.assertTrue(data["tools"]["sqlfluff"].startswith("available"))


if __name__ == "__main__":
    unittest.main()
