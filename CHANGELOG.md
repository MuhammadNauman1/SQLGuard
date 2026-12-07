# Changelog

## 0.5.1
- README: the seven-step Contoso Retail run is now the headline demo: an animated GIF of real output, a step-by-step table and full-size screenshots (no collapsed sections); the dependency-graph section uses the enterprise graph; contract history explains how snapshots, release-to-release diffs and commit pinpointing work, with a screenshot.
- README: new "Architecture and tools" section with a diagram and a table covering all seven tools (including `dependency_graph.py`, `ci_gate.py` and `contract_history.py`) and the shared modules; the Features table has a proper header row.
- `examples/enterprise-demo/render_gif.py` records the demo GIF and `step1-7.png` from a fresh run.
- Migration plan: an `UPDATE`/`DELETE` with no `WHERE` clause gets an explicit note on its step.

## 0.5.0
- **End-to-end enterprise demo** (`examples/enterprise-demo/`): Contoso Retail with 3 schemas, 13 stored procedures, 2 views, a C# API (EF Core + Dapper + ADO.NET), Node.js storefront, Java fulfillment service and Python billing worker; a rebuilt git history (v1.0-v2.2, six authors, merged feature branch, three historical breaking changes); a pull request with intentional breaking changes, a waiver and a backfill bug; `run_demo.py` produces all seven step reports in `output/`.
- Dependency graph: impact of column-level changes only follows code that uses the changed columns; change scripts (`scan_paths`) are not drawn as callers; wider nodes.
- Contract history: "last compatible" release for every breaking change; the unreleased head is labelled with its branch name.
- CI gate: `scan_paths` scans migration folders that are not part of the contract.
- Migration plan: several files per plan (migration + changed procedures), each step shows `file:line`.
- Fixed: Maven services named after the parent POM; prose and URL strings (`"/api/orders"`) reported as possible references; Dapper parameters built before the call (`DynamicParameters`) not recognised.
- 158 tests.

## 0.4.0
- **Visual dependency graph** (`dependency_graph.py`): services -> application files -> procedures/views/functions -> tables with reads/writes/calls/fk edges; self-contained interactive HTML (search, click-to-trace, evidence tooltips, light/dark), Mermaid, Graphviz DOT and JSON; `--base`/`--changed-sql` highlight breaking or risky changes and everything that depends on them; services from project files or `sqlguard.json`.
- **Breaking-change CI gate** (`ci_gate.py`, `action.yml`): contract diff against the merge base plus caller checks; fails only on configured, confirmed violations; per-rule and per-level actions; waivers require a reason and expiry; Markdown job summary and inline GitHub annotations; reusable composite GitHub Action and example workflow/config.
- **SQL contract history** (`contract_history.py`): contracts rebuilt at every tag or commit and diffed; each breaking change pinpointed to its exact commit, author and date, tracing through merge commits; per-object timeline; `--export` writes a contract lock file.
- Shared contract model and rule catalogue (`contracts.py`); `proc_compat.py` issues now carry stable rule IDs (text output shows them).
- Fixed: columns named `Period`, `Key`, `Index`, `Check` or `Unique` were mistaken for table clauses and dropped from parsed tables (and missed by the NOT NULL scanner rule).
- Fixed: hyphenated words (`invoice-sync`) and project manifests (`package.json`, `pom.xml`, ...) and `sqlguard.json` are no longer reported as references.
- Sample app now has service project files and its database definitions; multi-author git history fixture with a merged feature branch; 148 tests.

## 0.3.1
- README demo: animated GIF and step screenshots of a real run (parameter rename -> C#/Node.js call sites -> compatibility report -> release plan and rollback), reproducible with `docs/demo/render_demo.py`.
- `proc_compat.py`: a renamed parameter is reported once (no longer also as an inserted parameter); positional callers are correctly treated as unaffected by renames; call-site messages keep the parameter's original casing and name the new parameter.
- `migration_plan.py --format text`: compact terminal view of steps, contract breaks, release sequencing and rollback location.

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
