# Contoso Retail (sample)

A small but realistic retail platform used to demonstrate SQL Change Guardian end to end.

| Part | Path | Talks to the database with |
|---|---|---|
| SQL Server database: `sales`, `inventory`, `billing` | `database/` | 8 tables, 13 stored procedures, 2 views |
| Orders API (C# / .NET 8) | `src/Contoso.Orders.Api/` | EF Core (mappings, raw SQL, view) and Dapper (stored procedures), ADO.NET |
| Storefront (Node.js / TypeScript) | `services/storefront/` | `mssql` stored procedure calls and queries |
| Fulfillment service (Java / Spring Boot) | `services/fulfillment/` | JDBC `CallableStatement`, `SimpleJdbcCall`, `JdbcTemplate`, JPA |
| Billing worker (Python) | `workers/billing-worker/` | pyodbc (`EXEC`, `{CALL}`, `callproc`), SQLAlchemy |

`sqlguard.json` configures the contract gate. See `../README.md` for the demonstration.
