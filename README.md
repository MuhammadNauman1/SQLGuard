# SQL Change Guardian

**A cautious, cross-dialect Agent Skill for safer SQL changes.** It helps coding agents inspect dependencies, protect existing behavior, review migrations, and report validation honestly across SQL Server, PostgreSQL, MySQL/MariaDB, SQLite, and SQL embedded in application code.

The goal is not to generate more SQL. It is to reduce avoidable regressions when changing SQL in real repositories.

## Why this skill is different

Existing SQL skills commonly focus on query performance, schema quality, or a single database dialect. SQL Change Guardian combines:

- **Change-impact analysis:** trace database objects into application call sites, ORM mappings, jobs, reports, and integrations.
- **Compatibility-first review:** explicitly check procedure parameters, positional callers, result-set contracts, aliases, DTOs, and transaction behavior.
- **Deployment-aware migration review:** staged expand/contract plans, data backfills, lock/blocking concerns, rollback limitations, and mixed-version deployments.
- **Cross-dialect guidance:** SQL Server/T-SQL, PostgreSQL, MySQL/MariaDB, and SQLite.
- **Honest validation:** distinguish static heuristics from parser/linter/test evidence; never claim a test ran when it did not.
- **Optional offline scanner:** Python standard-library script that emits review prompts in text or JSON without connecting to a database.

This is a review and change-planning skill, not a database client, migration runner, SQL formatter, or substitute for a DBA.

## Installation

### Claude Code — project-level

Copy the `sql-change-guardian/` directory into your repository:

```bash
mkdir -p .claude/skills
cp -R skills/sql-change-guardian .claude/skills/
```

Or install it for your user:

```bash
mkdir -p ~/.claude/skills
cp -R skills/sql-change-guardian ~/.claude/skills/
```

Then invoke `/sql-change-guardian` or ask Claude Code to use SQL Change Guardian for a database change.

### OpenAI Codex

Copy the skill folder to `.agents/skills/` in the project, or `~/.agents/skills/` for user-wide use:

```bash
mkdir -p .agents/skills
cp -R skills/sql-change-guardian .agents/skills/
```

### Cursor

For Cursor versions supporting Agent Skills, place the folder in `.cursor/skills/`:

```bash
mkdir -p .cursor/skills
cp -R skills/sql-change-guardian .cursor/skills/
```

Agent Skills support and discovery paths can vary by client version. If your client documents a different skills directory, use that directory and retain the skill folder and `SKILL.md` unchanged.

### Portable layout

The canonical skill lives at the repository root in `skills/sql-change-guardian/`. Copy that directory into the supported skills location of each agent. The root copy is used for development, testing, and distribution.

## Usage examples

- "Use SQL Change Guardian to review this stored procedure change. Preserve all existing parameters and result columns."
- "Check whether this migration is safe for a large production table. Do not execute it."
- "Trace callers of `dbo.usp_RecalculateInvoice` and identify compatibility risks."
- "Review this EF Core migration and its generated SQL for SQL Server and PostgreSQL compatibility."
- "Assess whether this index change can be deployed while the old application version is still running."

## Optional scanner

Requires Python 3.9+; standard library only. It performs heuristic text checks and does not parse or execute SQL.

```bash
python skills/sql-change-guardian/scripts/sql_guard.py path/to/file.sql
python skills/sql-change-guardian/scripts/sql_guard.py --format json path/to/migrations/
python skills/sql-change-guardian/scripts/sql_guard.py --dialect postgres path/to/change.sql
```

Comments and string-literal contents are masked before rules run, so commented-out code is ignored. Files are read as UTF-8 or UTF-16 (SSMS "Unicode" saves).

`--dialect` (default `auto`, which guesses per file from syntax) turns on dialect-specific rules: MySQL implicit-commit DDL, PostgreSQL `CREATE INDEX` without `CONCURRENTLY`, SQL Server index builds without `ONLINE = ON`.

| Rule | Severity | Flags |
|---|---|---|
| `destructive-ddl` | HIGH | `DROP TABLE/COLUMN/DATABASE/SCHEMA`, `TRUNCATE`, MySQL `ALTER TABLE ... DROP col` |
| `unbounded-delete` / `missing-where-update` | HIGH (MEDIUM if scoped only by JOIN, LOW for temp tables) | `DELETE`/`UPDATE` with no `WHERE` in the same statement |
| `dynamic-sql-concatenation` | HIGH / MEDIUM / LOW | Values concatenated into SQL that is executed (`EXEC`, `sp_executesql`, `EXECUTE`, `PREPARE`), PostgreSQL `format('%s')` |
| `drop-object` | MEDIUM | `DROP VIEW/PROCEDURE/FUNCTION/INDEX/CONSTRAINT/...` |
| `not-null-addition` / `not-null-enforcement` | MEDIUM | New `NOT NULL` columns; `SET NOT NULL` |
| `type-alteration` | MEDIUM | `ALTER COLUMN`, `TYPE`, MySQL `MODIFY`/`CHANGE` |
| `rename` | MEDIUM | `RENAME ... TO`, `sp_rename` |
| `select-star` | MEDIUM | `SELECT *` / `SELECT t.*` (not inside `EXISTS`) |
| `nolock-hint` | MEDIUM | `NOLOCK`, `READUNCOMMITTED`, `READ UNCOMMITTED` isolation |
| `blocking-index-build` / `implicit-commit-ddl` | MEDIUM / LOW | Dialect-specific, see above |

Exit codes: `0` no heuristic findings; `1` findings emitted; `2` a path was missing or unreadable (other files are still scanned and reported). A zero exit code does **not** mean the SQL is safe or valid.

## Development and tests

```bash
python -m unittest discover -s tests -v
python skills/sql-change-guardian/scripts/sql_guard.py tests/fixtures/sample_migration.sql
```

No database connection, external package, telemetry, or network access is used by the scanner or tests.

## Repository structure

```text
.
├── skills/sql-change-guardian/
│   ├── SKILL.md
│   ├── references/
│   └── scripts/
├── examples/
├── tests/
│   └── fixtures/
├── .github/workflows/tests.yml
├── CONTRIBUTING.md
├── SECURITY.md
└── LICENSE
```

## Limitations

- Static heuristics can produce false positives and miss dialect-specific syntax or semantic problems.
- Dependency discovery is limited to the files and generated code available in the checked-out repository.
- Safe migration risk depends on actual schema, data volume, workload, database version, deployment topology, and operational practices.
- The skill does not execute SQL or connect to databases.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Bug reports should include the database dialect, a minimal sanitized SQL example, expected behavior, and actual behavior. Never include credentials, production data, or confidential schema details.

## License

MIT. See [LICENSE](LICENSE).
