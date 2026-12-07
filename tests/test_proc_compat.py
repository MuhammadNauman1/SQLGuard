import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import FIXTURES, run_cli

import proc_compat as pc
from sqlschema import parse_actions

PROCS = FIXTURES / "sqlserver" / "procs"
V1, V2, SAFE = (PROCS / f"usp_GetInvoices.{v}.sql" for v in ("v1", "v2", "v2_safe"))


def routine(sql):
    return next(a.detail["routine"] for a in parse_actions(sql, "sqlserver") if "routine" in a.detail)


def issues(old_sql, new_sql):
    return pc.compare(routine(old_sql), routine(new_sql), "dbo.p", None)


def has(found, severity, subject=None, text=None):
    return any(i.severity == severity and (subject is None or i.subject == subject) and (text is None or text in i.message)
               for i in found)


class ParameterTests(unittest.TestCase):
    base = "CREATE PROCEDURE dbo.p @A INT, @B VARCHAR(50) = 'x', @C INT OUTPUT AS SELECT 1 AS One"

    def test_unchanged_is_clean(self):
        self.assertEqual(issues(self.base, self.base), [])

    def test_removed_and_renamed(self):
        found = issues(self.base, "CREATE PROCEDURE dbo.p @A INT, @Bee VARCHAR(50) = 'x', @C INT OUTPUT AS SELECT 1 AS One")
        self.assertTrue(has(found, "BREAKING", "@B", "Renamed to @Bee"))
        found = issues(self.base, "CREATE PROCEDURE dbo.p @A INT, @C INT OUTPUT AS SELECT 1 AS One")
        self.assertTrue(has(found, "BREAKING", "@B", "Removed"))

    def test_new_required_vs_appended_optional(self):
        self.assertTrue(has(issues(self.base, self.base.replace(" AS SELECT", ", @D INT AS SELECT")), "BREAKING", "@D", "required"))
        self.assertTrue(has(issues(self.base, self.base.replace(" AS SELECT", ", @D INT = NULL AS SELECT")), "INFO", "@D", "appended"))

    def test_optional_inserted_in_middle_breaks_positional(self):
        found = issues(self.base, "CREATE PROCEDURE dbo.p @A INT, @New BIT = 0, @B VARCHAR(50) = 'x', @C INT OUTPUT AS SELECT 1 AS One")
        self.assertTrue(has(found, "BREAKING", "@New", "position 2"))

    def test_type_narrow_widen_and_family_change(self):
        self.assertTrue(has(issues(self.base, self.base.replace("VARCHAR(50)", "VARCHAR(20)")), "BREAKING", "@B", "truncate"))
        self.assertTrue(has(issues(self.base, self.base.replace("VARCHAR(50)", "VARCHAR(100)")), "INFO", "@B", "widened"))
        self.assertTrue(has(issues(self.base, self.base.replace("@A INT", "@A BIGINT")), "WARNING", "@A", "int -> long"))
        self.assertTrue(has(issues(self.base, self.base.replace("@A INT", "@A UNIQUEIDENTIFIER")), "BREAKING", "@A", "type family"))
        self.assertTrue(has(issues(self.base, self.base.replace("VARCHAR(50)", "VARCHAR(MAX)")), "INFO", "@B"))

    def test_default_and_output_changes(self):
        self.assertTrue(has(issues(self.base, self.base.replace(" = 'x'", "")), "BREAKING", "@B", "Default 'x' removed"))
        self.assertTrue(has(issues(self.base, self.base.replace("'x'", "'y'")), "WARNING", "@B", "Default changed"))
        self.assertTrue(has(issues(self.base, self.base.replace("@C INT OUTPUT", "@C INT = 0")), "BREAKING", "@C", "No longer OUTPUT"))

    def test_reordered(self):
        found = issues(self.base, "CREATE PROCEDURE dbo.p @B VARCHAR(50) = 'x', @A INT, @C INT OUTPUT AS SELECT 1 AS One")
        self.assertTrue(has(found, "BREAKING", "order"))

    def test_parenthesised_params_and_options(self):
        r = routine("CREATE PROCEDURE dbo.p (@A INT = 1, @B NVARCHAR(10) OUT) WITH RECOMPILE AS SELECT 1 AS x")
        self.assertEqual([(p.name, p.type, p.default, p.output) for p in r.params],
                         [("@A", "INT", "1", False), ("@B", "NVARCHAR(10)", None, True)])


class ResultSetTests(unittest.TestCase):
    def test_column_rename_count_and_order(self):
        old = "CREATE PROCEDURE dbo.p AS SELECT a, b AS Bee, c FROM t"
        self.assertTrue(has(issues(old, "CREATE PROCEDURE dbo.p AS SELECT a, b AS B2, c FROM t"), "BREAKING", text="Bee"))
        self.assertTrue(has(issues(old, "CREATE PROCEDURE dbo.p AS SELECT a, b AS Bee, c, d FROM t"), "INFO", text="at the end"))
        self.assertTrue(has(issues(old, "CREATE PROCEDURE dbo.p AS SELECT a, z, b AS Bee, c FROM t"), "WARNING", text="in the middle"))
        self.assertTrue(has(issues(old, "CREATE PROCEDURE dbo.p AS SELECT c, a, b AS Bee FROM t"), "WARNING", text="order changed"))
        self.assertTrue(has(issues(old, old + "; SELECT 1 AS Extra"), "BREAKING", "count"))

    def test_assignments_inserts_and_subqueries_are_not_result_sets(self):
        r = routine("""CREATE PROCEDURE dbo.p AS BEGIN
            DECLARE @n INT; SELECT @n = COUNT(*) FROM t;
            INSERT INTO #x (a) SELECT a FROM t;
            SELECT a INTO #y FROM t;
            IF EXISTS (SELECT * FROM t) SELECT a, CASE WHEN b = 1 THEN 'y' ELSE 'n' END AS Flag, x.* FROM t x;
        END""")
        self.assertEqual(r.result_sets, [["a", "Flag", "x.*"]])


class FixtureAndCliTests(unittest.TestCase):
    def test_breaking_fixture_with_call_sites(self):
        code, out, _ = run_cli(pc.main, V1, V2, "--repo", FIXTURES / "app", "--format", "json")
        self.assertEqual(code, 1)
        found = [pc.Issue(**i) for i in json.loads(out)["dbo.usp_GetInvoices"]]
        positional = [i for i in found if i.area == "call-site" and i.severity == "BREAKING"]
        self.assertEqual(sorted(i.location.split("/")[-1].split(":")[0] for i in positional),
                         ["InvoiceDao.java", "InvoiceMapper.xml", "repository.py"])
        self.assertTrue(has(found, "BREAKING", "result set 1", "CustomerName"))
        self.assertTrue(has(found, "WARNING", "@Status", "'P' -> 'O'"))
        named_ok = [i for i in found if i.area == "call-site" and i.severity == "INFO"]
        self.assertEqual(len(named_ok), 4)

    def test_safe_change_exits_zero(self):
        code, out, _ = run_cli(pc.main, V1, SAFE)
        self.assertEqual(code, 0)
        self.assertIn("Compatible", out)

    def test_removed_param_at_named_call_site(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "caller.sql").write_text("EXEC dbo.usp_GetInvoices @CustomerId = 1, @Status = 'P';\n", encoding="utf-8")
            new = repo / "new.sql"
            new.write_text(V1.read_text().replace("    @Status     CHAR(1) = 'P',\n", "").replace("AND i.Status = @Status", ""), encoding="utf-8")
            code, out, _ = run_cli(pc.main, V1, new, "--repo", repo, "--format", "text")
            self.assertEqual(code, 1)
            self.assertIn("dbo.usp_GetInvoices: BREAKING [call-site-unknown-param] @Status: Passes @Status", out)

    def test_rename_breaks_named_callers_only(self):
        demo = FIXTURES.parents[1] / "docs" / "demo" / "db"
        code, out, _ = run_cli(pc.main, demo / "usp_GetInvoices.sql", demo / "V2026_12_10__invoice_branch.sql",
                               "--repo", FIXTURES / "app", "--format", "json")
        self.assertEqual(code, 1)
        found = [pc.Issue(**i) for i in json.loads(out)["dbo.usp_GetInvoices"]]
        broken = sorted((i.location.split("/")[-1], i.subject) for i in found if i.area == "call-site" and i.severity == "BREAKING")
        self.assertEqual(broken, [("InvoiceRepository.cs:15", "@From"), ("invoices.ts:8", "@Status"), ("usp_MonthEnd.sql:7", "@Status")])
        ok = {i.location.split("/")[-1].split(":")[0] for i in found if i.area == "call-site" and i.severity == "INFO"}
        self.assertTrue({"InvoiceDao.java", "InvoiceMapper.xml", "repository.py"} <= ok)  # positional: unaffected by renames
        params = [(i.severity, i.subject) for i in found if i.area == "parameter"]
        self.assertEqual(sorted(params), [("BREAKING", "@From"), ("BREAKING", "@Status"), ("INFO", "@BranchId")])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_git_base(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
            git("init", "-q")
            proc = repo / "usp_GetInvoices.sql"
            proc.write_text(V1.read_text(), encoding="utf-8")
            git("add", ".")
            git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "v1")
            proc.write_text(V2.read_text(), encoding="utf-8")
            code, out, _ = run_cli(pc.main, "--git-base", "HEAD", proc)
            self.assertEqual(code, 1)
            self.assertIn("Breaking", out)

    def test_missing_file(self):
        self.assertEqual(run_cli(pc.main, PROCS / "nope.sql", V2)[0], 2)


if __name__ == "__main__":
    unittest.main()
