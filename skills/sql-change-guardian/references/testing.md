# SQL validation and testing

## Validation layers

1. **Repository checks:** inspect diffs, search references, compare migration history, validate naming and generated artifacts.
2. **Static analysis:** use configured SQLFluff, SQLGlot, dialect parser, IDE inspections, or provider tooling. Confirm dialect and configuration.
3. **Migration checks:** inspect generated SQL and migration ordering; verify applied migrations are immutable unless a deliberate repair strategy is approved.
4. **Unit tests:** test functions/procedures with representative data, NULLs, boundary values, duplicates, and error cases.
5. **Integration tests:** use disposable databases matching the production engine/version and relevant extensions/settings.
6. **Performance tests:** use representative data distributions and workload; capture actual execution plans and timings.

## Safety
- Never point tests at production by default.
- Verify connection strings and database identity before any permitted test execution.
- Do not run destructive migrations against shared environments.
- Use transactions/rollback only where the engine and operation guarantee the intended behavior.
- Scrub production-like data and credentials.
- Do not claim a parser, test, migration, or query plan was run unless tool output confirms it.

## Useful tools (optional)
- SQLFluff: dialect-aware linting and formatting.
- SQLGlot: SQL parsing/transpilation for supported dialects; not a complete substitute for the target engine.
- tSQLt: SQL Server database unit testing.
- pgTAP: PostgreSQL database testing.
- Flyway / Liquibase / EF Core migrations: migration history and generated SQL.
- Native engine tooling: `sqlcmd`, `psql`, `mysql`, SQLite CLI.

Inspect repository conventions and installed versions before selecting commands. Do not install tools without user approval.
