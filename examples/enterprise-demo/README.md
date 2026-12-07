# End-to-end demo: Contoso Retail

A realistic multi-service retail platform, its real git history, and a pull request that would have broken production. Every report linked below was produced by running SQL Change Guardian on it. Nothing was edited by hand.

```bash
python examples/enterprise-demo/run_demo.py            # rebuilds the repository and regenerates output/
python examples/enterprise-demo/run_demo.py --keep /tmp/contoso   # ...and keeps the git repository to explore
python examples/enterprise-demo/render_gif.py           # re-records output/demo.gif and output/step1-7.png (needs Pillow)
```

Needs git and Python 3.9+. Playwright is optional and only used for the graph screenshot.

## The sample project

[`contoso-retail/`](contoso-retail/) is the state of `main` at release **v2.2**.

| Part | Path | How it talks to the database |
|---|---|---|
| **SQL Server database**: 3 schemas `sales`, `inventory`, `billing` | [`database/`](contoso-retail/database/) | 8 tables, **13 stored procedures**, 2 views |
| **Orders API**: C# / .NET 8 | [`src/Contoso.Orders.Api/`](contoso-retail/src/Contoso.Orders.Api/) | **EF Core** (table, view and column mappings, `FromSqlInterpolated`), **Dapper** (`QueryMultipleAsync`, `DynamicParameters`), ADO.NET `SqlCommand` |
| **Storefront**: Node.js / TypeScript | [`services/storefront/`](contoso-retail/services/storefront/) | `mssql` `request().input(...).execute(...)`, queries on a view |
| **Fulfillment service**: Java / Spring Boot | [`services/fulfillment/`](contoso-retail/services/fulfillment/) | JDBC `CallableStatement` (positional), `SimpleJdbcCall`, `JdbcTemplate`, JPA `@Entity` |
| **Billing worker**: Python | [`workers/billing-worker/`](contoso-retail/workers/billing-worker/) | pyodbc `EXEC` (named), `{CALL ...}` and `callproc` (positional), SQLAlchemy model and `text()` queries |

**Release history** ([`history.py`](history.py)). The repository is rebuilt with real commits, authors, dates and tags:

| Release | Who | What | Contract |
|---|---|---|---|
| v1.0 | Omar | initial platform | |
| v1.1 | Priya, Lee | stock adjustments, invoice export view | safe |
| v2.0 | Omar, Sam | sales channel (`@Channel` inserted before an `OUTPUT` parameter), payment references | **breaking** |
| v2.1 | Priya (feature branch), merged by Omar; Lee | `@DaysOverdue` renamed to `@MinDaysOverdue`; tax added to the export view | **breaking** |
| v2.2 | Sam | `inventory.StockItems.Sku` narrowed from `VARCHAR(40)` to `VARCHAR(20)` | **breaking** |

**The pull request** ([`proposed-change/`](proposed-change/)). On `feature/order-api-v3`, Sara changes 8 files:

| Change | Intended | What it really does |
|---|---|---|
| `sales.usp_GetOrderSummary`: `@CustomerId INT` → `@CustomerKey UNIQUEIDENTIFIER` | customer keys | breaks the C# and Node.js callers |
| `inventory.usp_ReserveStock`: new `@WarehouseId` at position 2 | multi-warehouse | breaks the Java and Python **positional** callers |
| `sales.Orders.LegacyRef` dropped | cleanup | still read by EF Core and the Python worker |
| `billing.usp_CreateInvoice`: `@Notes` `NVARCHAR(500)` → `(200)` | match API validation | breaking, but **waived** in [`sqlguard.json`](contoso-retail/sqlguard.json) with a reason and an expiry date |
| `UPDATE sales.Orders SET Channel = 'web'` in the migration | backfill | no `WHERE`: overwrites every order |
| optional `@IncludeCancelled` appended; view column appended; nullable column added | features | safe |

## The seven steps

### 1. A developer changes a stored procedure → [`01-change.md`](output/01-change.md)

```diff
 CREATE OR ALTER PROCEDURE sales.usp_GetOrderSummary
-    @OrderId    INT,
-    @CustomerId INT
+    @OrderId     INT,
+    @CustomerKey UNIQUEIDENTIFIER
```

### 2. SQL Change Guardian finds every caller → [`02-callers.md`](output/02-callers.md)

It finds the callers in C# (Dapper, EF Core), Node.js (`mssql`), Java (JDBC `{call ...(?, ?, ?, ?)}`) and Python (pyodbc, SQLAlchemy), and for each one it records **how the arguments are bound**. For example, `OrderRepository.cs:23` passes `@CustomerId, @OrderId` by name, while `StockReservationDao.java:24` and `invoicing.py:16` pass 4 positional arguments.

### 3. The graph shows the blast radius → [`03-dependency-graph.md`](output/03-dependency-graph.md) · [interactive HTML](output/03-dependency-graph.html)

![Dependency graph of Contoso Retail with the changed procedures and table in red and the 12 impacted files and services highlighted](output/03-dependency-graph.png)

**4 changed objects** (red) and **12 impacted** files and services (dashed orange) across all four services. Impact from a column change is column-aware: procedures that read `sales.Orders` without using `LegacyRef` are not flagged.

### 4. Compatibility analysis explains each break → [`04-compatibility.md`](output/04-compatibility.md)

| Procedure | Finding |
|---|---|
| `sales.usp_GetOrderSummary` | `@CustomerId` removed and `@CustomerKey` required → `OrderRepository.cs:23` and `orders.ts:8` fail |
| `inventory.usp_ReserveStock` | `@WarehouseId` inserted at position 2 → `StockReservationDao.java:24` and `invoicing.py:16` bind values to the wrong parameters |
| `billing.usp_CreateInvoice` | `@Notes` narrowed to 200 characters |
| `sales.usp_GetCustomerOrders` | `@IncludeCancelled` appended: compatible with all callers |

### 5. The CI gate blocks the pull request → [`05-ci-gate.md`](output/05-ci-gate.md)

```text
ERROR  call-site-positional-shift   inventory.usp_ReserveStock ... [services/fulfillment/.../StockReservationDao.java:24]
ERROR  call-site-positional-shift   inventory.usp_ReserveStock ... [workers/billing-worker/billing_worker/invoicing.py:16]
ERROR  reference-to-removed         sales.Orders.LegacyRef ...     [src/Contoso.Orders.Api/Data/RetailDbContext.cs:19]
ERROR  call-site-unknown-param      sales.usp_GetOrderSummary @CustomerId ... [src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23]
ERROR  scan.missing-where-update    ... UPDATE sales.Orders SET Channel = 'web' [database/migrations/V2026.12.15.1__order_api_v3.sql:7]
...
WAIVED param-type-narrowed          billing.usp_CreateInvoice @Notes ... (API has rejected notes over 200 characters since v2.0 (BILL-311) ...)
Result: FAIL - 15 error(s), 1 warning(s), 1 waived
```

Every error has confirmed evidence and an exact `file:line`. The narrowing of `@Notes` is reported but doesn't block, because an unexpired waiver with a reason covers it.

### 6. Contract history finds the last compatible version → [`06-contract-history.md`](output/06-contract-history.md)

| Release | Last compatible | Introduced by | Object | Rule |
|---|---|---|---|---|
| v2.0 | v1.1 | Omar Haddad, 2026-01-12 | `sales.usp_CreateOrder` | `param-inserted` |
| v2.1 | v2.0 | **Priya Raman**, 2026-03-30 (feature branch, merged by Omar) | `billing.usp_GetOutstandingInvoices` | `param-renamed` |
| v2.2 | v2.1 | Sam Okafor, 2026-05-25 | `inventory.StockItems` | `column-type-narrowed` |
| this PR | **v2.2** | Sara Ahmed, 2026-12-07 | `sales.usp_GetOrderSummary`, `inventory.usp_ReserveStock`, `sales.Orders`, ... | |

### 7. Migration and rollback plans → [`07-migration-plan.md`](output/07-migration-plan.md) · [`07-rollback.sql`](output/07-rollback.sql)

- **Per step:** risk, release phase and reversibility. The unbounded `UPDATE` is HIGH risk, and dropping `LegacyRef` is not reversible.
- **Pre-deployment backups** of the rows each data change will touch.
- **Release sequencing:** add `WarehouseId` and the safe changes in release N, update the callers, and ship the contract-breaking steps in release N+1.
- **A draft rollback** in reverse order that restores the exact `main` definitions of every changed procedure and view.

## How the PR should be fixed

The reports point to a backward-compatible version of the same feature:
- Keep `@CustomerId` and *append* an optional `@CustomerKey`.
- *Append* `@WarehouseId` after `@ReservationId`.
- Add `WHERE Channel IS NULL` to the backfill.
- Keep `LegacyRef` until EF Core and the billing worker stop reading it, then drop it in a later release with the waiver process.

Try it: make those four edits in `proposed-change/` and run `run_demo.py` again. The gate passes with 0 errors, and only the waived `@Notes` change remains in the report.
