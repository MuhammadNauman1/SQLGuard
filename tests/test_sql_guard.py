import contextlib
import importlib.util
import io
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
SKILL_DIR = ROOT / "skills" / "sql-change-guardian"
SCRIPT = SKILL_DIR / "scripts" / "sql_guard.py"
spec = importlib.util.spec_from_file_location("sql_guard", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def rules(sql, dialect="auto"):
    return [(f["severity"], f["rule"]) for f in module.scan_text(sql, "a.sql", dialect)]


def rule_ids(sql, dialect="auto"):
    return {r for _, r in rules(sql, dialect)}


class SkillLayoutTests(unittest.TestCase):
    def test_skill_md_lives_with_references_and_scripts(self):
        skill_md = SKILL_DIR / "SKILL.md"
        self.assertTrue(skill_md.is_file(), "SKILL.md must be inside skills/sql-change-guardian/")
        self.assertFalse((ROOT / "SKILL.md").exists(), "stray root SKILL.md would be a second, divergent copy")
        text = skill_md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: sql-change-guardian\n"))
        for link in re.findall(r"\]\(([^)#]+)\)", text):
            self.assertTrue((SKILL_DIR / link).is_file(), f"broken link in SKILL.md: {link}")
        self.assertIn("scripts/sql_guard.py", text)


class DestructiveDdlTests(unittest.TestCase):
    def test_detects_drop_table(self):
        self.assertIn(("HIGH", "destructive-ddl"), rules("DROP TABLE dbo.Customer;", "sqlserver"))

    def test_truncate_is_high(self):
        self.assertEqual(rules("TRUNCATE TABLE audit_log;")[0], ("HIGH", "destructive-ddl"))

    def test_drop_other_objects(self):
        found = rules("DROP PROCEDURE dbo.usp_X;\nDROP INDEX IX_A ON dbo.T;\nDROP VIEW dbo.V;")
        self.assertEqual(found.count(("MEDIUM", "drop-object")), 3)

    def test_mysql_drop_without_column_keyword(self):
        self.assertIn(("HIGH", "destructive-ddl"), rules("ALTER TABLE `t` DROP legacy_col;"))

    def test_commented_out_and_string_drop_ignored(self):
        self.assertEqual(rules("-- DROP TABLE dbo.Old;\n/* DROP TABLE x; */\nPRINT 'DROP TABLE y';"), [])

    def test_drop_table_reported_once(self):
        self.assertEqual(len(rules("DROP TABLE dbo.CustomerArchive;", "sqlserver")), 1)


class UnscopedDmlTests(unittest.TestCase):
    def test_delete_with_where_on_next_line(self):
        self.assertEqual(rules("DELETE FROM dbo.Invoice\nWHERE InvoiceId = @Id;"), [])

    def test_tsql_delete_without_from(self):
        self.assertIn(("HIGH", "unbounded-delete"), rules("DELETE dbo.Invoice;"))

    def test_update_where_belongs_to_next_statement(self):
        sql = "UPDATE dbo.Invoice SET Paid = 1;\nSELECT Id FROM dbo.Invoice WHERE Id = 1;"
        self.assertIn(("HIGH", "missing-where-update"), rules(sql))

    def test_update_without_semicolons(self):
        sql = "UPDATE dbo.Invoice SET Paid = 1\nSELECT Id FROM dbo.Invoice WHERE Id = 1"
        self.assertIn(("HIGH", "missing-where-update"), rules(sql))

    def test_where_inside_subquery_does_not_scope_update(self):
        sql = "UPDATE t SET a = (SELECT MAX(x) FROM s WHERE s.id = t.id);"
        self.assertIn(("HIGH", "missing-where-update"), rules(sql))

    def test_update_with_case_and_where(self):
        self.assertEqual(rules("UPDATE t SET a = CASE WHEN b = 1 THEN 2 ELSE 3 END WHERE id = 1;"), [])

    def test_join_scoped_update_is_medium(self):
        self.assertIn(("MEDIUM", "missing-where-update"),
                      rules("UPDATE a SET a.x = b.x FROM a INNER JOIN b ON a.id = b.id;"))

    def test_temp_table_delete_is_low(self):
        self.assertEqual(rules("DELETE FROM #Lines;"), [("LOW", "unbounded-delete")])

    def test_non_dml_update_delete_keywords_ignored(self):
        sql = (
            "CREATE TRIGGER tr ON t AFTER INSERT, UPDATE, DELETE AS BEGIN IF UPDATE(x) PRINT 1 END;\n"
            "ALTER TABLE c ADD CONSTRAINT fk FOREIGN KEY (p) REFERENCES p(id) ON DELETE CASCADE ON UPDATE SET NULL;\n"
            "GRANT SELECT, UPDATE, DELETE ON t TO r;\n"
            "UPDATE STATISTICS dbo.T;\n"
            "MERGE t USING s ON t.id = s.id WHEN MATCHED THEN UPDATE SET x = s.x WHEN NOT MATCHED BY SOURCE THEN DELETE;\n"
            "INSERT INTO t VALUES (1) ON CONFLICT (id) DO UPDATE SET x = 1;"
        )
        self.assertEqual(rule_ids(sql) & {"unbounded-delete", "missing-where-update"}, set())


class DynamicSqlTests(unittest.TestCase):
    def test_concat_then_sp_executesql(self):
        sql = "SET @sql = N'SELECT a FROM ' + @tbl;\nEXEC sp_executesql @sql;"
        self.assertIn(("HIGH", "dynamic-sql-concatenation"), rules(sql))

    def test_concat_then_exec_variable(self):
        sql = "SET @sql = 'DELETE FROM T WHERE Name = ''' + @name + '''';\nEXEC(@sql);"
        self.assertIn(("HIGH", "dynamic-sql-concatenation"), rules(sql))

    def test_quotename_only_is_low(self):
        sql = "SET @sql = N'SELECT a FROM ' + QUOTENAME(@tbl);\nEXEC sp_executesql @sql;"
        self.assertIn(("LOW", "dynamic-sql-concatenation"), rules(sql))

    def test_parameterized_is_clean(self):
        sql = "SET @sql = N'SELECT a FROM t WHERE id = @id';\nEXEC sp_executesql @sql, N'@id int', @id;"
        self.assertNotIn("dynamic-sql-concatenation", rule_ids(sql))

    def test_postgres_execute_concat(self):
        sql = ("CREATE FUNCTION f(n text) RETURNS void AS $$ BEGIN "
               "EXECUTE 'DELETE FROM t WHERE name = ''' || n || ''''; END $$ LANGUAGE plpgsql;")
        self.assertIn(("HIGH", "dynamic-sql-concatenation"), rules(sql))

    def test_postgres_format_percent_s(self):
        sql = ("CREATE FUNCTION f(n text) RETURNS void AS $$ BEGIN "
               "EXECUTE format('SELECT a FROM t WHERE a = %s', n); END $$ LANGUAGE plpgsql;")
        self.assertIn(("MEDIUM", "dynamic-sql-concatenation"), rules(sql))


class SchemaChangeTests(unittest.TestCase):
    def test_not_null_with_precision_type(self):
        self.assertIn(("MEDIUM", "not-null-addition"), rules("ALTER TABLE dbo.T ADD Amount DECIMAL(18,2) NOT NULL;"))

    def test_not_null_in_multi_column_add(self):
        self.assertIn("not-null-addition", rule_ids("ALTER TABLE dbo.T ADD A INT NULL, B DECIMAL(18, 2) NOT NULL DEFAULT 0;"))

    def test_not_null_column_named_like_a_clause(self):
        self.assertIn("not-null-addition", rule_ids("ALTER TABLE t ADD Period CHAR(6) NOT NULL;"))
        self.assertNotIn("not-null-addition", rule_ids("ALTER TABLE t ADD CONSTRAINT c CHECK (x IS NOT NULL);"))

    def test_add_constraint_and_dateadd_not_flagged(self):
        self.assertEqual(rules("ALTER TABLE t ADD CONSTRAINT pk PRIMARY KEY (id);\n"
                               "SELECT DATEADD(day, 1, d) FROM t WHERE x IS NOT NULL;"), [])

    def test_mysql_modify_and_change(self):
        found = rules("ALTER TABLE `t` MODIFY COLUMN c VARCHAR(10);\nALTER TABLE `t` CHANGE old_c new_c INT;")
        self.assertEqual(found.count(("MEDIUM", "type-alteration")), 2)

    def test_tsql_alter_column(self):
        self.assertIn("type-alteration", rule_ids("ALTER TABLE dbo.T ALTER COLUMN Name NVARCHAR(200) NOT NULL;"))

    def test_postgres_type_and_set_not_null(self):
        found = rule_ids("ALTER TABLE t ALTER COLUMN a SET NOT NULL;\nALTER TABLE t ALTER COLUMN b TYPE bigint;", "postgres")
        self.assertTrue({"type-alteration", "not-null-enforcement"} <= found)

    def test_rename(self):
        self.assertIn("rename", rule_ids("EXEC sp_rename 'dbo.T.Old', 'New', 'COLUMN';"))


class QueryTests(unittest.TestCase):
    def test_detects_select_star(self):
        self.assertIn("select-star", rule_ids("SELECT * FROM customers;"))

    def test_qualified_star_with_top(self):
        self.assertIn("select-star", rule_ids("SELECT TOP (10) c.* FROM dbo.C c;"))

    def test_exists_select_star_and_count_star_ignored(self):
        self.assertEqual(rules("IF EXISTS (SELECT * FROM sys.objects WHERE name = 'x') PRINT 1;\n"
                               "SELECT COUNT(*) FROM t;"), [])

    def test_clean_explicit_select(self):
        self.assertEqual(rules("SELECT customer_id, name FROM customers WHERE customer_id = 1;"), [])

    def test_nolock(self):
        self.assertIn("nolock-hint", rule_ids("SELECT a FROM dbo.T WITH (NOLOCK);"))

    def test_line_number(self):
        hit = next(f for f in module.scan_text("-- header\nSELECT * FROM t;", "a.sql") if f["rule"] == "select-star")
        self.assertEqual(hit["line"], 2)


class DialectTests(unittest.TestCase):
    def test_auto_detects_sqlserver(self):
        self.assertEqual(module.scan_text("SELECT a FROM dbo.T WITH (NOLOCK)\nGO")[0]["dialect"], "sqlserver")

    def test_implicit_commit_only_for_mysql_and_once_per_file(self):
        sql = "CREATE TABLE a (id INT);\nCREATE TABLE b (id INT);"
        self.assertEqual(rules(sql, "mysql").count(("LOW", "implicit-commit-ddl")), 1)
        self.assertNotIn("implicit-commit-ddl", rule_ids(sql, "sqlserver"))

    def test_postgres_index_without_concurrently(self):
        self.assertIn("blocking-index-build", rule_ids("CREATE INDEX ix ON t(a);", "postgres"))
        self.assertNotIn("blocking-index-build", rule_ids("CREATE INDEX CONCURRENTLY ix ON t(a);", "postgres"))


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = module.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_fixture_reports_findings(self):
        code, out, _ = self.run_cli(str(ROOT / "tests" / "fixtures" / "sample_migration.sql"))
        self.assertEqual(code, 1)
        self.assertIn("destructive-ddl", out)

    def test_missing_path_exits_2(self):
        code, _, err = self.run_cli("does/not/exist.sql")
        self.assertEqual(code, 2)
        self.assertIn("no such file", err)

    def test_clean_file_exits_0_and_utf16_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            clean = Path(d) / "clean.sql"
            clean.write_text("SELECT id FROM t WHERE id = 1;", encoding="utf-8")
            self.assertEqual(self.run_cli(str(clean))[0], 0)

            ssms = Path(d) / "ssms.sql"
            ssms.write_bytes("DELETE FROM dbo.T;".encode("utf-16"))  # BOM + UTF-16, as SSMS saves "Unicode"
            code, out, _ = self.run_cli(str(ssms))
            self.assertEqual(code, 1)
            self.assertIn("unbounded-delete", out)

    def test_unreadable_file_does_not_discard_other_findings(self):
        with tempfile.TemporaryDirectory() as d:
            good = Path(d) / "good.sql"
            good.write_text("DROP TABLE x;", encoding="utf-8")
            code, out, err = self.run_cli("--format", "json", str(good), str(Path(d) / "missing.sql"))
            self.assertEqual(code, 2)
            self.assertIn('"destructive-ddl"', out)
            self.assertIn('"errors"', out)


if __name__ == "__main__":
    unittest.main()
