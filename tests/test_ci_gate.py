import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import FIXTURES, run_cli

import ci_gate

GIT = shutil.which("git")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"})


@unittest.skipUnless(GIT, "git not available")
class GateTests(unittest.TestCase):
    def setUp(self):
        # Isolate from the CI runner: no automatic annotations, no writes to the real job summary.
        env = mock.patch.dict(os.environ, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for k in ("GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY", "GITHUB_BASE_REF"):
            os.environ.pop(k, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "app"
        shutil.copytree(FIXTURES / "app", self.repo, ignore=shutil.ignore_patterns("node_modules"))
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.proc = self.repo / "database" / "procs" / "usp_GetInvoices.sql"
        self.tables = self.repo / "database" / "schema" / "tables.sql"

    def tearDown(self):
        self.tmp.cleanup()

    def edit(self, path, old, new):
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def config(self, **cfg):
        (self.repo / "sqlguard.json").write_text(json.dumps(cfg), encoding="utf-8")

    def gate(self, *extra):
        code, out, err = run_cli(ci_gate.main, "--repo", self.repo, "--base", "main", "--format", "json", "--today", "2026-12-07", *extra)
        data = json.loads(out) if out.strip().startswith("{") else None
        return code, data, err

    def actions(self, data):
        return {(v["rule"], v["subject"], v["action"]) for v in data["violations"]}

    def test_no_changes_passes(self):
        code, data, _ = self.gate()
        self.assertEqual((code, data["result"], data["violations"]), (0, "pass", []))

    def test_compatible_change_passes(self):
        self.edit(self.proc, "    @Count      INT = NULL OUTPUT\n", "    @Count      INT = NULL OUTPUT,\n    @BranchId   INT = NULL\n")
        self.edit(self.tables, "    Closed ", "    Region      NVARCHAR(10)  NULL,\n    Closed ")
        code, data, _ = self.gate()
        self.assertEqual(code, 0)
        self.assertIn(("param-appended", "@BranchId", "off"), self.actions(data))

    def test_renamed_parameter_fails_with_call_sites(self):
        self.edit(self.proc, "@Status     CHAR(1)", "@StatusCode CHAR(1)")
        self.edit(self.proc, "i.Status = @Status;", "i.Status = @StatusCode;")
        code, data, _ = self.gate()
        self.assertEqual(code, 1)
        errors = {(v["rule"], v["file"], v["line"]) for v in data["violations"] if v["action"] == "error"}
        self.assertIn(("param-renamed", "database/procs/usp_GetInvoices.sql", 1), errors)
        self.assertIn(("call-site-unknown-param", "node/src/invoices.ts", 8), errors)
        self.assertIn(("call-site-unknown-param", "database/procs/usp_MonthEnd.sql", 7), errors)

    def test_dropped_column_flags_every_reference(self):
        self.edit(self.tables, "    Notes       NVARCHAR(500) NULL,\n", "")
        code, data, _ = self.gate()
        self.assertEqual(code, 1)
        refs = sorted(v["file"] for v in data["violations"] if v["rule"] == "reference-to-removed")
        self.assertEqual(refs, ["dotnet/Data/BillingContext.cs", "dotnet/Data/BillingContext.cs",
                                "java/src/main/java/com/acme/InvoiceEntity.java", "node/prisma/schema.prisma",
                                "node/src/invoices.ts", "python/billing/repository.py"])

    def test_rule_override_and_level_off(self):
        self.edit(self.tables, "Total       DECIMAL(18,2)", "Total       DECIMAL(19,2)")  # widened: risky
        code, data, _ = self.gate()
        self.assertEqual(code, 0)
        self.assertIn(("column-type-widened", "Total", "warn"), self.actions(data))
        self.config(rules={"column-type-widened": "error"})
        self.assertEqual(self.gate()[0], 1)
        self.config(levels={"risky": "off"})
        code, data, _ = self.gate()
        self.assertIn(("column-type-widened", "Total", "off"), self.actions(data))

    def test_waivers_reason_and_expiry(self):
        self.edit(self.tables, "    Period      CHAR(6)       NULL,\n", "")
        waiver = {"rule": "column-removed", "object": "dbo.Invoice", "subject": "Period",
                  "reason": "unused, approved CHG-1", "expires": "2027-01-31"}
        self.config(waivers=[waiver], check_callers=False)
        code, data, _ = self.gate()
        self.assertEqual(code, 0)
        self.assertIn(("column-removed", "Period", "waived"), self.actions(data))
        self.config(waivers=[{**waiver, "expires": "2026-01-01"}], check_callers=False)
        code, data, _ = self.gate()
        self.assertEqual(code, 1)
        v = next(v for v in data["violations"] if v["rule"] == "column-removed")
        self.assertEqual(v["reason"], "waiver expired on 2026-01-01")
        self.config(waivers=[{"rule": "column-removed", "expires": "2027-01-31"}])
        code, _, err = self.gate()
        self.assertEqual(code, 2)
        self.assertIn("'reason'", err)

    def test_possible_evidence_never_fails_when_confirmed_required(self):
        self.edit(self.proc, "@Status     CHAR(1)", "@StatusCode CHAR(1)")
        self.config(rules={"call-site-unverified": "error"})
        with mock.patch("find_dependencies._call_site_args", return_value=("unknown", [], None)):
            code, data, _ = self.gate()
        unverified = [v for v in data["violations"] if v["rule"] == "call-site-unverified"]
        self.assertTrue(unverified)
        self.assertTrue(all(v["action"] == "warn" and "possible" in v["reason"] for v in unverified))

    def test_scanner_on_changed_lines_only(self):
        (self.repo / "database" / "cleanup.sql").write_text("DELETE FROM dbo.InvoicePosting;\n", encoding="utf-8")
        code, data, _ = self.gate()
        self.assertEqual(code, 0)  # HIGH scan findings default to warn
        self.assertIn(("scan.unbounded-delete", "DELETE FROM dbo.InvoicePosting", "warn"), self.actions(data))
        self.config(rules={"scan.unbounded-delete": "error"})
        self.assertEqual(self.gate()[0], 1)

    def test_outputs_summary_and_annotations(self):
        self.edit(self.tables, "    Notes       NVARCHAR(500) NULL,\n", "")
        summary = Path(self.tmp.name) / "summary.md"
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": str(summary)}):
            code, out, _ = run_cli(ci_gate.main, "--repo", self.repo, "--base", "main")
        self.assertEqual(code, 1)
        self.assertIn("::error file=node/src/invoices.ts,line=13,title=reference-to-removed%3A dbo.Invoice.Notes::", out)
        md = summary.read_text(encoding="utf-8")
        self.assertIn("Blocking database contract changes", md)
        self.assertIn("| `column-removed` | `dbo.Invoice` |", md)

    def test_json_stays_valid_on_github_actions(self):
        self.edit(self.tables, "    Notes       NVARCHAR(500) NULL,\n", "")
        with mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}):
            code, data, _ = self.gate()
        self.assertEqual((code, data["result"]), (1, "fail"))

    def test_bad_base_and_bad_config(self):
        code, _, err = run_cli(ci_gate.main, "--repo", self.repo, "--base", "nope")
        self.assertEqual(code, 2)
        self.assertIn("fetch-depth: 0", err)
        self.config(rules={"not-a-rule": "error"})
        self.assertEqual(self.gate()[0], 2)
        self.config(levels={"breaking": "fatal"})
        self.assertEqual(self.gate()[0], 2)


if __name__ == "__main__":
    unittest.main()
