# Dependency and impact analysis

## Search strategy

Search case-insensitively for:
- Object names with and without schema/database qualification.
- Procedure/function names in `EXEC`, `CALL`, dynamic SQL, ORM mappings, and configuration.
- Parameter names and positional call patterns.
- Referenced tables/views in application SQL, reports, jobs, ETL, and deployment scripts.
- DTO/property names and result aliases consumed by readers or serializers.

Use repository tools such as `rg`, `grep`, IDE references, language server references, and migration history when available. Search generated code and configuration only when present and relevant.

## Automated first pass

`scripts/find_dependencies.py` performs this search and classifies each hit. Read the hits it reports; do not treat its output as complete.

| Stack | Recognised as a confirmed reference |
|---|---|
| C# / VB.NET | `CommandType.StoredProcedure`, `new SqlCommand(...)`, `CommandText =`, Dapper `Query*/Execute*`, EF Core `FromSqlRaw/ExecuteSql*/SqlQuery`, `ToTable/ToView/HasColumnName`, `[Table]/[Column]`, EF6 `MapToStoredProcedures` |
| Java / Kotlin | `prepareCall("{call ...}")`, `SimpleJdbcCall.withProcedureName`, `@Procedure`, `@NamedStoredProcedureQuery`, `JdbcTemplate`, `createNativeQuery`, `@Query(nativeQuery = true)`, `@Table/@Column`, MyBatis XML (`statementType="CALLABLE"`, `<select>` SQL) |
| Node.js / TypeScript | mssql/tedious `request().input(...).execute("proc")`, `.query`/`.raw`, Knex/Objection builders, Sequelize `define`/`tableName`, TypeORM `@Entity`, Prisma `@@map`/`@map`, `$queryRaw` |
| Python | `cursor.callproc`, ODBC `{CALL ...}`, `execute`/`text()`/`read_sql`, SQLAlchemy `__tablename__`/`Table(...)`/`Column("name")`, Django `db_table`/`db_column`, `.raw()` |
| SQL | `EXEC`/`CALL`, `FROM/JOIN/INTO/UPDATE/MERGE`, `REFERENCES`, definitions; comments ignored; enclosing procedure reported |

Call-site binding matters for procedure changes: **named** callers survive reordering but break on renames; **positional** callers (`{call p(?,?)}`, `callproc(name, [a, b])`, `EXEC p 1, 2`) break when parameters are inserted or reordered. String constants holding an object name are reported as *possible* (indirect use). Runtime-built names are listed as **dynamic call sites**.

To show the result visually, `scripts/dependency_graph.py` renders the same references plus SQL-to-SQL edges (reads, writes, calls, foreign keys), grouped by service. Use `--base REF` or `--changed-sql FILE` to highlight changed objects and everything that depends on them, and `--format mermaid` for a pull request comment.

## Evidence quality

Classify dependency coverage:
- **Confirmed:** explicit reference found in repository source or migration.
- **Possible:** dynamic SQL, reflection, external job, report, or runtime composition may reference the object.
- **Not found:** no reference found in searched files; this is not proof no external caller exists.
- **Unknown:** repository scope, generated artifacts, or access was incomplete.

## Dynamic SQL and external consumers

Static search may miss:
- SQL assembled from string fragments.
- Calls constructed by reflection or dependency injection.
- Scheduled jobs configured outside the repository.
- BI reports, ETL, vendor integrations, other services, and ad hoc scripts.
- Consumers in separately deployed repositories.

Report these as explicit limitations. Do not claim a complete dependency graph from text search alone.

## Impact map template

| Object / caller | Evidence | Change impact | Confidence |
|---|---|---|---|
| `schema.object` | `path/file.ext:line` | Parameter/result/schema dependency | Confirmed |
| External report | Not in repository | May consume result contract | Unknown |
