# Changelog

## 0.3.0
- **Dependency discovery** (`find_dependencies.py`): callers of tables, views, procedures and columns across C#/VB.NET (ADO.NET, Dapper, EF Core/EF6), Java/Kotlin (JDBC, Spring, JPA, MyBatis), Node.js/TypeScript (mssql, Knex, Sequelize, TypeORM, Prisma), Python (DB-API, pyodbc, SQLAlchemy, Django) and SQL scripts; call-site argument binding (named/positional); dynamic call sites listed as limitations; `--from-sql` to trace everything a migration touches.
- **SQL Server procedure compatibility** (`proc_compat.py`): parameter name/order/type/size/default/OUTPUT/READONLY and result-set column comparison, checked against real call sites; `--git-base REF`; exit code 1 on breaking changes.
- **Migration plans** (`migration_plan.py plan|diff`): per-step risk, release phase and reversibility, pre-deployment checks, draft forward script from schema diffs, and draft rollback in reverse order using `--before` definitions. Detects `ALTER COLUMN` without explicit nullability, indexes blocking column changes, auto-named defaults and procedure contract breaks.
- **Optional SQLGlot and SQLFluff** integration in `sql_guard.py` (`--sqlglot`, `--sqlfluff`, `--require-tools`); repository SQLFluff config respected; nothing installed automatically.
- Scanner: `CONCAT()`-built dynamic SQL with bare variables is HIGH.
- Tests: golden per-dialect fixtures with inline `-- expect:` annotations, a multi-language sample application, procedure and schema fixtures; 103 tests; CI on Python 3.9/3.11/3.13 plus an optional-tools job.
- README rewritten; SKILL.md and references describe when to run each tool.

## 0.2.0
- Fixed packaging: `SKILL.md` now lives in `skills/sql-change-guardian/` beside `references/` and `scripts/`, so installed copies load and its links resolve.
- Scanner masks comments and string contents before matching; preserves line numbers.
- `UPDATE`/`DELETE` scope checks are statement-aware (no false alarm for `WHERE` on the next line; no false pass from a later statement's `WHERE`; handles T-SQL `DELETE t`, temp tables, triggers, FK actions, grants, MERGE/UPSERT).
- `missing-where-update` raised from MEDIUM to HIGH when the UPDATE has no WHERE and no JOIN.
- Dynamic SQL: detects variables built by concatenation and later executed; PostgreSQL `EXECUTE ... ||` and `format('%s')`.
- New rules: `drop-object`, `not-null-enforcement`, `rename`, `blocking-index-build`. `NOT NULL` detection handles `DECIMAL(18,2)` and multi-column `ADD`; MySQL `MODIFY`/`CHANGE` and bare `DROP col`.
- `--dialect` now changes behaviour; `auto` detects dialect per file. `implicit-commit-ddl` is MySQL-only and reported once per file.
- Exit code 2 for missing/unreadable paths without discarding other findings; UTF-16 input supported.
- Regression tests for every case above plus a skill-layout test.

## 0.1.0
- Initial cross-dialect SQL change review skill.
- Added offline heuristic scanner, references, examples, and tests.
