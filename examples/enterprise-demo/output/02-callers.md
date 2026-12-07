# 2. Affected callers

Every C#, Java, Node.js, Python and SQL caller of the changed procedures and the dropped column, with how each one passes its arguments.

```console
$ python $SQLGUARD/find_dependencies.py --repo . sales.usp_GetOrderSummary inventory.usp_ReserveStock billing.usp_CreateInvoice --column LegacyRef
```

# Dependency impact map

Repository: `.` - 40 file(s) scanned. Static text search only; see Limitations.

| Object | Confirmed | Possible | Files |
|---|---:|---:|---:|
| `sales.usp_GetOrderSummary` | 3 | 0 | 3 |
| `inventory.usp_ReserveStock` | 3 | 0 | 3 |
| `billing.usp_CreateInvoice` | 3 | 0 | 3 |
| `LegacyRef` (column) | 5 | 0 | 4 |

## References

| Object | Location | Kind | Binding | Args at call site | Confidence | Evidence |
|---|---|---|---|---|---|---|
| `LegacyRef` | `database/migrations/V2026.12.15.1__order_api_v3.sql:9` | sql-drop | unknown | - | Confirmed | `ALTER TABLE sales.Orders DROP COLUMN LegacyRef;` |
| `LegacyRef` | `src/Contoso.Orders.Api/Data/RetailDbContext.cs:19` | orm-mapping | unknown | - | Confirmed | `e.Property(o => o.ExternalReference).HasColumnName("LegacyRef").HasMaxLength(30);` |
| `LegacyRef` | `src/Contoso.Orders.Api/Data/RetailDbContext.cs:28` | orm-raw-sql | unknown | - | Confirmed | `Orders.FromSqlInterpolated($"SELECT * FROM sales.Orders WHERE LegacyRef = {reference}").To` |
| `LegacyRef` | `workers/billing-worker/billing_worker/models.py:15` | orm-mapping | unknown | - | Confirmed | `legacy_ref = Column("LegacyRef", String(30))  # reconciled against the old ERP export` |
| `LegacyRef` | `workers/billing-worker/billing_worker/reports.py:28` | raw-sql | unknown | - | Confirmed | `return conn.execute(text("SELECT OrderNumber, LegacyRef FROM sales.Orders WHERE LegacyRef ` |
| `billing.usp_CreateInvoice` | `database/procedures/billing/usp_CreateInvoice.sql:1` in `billing.usp_CreateInvoice` | definition | unknown | - | Confirmed | `CREATE OR ALTER PROCEDURE billing.usp_CreateInvoice` |
| `billing.usp_CreateInvoice` | `src/Contoso.Orders.Api/Repositories/InvoiceRepository.cs:15` | procedure-call | named | @DueDays, @InvoiceId, @Notes, @OrderId | Confirmed | `await db.ExecuteAsync("billing.usp_CreateInvoice", p, commandType: CommandType.StoredProce` |
| `billing.usp_CreateInvoice` | `workers/billing-worker/billing_worker/invoicing.py:8` | raw-sql | named | @OrderId, @DueDays, @Notes, @InvoiceId | Confirmed | `cur.execute("EXEC billing.usp_CreateInvoice @OrderId = ?, @DueDays = ?, @Notes = ?, @Invoi` |
| `inventory.usp_ReserveStock` | `database/procedures/inventory/usp_ReserveStock.sql:1` in `inventory.usp_ReserveStock` | definition | unknown | - | Confirmed | `CREATE OR ALTER PROCEDURE inventory.usp_ReserveStock` |
| `inventory.usp_ReserveStock` | `services/fulfillment/src/main/java/com/contoso/fulfillment/StockReservationDao.java:24` | procedure-call | positional | 4 positional | Confirmed | `CallableStatement cs = c.prepareCall("{call inventory.usp_ReserveStock(?, ?, ?, ?)}")) {` |
| `inventory.usp_ReserveStock` | `workers/billing-worker/billing_worker/invoicing.py:16` | procedure-call | positional | 4 positional | Confirmed | `cur.execute("{CALL inventory.usp_ReserveStock (?, ?, ?, ?)}", order_id, sku, quantity, 0)` |
| `sales.usp_GetOrderSummary` | `database/procedures/sales/usp_GetOrderSummary.sql:1` in `sales.usp_GetOrderSummary` | definition | unknown | - | Confirmed | `CREATE OR ALTER PROCEDURE sales.usp_GetOrderSummary` |
| `sales.usp_GetOrderSummary` | `services/storefront/src/orders.ts:8` | procedure-call | named | @CustomerId, @OrderId | Confirmed | `.execute("sales.usp_GetOrderSummary");` |
| `sales.usp_GetOrderSummary` | `src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23` | procedure-call | named | @CustomerId, @OrderId | Confirmed | `using var grid = await db.QueryMultipleAsync("sales.usp_GetOrderSummary",` |

## Limitations

- **1 dynamic call site(s)** build SQL or procedure names at runtime and cannot be linked statically:
  - `src/Contoso.Orders.Api/Repositories/InvoiceRepository.cs:21` `using var grid = await db.QueryMultipleAsync(GetInvoiceProc, new { InvoiceId = invoiceId },`
- Callers in other repositories, SQL Agent jobs, SSIS/ETL, BI reports and ad hoc scripts are outside this scan.
- Identifiers that merely share the object's name (class or variable names) are excluded unless --include-identifiers is used.
