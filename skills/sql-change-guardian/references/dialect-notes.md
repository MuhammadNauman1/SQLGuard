# Dialect-specific review notes

Always confirm engine and version. Similar SQL syntax does not imply identical behavior.

## SQL Server / T-SQL
- Check `GO` batch boundaries; `GO` is a client batch separator, not a T-SQL statement.
- Stored procedure callers may bind parameters by name or position. Search both.
- Review `SET NOCOUNT`, `XACT_ABORT`, `TRY/CATCH`, transaction ownership, `THROW`, and return/output parameters.
- Consider schema binding, ownership chaining, execution context, permissions, and cross-database references.
- Assess lock duration and online/resumable index operation availability for the target edition/version.
- Review implicit conversions, parameter sniffing, plan cache effects, tempdb use, and isolation level.
- `ALTER TABLE ... WITH CHECK` and constraint trust/validation behavior matter; verify existing data first.
- Avoid assuming DDL is transactionally equivalent to other engines.

## PostgreSQL
- Review transaction semantics and operations that cannot run inside a transaction block (for example, some concurrent index operations).
- Consider lock levels for `ALTER TABLE`, table rewrites, and `CREATE INDEX CONCURRENTLY`.
- Check `search_path`, schema qualification, `SECURITY DEFINER`, function volatility, and `SET` configuration.
- Review sequence ownership/defaults, identity behavior, enum changes, generated columns, and extension dependencies.
- Consider `json` vs `jsonb`, partial indexes, expression indexes, and operator classes where relevant.
- Check whether constraint validation can be staged using `NOT VALID` then `VALIDATE CONSTRAINT`.

## MySQL / MariaDB
- Confirm product and version: online DDL, instant DDL, algorithm and lock support differ.
- Check storage engine (usually InnoDB), implicit commits, metadata locks, and replication impact.
- Review SQL mode, collation/charset, zero dates, timezone behavior, and case sensitivity.
- Check transaction boundaries and DDL behavior; do not assume DDL rollback.
- Consider generated columns, functional indexes, prefix indexes, and foreign-key requirements.
- Validate algorithm/lock clauses against the exact server version and table definition.

## SQLite
- Review foreign-key enforcement configuration; declarations alone do not guarantee enforcement in every connection.
- Many schema changes require table rebuild patterns; inspect data-copy and constraint-preservation steps.
- Consider single-writer behavior, WAL mode, busy timeout, and transaction duration.
- Check type affinity and dynamic typing assumptions.
- Verify application SQLite library version, not only the CLI version.

## Cross-dialect and ORM SQL
- Check parameter placeholder syntax and binding behavior.
- Avoid relying on implicit casts, identifier quoting, collation, NULL ordering, or date arithmetic being portable.
- Inspect generated SQL from the actual ORM/provider version.
- Confirm migrations are provider-specific where needed; a shared migration may not be semantically portable.
- Compare generated SQL and migration history; do not edit applied migrations without an explicit migration strategy.
