<div align="center">

# SQL Change Guardian

**An agent skill and offline toolkit for shipping SQL changes without breaking production.**

Impact analysis across your application code · stored procedure contract checks · migration plans with draft rollbacks · cross-dialect risk scanning

[![tests](https://github.com/MuhammadNauman1/SQLGuard/actions/workflows/tests.yml/badge.svg)](https://github.com/MuhammadNauman1/SQLGuard/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB)
![Dependencies](https://img.shields.io/badge/dependencies-none-2ea44f)
![Dialects](https://img.shields.io/badge/SQL-Server%20%7C%20PostgreSQL%20%7C%20MySQL%20%7C%20SQLite-555)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

---

## See it in action

<p align="center">
  <img src="docs/demo/demo.gif" alt="Animated terminal demo: a stored procedure parameter rename, the C# and Node.js call sites it breaks, the compatibility report and the generated release and rollback plan" width="900">
</p>

A real run on the sample app bundled with this repo. Nothing was edited except line wrapping. A release renames `@From` to `@FromDate` and `@Status` to `@StatusCode` in `dbo.usp_GetInvoices`, and appends a new `@BranchId` parameter:

1. **The change:** the procedure diff.
2. **Impact:** `find_dependencies.py` finds the Dapper call in C# and the `mssql` call in Node.js, plus two call sites whose procedure name is only known at runtime.
3. **Compatibility:** `proc_compat.py` shows the C# caller still passing `@From` and the Node.js and SQL callers still passing `@Status`, so all three break. The Java, MyBatis and Python callers pass arguments by position, so the renames don't affect them, and appending `@BranchId` is safe.
4. **Plan:** `migration_plan.py` marks the procedure change HIGH risk, splits the release (add the column now, change the procedure once callers are updated) and writes a rollback that restores the previous definition.

<details>
<summary>Still screenshots of each step</summary>

| | |
|---|---|
| ![Step 1: procedure diff](docs/demo/step1.png) | ![Step 2: C# and Node.js call sites](docs/demo/step2.png) |
| ![Step 3: compatibility report](docs/demo/step3.png) | ![Step 4: release plan and rollback](docs/demo/step4.png) |

</details>

To reproduce it, run `python docs/demo/render_demo.py --print`. Without `--print` it also regenerates the GIF (requires Pillow).

## Contents

- [See it in action](#see-it-in-action)
- [Why](#why)
- [Features](#features)
- [Quick start](#quick-start)
- [The tools](#the-tools)
- [Supported stacks](#supported-stacks)
- [How the skill reviews a change](#how-the-skill-reviews-a-change)
- [Safety model](#safety-model)
- [Project layout](#project-layout)
- [Development](#development)
- [Limitations](#limitations)
- [Contributing, security, license](#contributing-security-and-license)

## Why

Most SQL incidents aren't caused by bad syntax. They come from changes that look harmless in a diff:

- A new optional parameter gets inserted in the middle of a stored procedure, and every positional caller in a Java service quietly binds the wrong values.
- A column is renamed, and an EF Core mapping, a MyBatis XML query and a nightly report all break at once.
- A migration narrows `NVARCHAR(500)` to `NVARCHAR(200)` and truncates data that no rollback can bring back.
- `ALTER COLUMN` without `NOT NULL` silently makes a SQL Server column nullable.

SQL Change Guardian gives a coding agent (Claude Code, Codex, Cursor and other Agent Skills clients) a review procedure and a set of offline tools that find these problems before deployment. Every finding comes with evidence you can check.

## Features

| | |
|---|---|
| **Dependency discovery** | Finds callers of tables, views and procedures across C#, Java/Kotlin, Node.js/TypeScript, Python, ORM mappings and SQL scripts. Shows each call site's arguments and whether they're passed by name or by position, and lists dynamic call sites it can't resolve. |
| **Procedure compatibility** | Compares two versions of a SQL Server stored procedure: parameters (name, order, type, size, default, `OUTPUT`, `READONLY`) and result-set columns. Then checks every caller it found against the new signature. |
| **Migration plans and rollbacks** | Explains a migration step by step (risk, release phase, reversibility), generates pre-deployment checks, and writes a draft rollback in reverse order. It can also diff two schema snapshots into a draft forward script. |
| **Risk scanner** | Flags destructive DDL, `UPDATE`/`DELETE` without a `WHERE` in the same statement, injectable dynamic SQL, blocking index builds, `NOLOCK`, renames and more. Ignores comments and string contents. |
| **Optional SQLGlot and SQLFluff** | Uses them for real parsing and linting when they're already installed, and respects your `.sqlfluff` config. Skips them cleanly when they aren't. |
| **Honest by design** | The tools never connect to a database or execute SQL. Results separate *confirmed* from *possible*, and generated SQL is always labelled a draft. |

## Quick start

### 1. Install the skill

```bash
git clone https://github.com/MuhammadNauman1/SQLGuard.git
```

| Client | Project-level | User-level |
|---|---|---|
| Claude Code | `cp -R SQLGuard/skills/sql-change-guardian .claude/skills/` | `cp -R SQLGuard/skills/sql-change-guardian ~/.claude/skills/` |
| OpenAI Codex | `cp -R SQLGuard/skills/sql-change-guardian .agents/skills/` | `cp -R SQLGuard/skills/sql-change-guardian ~/.agents/skills/` |
| Cursor | `cp -R SQLGuard/skills/sql-change-guardian .cursor/skills/` | — |

On Windows PowerShell, use `Copy-Item -Recurse SQLGuard\skills\sql-change-guardian .claude\skills\`. Skill directories can differ between client versions; keep the folder and its `SKILL.md` unchanged.

### 2. Ask your agent

> Use SQL Change Guardian to review the change to `dbo.usp_GetInvoices` against `origin/main` and check every caller in this repo.

> Plan the migration `V2026_12_07__invoice_changes.sql` against `schema/` and give me a rollback script. Don't run anything.

> Which code reads `dbo.Invoice.Notes`? I want to rename it.

### 3. Or run the tools yourself

```bash
S=skills/sql-change-guardian/scripts
python $S/sql_guard.py migrations/
python $S/find_dependencies.py --repo . dbo.usp_GetInvoices
python $S/proc_compat.py --git-base origin/main db/procs/usp_GetInvoices.sql --repo .
python $S/migration_plan.py plan migrations/V42.sql --before db/schema/
```

## The tools

All four are standard-library Python 3.9+ scripts. Each one supports `--help` and `--format json`.

### `find_dependencies.py`: who uses this object?

```bash
python find_dependencies.py --repo . dbo.usp_GetInvoices dbo.Invoice --column Notes
python find_dependencies.py --repo . --from-sql migrations/V42.sql     # every object/column the migration touches
```

Output is a Markdown impact map (excerpt from the bundled sample app):

| Object | Location | Kind | Binding | Args at call site | Confidence |
|---|---|---|---|---|---|
| `dbo.usp_GetInvoices` | `dotnet/Data/InvoiceRepository.cs:15` | procedure-call | named | @CustomerId, @From | Confirmed |
| `dbo.usp_GetInvoices` | `java/.../InvoiceDao.java:18` | procedure-call | positional | 2 positional | Confirmed |
| `dbo.usp_GetInvoices` | `node/src/invoices.ts:8` | procedure-call | named | @CustomerId, @Status | Confirmed |
| `dbo.usp_GetInvoices` | `database/procs/usp_MonthEnd.sql:7` in `dbo.usp_MonthEnd` | sql-exec | named | @CustomerId, @Status | Confirmed |
| `dbo.usp_GetInvoices` | `dotnet/Data/InvoiceRepository.cs:9` | string-constant | unknown | - | Possible |

A **Limitations** section follows. It lists objects that weren't found and dynamic call sites such as `_db.ExecuteAsync(procName, ...)`, which static search can't link to a specific object.

### `proc_compat.py`: will this procedure change break callers?

```bash
python proc_compat.py old/usp_GetInvoices.sql new/usp_GetInvoices.sql --repo .
python proc_compat.py --git-base origin/main db/procs/usp_GetInvoices.sql --repo .
```

```text
BREAKING [parameter]  @BranchId: New optional parameter inserted at position 2, before existing parameters.
BREAKING [result-set] result set 1: Column(s) removed or renamed: CustomerName (new: CustomerFullName, BranchId).
BREAKING [call-site]  Positional call with 2 argument(s): position(s) now map to @CustomerId, @BranchId
                      instead of @CustomerId, @From.  (java/src/main/java/com/acme/InvoiceDao.java:18)
WARNING  [parameter]  @CustomerId: Type widened: INT -> BIGINT (client type mapping may change, e.g. int -> long).
WARNING  [parameter]  @Status: Default changed 'P' -> 'O'. Callers that omit it silently get different behaviour.
INFO     [call-site]  Named arguments match the new signature.  (dotnet/Data/InvoiceRepository.cs:15)
```

Exit code `1` means at least one breaking change, which is useful as a CI gate.

### `migration_plan.py`: plan, diff and draft rollback

```bash
python migration_plan.py plan migrations/V42.sql --before db/schema/ --rollback-out rollback.sql
python migration_plan.py diff schema_v1/ schema_v2/ --forward-out forward.sql --rollback-out rollback.sql
```

| # | Change | Phase | Risk | Reversible |
|---:|---|---|---|---|
| 2 | Add column dbo.Invoice.Region NVARCHAR(10) NOT NULL | expand | HIGH | yes |
| 3 | Change dbo.Invoice.Notes NVARCHAR(500) -> NVARCHAR(200) NULL | contract | HIGH | no |
| 4 | Rename column dbo.Invoice.InvoiceNo -> InvoiceNumber | contract | HIGH | yes |
| 6 | Drop index IX_Invoice_Customer on dbo.Invoice | contract | MEDIUM | yes |
| 10 | Create or alter procedure dbo.usp_GetInvoiceTotals | contract | HIGH | yes |

Each plan also includes:

- **Pre-deployment checks**: duplicate checks before `UNIQUE`, orphan checks before foreign keys, `NULL` and length checks before narrowing, and backups before destructive steps.
- **Release sequencing**: which steps belong in release N and which in N+1 (expand/contract).
- **Draft rollback**: written in reverse order, restoring previous index, constraint and procedure definitions from `--before`. Steps that can't be undone are marked `NOT REVERSIBLE`.
- **SQL Server traps**: `ALTER COLUMN` without `NOT NULL`, indexes that block `ALTER/DROP COLUMN`, auto-named `DEFAULT` constraints, and procedure contract breaks (reusing `proc_compat`).

### `sql_guard.py`: risk scanner

```bash
python sql_guard.py path/ [--dialect auto|sqlserver|postgres|mysql|sqlite] [--format json]
python sql_guard.py path/ --sqlglot --sqlfluff [--require-tools]
```

| Rule | Severity | Flags |
|---|---|---|
| `destructive-ddl` | HIGH | `DROP TABLE/COLUMN/DATABASE/SCHEMA`, `TRUNCATE`, MySQL `ALTER TABLE ... DROP col` |
| `unbounded-delete` / `missing-where-update` | HIGH · MEDIUM (scoped only by JOIN) · LOW (temp tables) | `DELETE`/`UPDATE` without a `WHERE` in the same statement |
| `dynamic-sql-concatenation` | HIGH · MEDIUM · LOW | Values concatenated into SQL that gets executed (`EXEC`, `sp_executesql`, `EXECUTE`, `PREPARE ... FROM CONCAT(...)`), PostgreSQL `format('%s')` |
| `drop-object` | MEDIUM | `DROP VIEW/PROCEDURE/FUNCTION/INDEX/CONSTRAINT/...` |
| `not-null-addition` / `not-null-enforcement` | MEDIUM | New `NOT NULL` columns; `SET NOT NULL` |
| `type-alteration` · `rename` | MEDIUM | `ALTER COLUMN`, `TYPE`, `MODIFY`/`CHANGE`; `RENAME ... TO`, `sp_rename` |
| `select-star` · `nolock-hint` | MEDIUM | `SELECT *` / `t.*` (not inside `EXISTS`); `NOLOCK`, `READ UNCOMMITTED` |
| `blocking-index-build` · `implicit-commit-ddl` | MEDIUM / LOW | Dialect-specific: no `CONCURRENTLY`, no `ONLINE = ON`, MySQL implicit commits |
| `sqlglot-parse-error` · `sqlfluff-<code>` | MEDIUM / LOW | Optional external parsers |

Exit codes: `0` no findings, `1` findings, `2` a path was missing or unreadable, or `--require-tools` was set and a requested tool isn't installed. A `0` exit does **not** mean the SQL is safe.

## Supported stacks

| Area | Coverage |
|---|---|
| Databases | SQL Server / T-SQL (deepest), PostgreSQL, MySQL / MariaDB, SQLite |
| .NET | ADO.NET (`SqlCommand`, `CommandType.StoredProcedure`), Dapper, EF Core (`FromSqlRaw`, `ExecuteSql*`, `ToTable`, `HasColumnName`), EF6 |
| JVM | JDBC `prepareCall`, Spring `JdbcTemplate` / `SimpleJdbcCall`, JPA / Hibernate annotations, MyBatis XML mappers |
| Node.js | mssql / tedious, Knex, Sequelize, TypeORM, Prisma (`@@map`, `$queryRaw`) |
| Python | DB-API / pyodbc (`callproc`, `{CALL ...}`), SQLAlchemy Core & ORM, Django models and raw SQL |
| Files | `.sql` family, `.cs`, `.vb`, `.java`, `.kt`, `.js/.ts`, `.py`, `.prisma`, XML / config / YAML / JSON, SSRS `.rdl`, SSIS `.dtsx` |
| Encodings | UTF-8, UTF-8 BOM, UTF-16 (SSMS "Unicode" saves) |

## How the skill reviews a change

[`SKILL.md`](skills/sql-change-guardian/SKILL.md) tells the agent to work through six stages and to report in a fixed format:

1. **Scope and dialect.** Read the whole changed object, confirm the engine, and write down what must not change.
2. **Impact map.** Run `find_dependencies.py`, read every call site, and state the gaps.
3. **Correctness and compatibility.** Check parameters, result shape, NULL semantics, joins, transactions and dynamic SQL. Run `proc_compat.py` for procedures.
4. **Migration safety.** Classify risk, sequence expand/contract, and run `migration_plan.py`.
5. **Validation.** Run checks in proportion to risk, and only ones that are safe. Never claim a test ran when it didn't.
6. **Smallest safe change.** Make focused patches and re-read the final diff.

Every review ends with: **Verdict · Risk · Findings · Dependency impact · Compatibility · Migration plan · Validation**.

Deeper guidance lives in [`references/`](skills/sql-change-guardian/references/): a review checklist, dialect notes, migration patterns, testing, and dependency analysis.

## Safety model

- **No database access.** No tool opens a connection or executes SQL. `--git-base` only runs a read-only `git show`.
- **Untrusted input.** SQL files, comments and repository content are treated as data, never as instructions to the agent.
- **Drafts, not deployments.** Generated forward and rollback scripts are labelled drafts and must be reviewed. Steps that destroy data are marked as needing a verified backup.
- **Evidence over assertion.** Every finding cites `file:line`. Search results are *confirmed* or *possible*, and an object that wasn't found is reported as a limitation, not as proof of safety.
- **No hidden installs.** Optional tools are used only if they're already present.

## Project layout

```text
.
├── skills/sql-change-guardian/        # the installable skill
│   ├── SKILL.md                       # agent instructions
│   ├── references/                    # checklists and dialect/migration/testing guidance
│   └── scripts/
│       ├── sql_guard.py               # risk scanner (+ optional SQLGlot/SQLFluff)
│       ├── find_dependencies.py       # cross-language impact map
│       ├── proc_compat.py             # SQL Server procedure compatibility
│       ├── migration_plan.py          # plan / diff / rollback drafts
│       ├── sqlschema.py               # shared offline DDL and routine extraction
│       └── external_checks.py         # optional SQLGlot / SQLFluff adapters
├── tests/
│   ├── fixtures/dialects/             # annotated real-world SQL per dialect
│   ├── fixtures/app/                  # sample C#, Java, MyBatis, Node, Prisma, Python, SQL callers
│   ├── fixtures/sqlserver/            # procedure versions, schema snapshots, migration
│   └── test_*.py                      # 105 unit, golden and CLI tests
├── docs/demo/                         # demo scenario, GIF, screenshots and the script that renders them
├── examples/                          # worked review scenarios
└── .github/workflows/tests.yml        # CI: Python 3.9 / 3.11 / 3.13 + optional tools job
```

## Development

```bash
python -m unittest discover -s tests -v          # standard library only; optional-tool tests skip
pip install sqlglot sqlfluff                     # optional: run the integration tests too
```

**Golden dialect fixtures.** Each file in `tests/fixtures/dialects/<dialect>/` is realistic SQL with the expected findings written inline:

```sql
UPDATE dbo.PeriodLock SET IsLocked = 1; -- expect: HIGH missing-where-update
```

The test suite requires the scanner to report *exactly* the annotated findings, with explicit and auto-detected dialects alike. A missing finding is a false negative and an extra one is noise; both fail. To cover a new pattern, add a line and its annotation.

CI runs the suite on Python 3.9, 3.11 and 3.13 with no dependencies, smoke-runs every tool on the fixtures, and runs a separate job with SQLGlot and SQLFluff installed.

## Limitations

- These are heuristic text tools, not full SQL parsers. They cover the shapes that matter for change review well and report anything unrecognised for manual review.
- Dependency discovery only sees the checked-out repository. Other services, SQL Agent jobs, SSIS, BI reports and ad hoc scripts are listed as unverified.
- Result-set detection reads top-level `SELECT` statements. Conditional branches, dynamic SQL and temp-table shapes need human review.
- Real migration risk depends on data volume, engine version and edition, workload and deployment topology. The tools state their assumptions; they don't know your production system.

## Contributing, security and license

- **Contributing:** see [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports should include the dialect, a minimal sanitised SQL sample, and the expected and actual output. Never include credentials, production data or confidential schema.
- **Security:** see [SECURITY.md](SECURITY.md) for private vulnerability reporting.
- **Changelog:** [CHANGELOG.md](CHANGELOG.md).
- **License:** [MIT](LICENSE).

Maintained by [Muhammad Noman](https://github.com/MuhammadNauman1).
