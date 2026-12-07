import json
import tempfile
import unittest
from pathlib import Path

from helpers import FIXTURES, run_cli

import migration_plan as mp

SS = FIXTURES / "sqlserver"
MIGRATION = SS / "migrations" / "V2026_12_07__invoice_changes.sql"
BEFORE, AFTER = SS / "schema" / "before.sql", SS / "schema" / "after.sql"


def plan(*args):
    code, out, err = run_cli(mp.main, "plan", *args, "--format", "json")
    assert code == 0, err
    return json.loads(out)


def step(data, kind, obj_contains=""):
    return next(s for s in data["steps"] if s["kind"] == kind and obj_contains in s["summary"])


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = plan(MIGRATION, "--before", BEFORE)

    def test_update_without_where_is_called_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "m.sql"
            f.write_text("UPDATE dbo.T SET A = 1;\nUPDATE dbo.T SET B = 2 WHERE B IS NULL;\n")
            steps = plan(f)["steps"]
        notes = [" ".join(s["notes"]) for s in steps]
        self.assertIn("No WHERE clause", notes[0])
        self.assertNotIn("No WHERE clause", notes[1])

    def test_overall_and_step_count(self):
        self.assertEqual(self.data["overall_risk"], "HIGH")
        self.assertEqual(len(self.data["steps"]), 10)

    def test_not_null_without_default(self):
        s = step(self.data, "add_column", "Region")
        self.assertEqual(s["risk"], "HIGH")
        self.assertIn("rows_that_block_not_null", s["prechecks"][0])

    def test_narrowing_type_is_irreversible_with_precheck(self):
        s = step(self.data, "alter_column_type", "Notes")
        self.assertEqual((s["risk"], s["reversible"], s["phase"]), ("HIGH", "no", "contract"))
        self.assertIn("LEN(Notes) > 200", s["prechecks"][0])
        self.assertIn("ALTER COLUMN Notes NVARCHAR(500) NULL", s["rollback_sql"])

    def test_rename_rollback(self):
        s = step(self.data, "rename_column")
        self.assertEqual(s["rollback_sql"], "EXEC sp_rename 'dbo.Invoice.InvoiceNumber', 'InvoiceNo', 'COLUMN';")

    def test_unique_constraint_duplicate_check(self):
        s = step(self.data, "add_constraint")
        self.assertIn("GROUP BY InvoiceNumber HAVING COUNT(*) > 1", s["prechecks"][0])

    def test_dropped_index_restored_from_before_schema(self):
        s = step(self.data, "drop_index")
        self.assertTrue(s["rollback_sql"].startswith("CREATE NONCLUSTERED INDEX IX_Invoice_Customer ON dbo.Invoice"))

    def test_online_index_has_no_lock_warning(self):
        s = step(self.data, "create_index")
        self.assertFalse(any("ONLINE" in n for n in s["notes"]))

    def test_data_change_backup_uses_same_where(self):
        s = step(self.data, "data_change")
        self.assertIn("WHERE SourceSystem IS NULL", s["prechecks"][0])
        self.assertEqual(s["reversible"], "no")

    def test_dropped_column_needs_backup(self):
        s = step(self.data, "drop_column")
        self.assertEqual(s["reversible"], "no")
        self.assertIn("ADD LegacyCode VARCHAR(20) NULL", s["rollback_sql"])

    def test_procedure_contract_break_detected(self):
        s = step(self.data, "create_or_alter_routine")
        self.assertEqual((s["risk"], s["phase"]), ("HIGH", "contract"))
        self.assertTrue(any("@SourceSystem" in n for n in s["notes"]))
        self.assertIn("@CustomerId INT\nAS", s["rollback_sql"])  # previous body restored

    def test_rollback_script_is_reverse_order_and_flags_irreversible(self):
        script = self.data["rollback_script"]
        self.assertLess(script.index("-- Step 10"), script.index("-- Step 1:"))
        self.assertEqual(script.count("[NOT REVERSIBLE"), 3)

    def test_without_before_schema_marks_manual(self):
        data = plan(MIGRATION)
        self.assertEqual(step(data, "drop_index")["reversible"], "manual")
        self.assertEqual(step(data, "create_or_alter_routine")["reversible"], "manual")

    def test_alter_column_without_nullability_warning(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "m.sql"
            m.write_text("ALTER TABLE dbo.Invoice ALTER COLUMN Total DECIMAL(19,4);\n", encoding="utf-8")
            s = plan(m, "--before", BEFORE)["steps"][0]
            self.assertTrue(s["notes"][0].startswith("Total is NOT NULL today"))
            self.assertTrue(any("IX_Invoice_Customer" in n for n in s["notes"]))  # index blocks ALTER COLUMN

    def test_markdown_sections_and_rollback_file(self):
        with tempfile.TemporaryDirectory() as d:
            out_file = Path(d) / "rollback.sql"
            code, out, _ = run_cli(mp.main, "plan", MIGRATION, "--before", BEFORE, "--rollback-out", out_file)
            self.assertEqual(code, 0)
            for heading in ("## Steps", "## Pre-deployment checks", "## Release sequencing", "## Draft rollback script"):
                self.assertIn(heading, out)
            self.assertTrue(out_file.read_text().startswith("-- DRAFT ROLLBACK"))


class TextFormatTests(unittest.TestCase):
    def test_compact_text_view(self):
        demo = Path(__file__).resolve().parents[1] / "docs" / "demo" / "db"
        code, out, _ = run_cli(mp.main, "plan", demo / "V2026_12_10__invoice_branch.sql", "--before", demo / "schema.sql",
                               "--before", demo / "usp_GetInvoices.sql", "--format", "text")
        self.assertEqual(code, 0)
        self.assertIn("risk HIGH", out)
        self.assertIn("! Contract break: @From: Renamed to @FromDate", out)
        self.assertIn("Release N+1  Create or alter procedure dbo.usp_GetInvoices", out)


class DiffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        code, out, err = run_cli(mp.main, "diff", BEFORE, AFTER, "--format", "json")
        assert code == 0, err
        cls.data = json.loads(out)

    def test_changes_found(self):
        kinds = [s["kind"] for s in self.data["steps"]]
        for k in ("create_table", "add_column", "alter_column_type", "add_constraint", "drop_index", "create_index",
                  "create_or_alter_routine", "drop_column"):
            self.assertIn(k, kinds)

    def test_safe_ordering(self):
        kinds = [s["kind"] for s in self.data["steps"]]
        self.assertLess(kinds.index("drop_index"), kinds.index("alter_column_type"))
        self.assertLess(kinds.index("add_column"), kinds.index("drop_column"))

    def test_possible_rename_flagged(self):
        s = next(s for s in self.data["steps"] if s["kind"] == "add_column" and "InvoiceNumber" in s["summary"])
        self.assertEqual(s["possible_rename"], "InvoiceNo")

    def test_forward_script_keeps_explicit_nullability_and_inline_pk(self):
        fwd = self.data["forward_script"]
        self.assertIn("ALTER COLUMN Total DECIMAL(19,4) NOT NULL;", fwd)
        self.assertIn("AuditId   BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY", fwd)

    def test_diff_folders(self):
        with tempfile.TemporaryDirectory() as d:
            b, a = Path(d, "before"), Path(d, "after")
            b.mkdir(), a.mkdir()
            (b / "t.sql").write_text("CREATE TABLE dbo.T (Id INT NOT NULL);", encoding="utf-8")
            (a / "t.sql").write_text("CREATE TABLE dbo.T (Id INT NOT NULL, Name NVARCHAR(50) NULL);", encoding="utf-8")
            code, out, _ = run_cli(mp.main, "diff", b, a, "--format", "json")
            self.assertEqual([s["summary"] for s in json.loads(out)["steps"]], ["Add column dbo.T.Name NVARCHAR(50)"])


class OtherDialectTests(unittest.TestCase):
    def test_postgres_rollback_syntax(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "V1.sql"
            m.write_text("ALTER TABLE orders RENAME COLUMN ref TO external_ref;\n"
                         "CREATE INDEX CONCURRENTLY idx_orders_ref ON orders (external_ref);\n"
                         "ALTER TABLE orders ALTER COLUMN customer_id SET NOT NULL;\n", encoding="utf-8")
            data = plan(m, "--dialect", "postgres")
            rb = [s["rollback_sql"] for s in data["steps"]]
            self.assertEqual(rb, ["ALTER TABLE orders RENAME COLUMN external_ref TO ref;",
                                  "DROP INDEX IF EXISTS idx_orders_ref;",
                                  "ALTER TABLE orders ALTER COLUMN customer_id DROP NOT NULL;"])
            self.assertIn("null_rows", data["steps"][2]["prechecks"][0])

    def test_mysql_rename_table_and_modify(self):
        with tempfile.TemporaryDirectory() as d:
            before = Path(d) / "b.sql"
            before.write_text("CREATE TABLE `orders` (`id` INT NOT NULL, `status` VARCHAR(20) NOT NULL) ENGINE=InnoDB;", encoding="utf-8")
            m = Path(d) / "m.sql"
            m.write_text("ALTER TABLE `orders` MODIFY COLUMN `status` VARCHAR(10) NOT NULL;\nRENAME TABLE `orders` TO `sales_orders`;\n", encoding="utf-8")
            data = plan(m, "--before", before)
            self.assertEqual(data["dialect"], "mysql")
            self.assertEqual(data["steps"][0]["rollback_sql"], "ALTER TABLE orders MODIFY COLUMN status VARCHAR(20) NOT NULL;")
            self.assertIn("CHAR_LENGTH(status) > 10", data["steps"][0]["prechecks"][0])
            self.assertEqual(data["steps"][1]["rollback_sql"], "RENAME TABLE sales_orders TO orders;")

    def test_unrecognised_statement_is_manual(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "m.sql"
            m.write_text("CREATE SYNONYM dbo.Inv FOR dbo.Invoice;\n", encoding="utf-8")
            s = plan(m, "--dialect", "sqlserver")["steps"][0]
            self.assertEqual((s["kind"], s["reversible"]), ("unrecognised", "manual"))


if __name__ == "__main__":
    unittest.main()
