import json
import unittest

from helpers import FIXTURES, run_cli

import find_dependencies as fd

APP = FIXTURES / "app"


def refs_for(obj, columns=None):
    refs, dynamic, _ = fd.find_references(APP, [obj] if obj else [], columns or [])
    return refs, dynamic


def by_file(refs):
    return {(r.file.split("/")[-1], r.line): r for r in refs}


class ProcedureCallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.refs, cls.dynamic = refs_for("dbo.usp_GetInvoices")
        cls.idx = by_file(cls.refs)

    def test_finds_callers_in_every_language(self):
        langs = {r.language for r in self.refs if r.confidence == "confirmed"}
        self.assertTrue({"csharp", "java", "xml", "node", "python", "sql"} <= langs, langs)

    def test_dapper_named_args_from_anonymous_object(self):
        r = self.idx[("InvoiceRepository.cs", 15)]
        self.assertEqual((r.kind, r.binding), ("procedure-call", "named"))
        self.assertEqual(r.named_args, ["@CustomerId", "@From"])  # not args of later methods

    def test_raw_exec_string_in_csharp(self):
        r = self.idx[("InvoiceRepository.cs", 32)]
        self.assertEqual(r.named_args, ["@CustomerId"])

    def test_constant_holding_name_is_possible(self):
        r = self.idx[("InvoiceRepository.cs", 9)]
        self.assertEqual((r.kind, r.confidence), ("string-constant", "possible"))

    def test_jdbc_mybatis_and_odbc_call_escape_are_positional(self):
        for key in [("InvoiceDao.java", 18), ("InvoiceMapper.xml", 4), ("repository.py", 17)]:
            with self.subTest(key=key):
                r = self.idx[key]
                self.assertEqual((r.kind, r.binding, r.positional_args), ("procedure-call", "positional", 2))

    def test_node_mssql_inputs_before_execute(self):
        r = self.idx[("invoices.ts", 8)]
        self.assertEqual(r.named_args, ["@CustomerId", "@Status"])

    def test_sql_exec_named_args_and_enclosing_proc(self):
        r = self.idx[("usp_MonthEnd.sql", 7)]
        self.assertEqual((r.kind, r.binding, r.enclosing), ("sql-exec", "named", "dbo.usp_MonthEnd"))

    def test_commented_out_sql_and_node_modules_ignored(self):
        self.assertNotIn(("usp_MonthEnd.sql", 6), self.idx)
        self.assertFalse(any("node_modules" in r.file for r in self.refs))

    def test_dynamic_call_sites_reported_as_limitations(self):
        files = {d.file.split("/")[-1] for d in self.dynamic}
        self.assertEqual(files, {"InvoiceRepository.cs", "invoices.ts", "repository.py"})


class TableAndColumnTests(unittest.TestCase):
    def test_orm_mappings_for_table(self):
        refs, _ = refs_for("dbo.Invoice")
        kinds = {(r.file.split("/")[-1], r.kind) for r in refs}
        for expected in [("BillingContext.cs", "orm-mapping"), ("BillingContext.cs", "orm-raw-sql"),
                         ("InvoiceEntity.java", "orm-mapping"), ("InvoiceMapper.xml", "raw-sql"),
                         ("schema.prisma", "orm-mapping"), ("invoices.ts", "query-builder"),
                         ("repository.py", "orm-mapping"), ("usp_MonthEnd.sql", "sql-reference")]:
            self.assertIn(expected, kinds)

    def test_column_mappings_only_from_sql_and_orm(self):
        refs, _ = refs_for(None, ["Notes"])
        files = sorted({r.file.split("/")[-1] for r in refs})
        self.assertEqual(files, ["BillingContext.cs", "InvoiceEntity.java", "invoices.ts", "repository.py", "schema.prisma", "tables.sql"])

    def test_class_names_not_reported_by_default(self):
        refs, _ = refs_for("dbo.Invoice")
        self.assertFalse(any("public class Invoice" in r.snippet for r in refs))


class CliTests(unittest.TestCase):
    def test_from_sql_collects_objects_and_columns(self):
        objs, cols = fd.objects_from_sql(FIXTURES / "sqlserver" / "migrations" / "V2026_12_07__invoice_changes.sql")
        self.assertIn("dbo.Invoice", objs)
        self.assertIn("dbo.usp_GetInvoiceTotals", objs)
        self.assertTrue({"Notes", "InvoiceNo", "LegacyCode"} <= set(cols))

    def test_markdown_report(self):
        code, out, _ = run_cli(fd.main, "--repo", APP, "dbo.usp_GetInvoices", "dbo.usp_DoesNotExist")
        self.assertEqual(code, 0)
        self.assertIn("# Dependency impact map", out)
        self.assertIn("**Not found** in this repository: `dbo.usp_DoesNotExist`", out)
        self.assertIn("dynamic call site", out)

    def test_json_report(self):
        code, out, _ = run_cli(fd.main, "--repo", APP, "--format", "json", "dbo.usp_PostInvoice")
        data = json.loads(out)
        self.assertEqual(data["summary"]["dbo.usp_PostInvoice"]["confirmed"], 5)  # 4 callers + its definition

    def test_bad_repo(self):
        self.assertEqual(run_cli(fd.main, "--repo", APP / "missing", "x")[0], 2)


if __name__ == "__main__":
    unittest.main()
