import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import FIXTURES

import contracts as c


def diff(before: str, after: str, **kw):
    return c.diff_contracts(c.build_contract({"a.sql": before}), c.build_contract({"a.sql": after}), **kw)


def rules(changes):
    return {(ch.rule, ch.subject) for ch in changes}


T = "CREATE TABLE dbo.T (Id INT NOT NULL, Name NVARCHAR(100) NULL, Amount DECIMAL(18,2) NOT NULL DEFAULT (0));"


class TableRuleTests(unittest.TestCase):
    def test_identical_is_empty(self):
        self.assertEqual(diff(T, T), [])

    def test_column_rules(self):
        self.assertIn(("column-removed", "Name"), rules(diff(T, T.replace(" Name NVARCHAR(100) NULL,", ""))))
        self.assertIn(("column-type-narrowed", "Name"), rules(diff(T, T.replace("NVARCHAR(100)", "NVARCHAR(50)"))))
        self.assertIn(("column-type-widened", "Name"), rules(diff(T, T.replace("NVARCHAR(100)", "NVARCHAR(200)"))))
        self.assertIn(("column-type-changed", "Id"), rules(diff(T, T.replace("Id INT", "Id UNIQUEIDENTIFIER"))))
        self.assertIn(("column-now-required", "Name"), rules(diff(T, T.replace("NVARCHAR(100) NULL", "NVARCHAR(100) NOT NULL"))))
        self.assertIn(("column-now-nullable", "Id"), rules(diff(T, T.replace("Id INT NOT NULL", "Id INT NULL"))))
        self.assertIn(("column-default-removed", "Amount"), rules(diff(T, T.replace(" DEFAULT (0)", ""))))

    def test_added_columns(self):
        self.assertIn(("column-added", "X"), rules(diff(T, T.replace(");", ", X INT NULL);"))))
        self.assertIn(("column-added", "X"), rules(diff(T, T.replace(");", ", X INT NOT NULL DEFAULT 0);"))))
        self.assertIn(("column-added-required", "X"), rules(diff(T, T.replace(");", ", X INT NOT NULL);"))))

    def test_columns_named_like_table_clauses(self):
        """Regression: Period/Key/Index/Check/Unique are valid column names, not PERIOD FOR / KEY ... clauses."""
        sql = ("CREATE TABLE dbo.T (Id INT, Period CHAR(6) NULL, [Key] INT, Check BIT, Unique INT, "
               "CONSTRAINT PK_T PRIMARY KEY (Id), CHECK (Id > 0), UNIQUE (Period), PERIOD FOR SYSTEM_TIME (a, b));")
        t = c.build_contract({"a.sql": sql}).table("dbo.T")
        self.assertEqual(list(t.columns), ["id", "period", "key", "check", "unique"])
        self.assertEqual(len(t.constraints), 4)
        self.assertIn(("column-removed", "Period"), rules(diff(sql, sql.replace(" Period CHAR(6) NULL,", ""))))

    def test_possible_rename_hint(self):
        ch = diff(T, T.replace("Name NVARCHAR", "FullName NVARCHAR"))
        removed = next(x for x in ch if x.rule == "column-removed")
        self.assertIn("possibly renamed to FullName", removed.message)

    def test_table_and_routine_add_remove(self):
        self.assertIn(("table-removed", "dbo.T"), rules(diff(T, "")))
        self.assertIn(("table-added", "dbo.T"), rules(diff("", T)))
        v = "CREATE VIEW dbo.V AS SELECT Id, Name FROM dbo.T;"
        self.assertIn(("routine-removed", "dbo.V"), rules(diff(v, "")))
        self.assertIn(("result-column-removed", "result set 1"), rules(diff(v, v.replace(", Name", ""))))

    def test_levels_and_include_safe(self):
        ch = diff(T, T.replace(");", ", X INT NULL);"), include_safe=False)
        self.assertEqual(ch, [])
        self.assertEqual(c.RULES["column-removed"][0], "breaking")

    def test_every_rule_used_by_tools_is_catalogued(self):
        import proc_compat
        for _, _, rule in proc_compat._RULE_PATTERNS:
            for r in rule.split("|"):
                self.assertIn(r, c.RULES)


class LoadingTests(unittest.TestCase):
    def test_migrations_applied_in_natural_order(self):
        files = {"m/V10__drop.sql": "ALTER TABLE dbo.T DROP COLUMN Name;", "m/V2__create.sql": T}
        sch = c.build_contract(files)
        self.assertEqual(list(sch.table("dbo.T").columns), ["id", "amount"])

    def test_contract_lock_file_shape(self):
        sch = c.load_contract(FIXTURES / "app", ["database"])
        d = c.contract_to_dict(sch)
        self.assertEqual(sorted(d["tables"]), ["dbo.Customer", "dbo.Invoice", "dbo.InvoicePosting"])
        self.assertEqual(d["routines"]["dbo.usp_GetInvoices"]["params"][0]["name"], "@CustomerId")
        self.assertEqual(d["routines"]["dbo.vw_OpenInvoices"]["kind"], "view")

    def test_references_to_removed_column(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "app"
            shutil.copytree(FIXTURES / "app", repo)
            before = c.load_contract(repo, ["database"])
            tables = repo / "database" / "schema" / "tables.sql"
            tables.write_text(tables.read_text(encoding="utf-8").replace("    Notes       NVARCHAR(500) NULL,\n", ""), encoding="utf-8")
            changes = c.diff_contracts(before, c.load_contract(repo, ["database"]))
            refs = c.references_to_removed(repo, changes)
        self.assertEqual(sorted(Path(r.location).name.split(":")[0] for r in refs),
                         ["BillingContext.cs", "BillingContext.cs", "InvoiceEntity.java", "invoices.ts", "repository.py", "schema.prisma"])


if __name__ == "__main__":
    unittest.main()
