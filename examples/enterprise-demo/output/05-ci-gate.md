# 5. CI gate

The same check the GitHub Action runs on the pull request, configured by [`sqlguard.json`](../contoso-retail/sqlguard.json). Exit code **1**: the pull request is blocked.

```console
$ python $SQLGUARD/ci_gate.py --base main
```

```text
SQL contract gate: main (8c5c193a) -> working tree
ERROR  scan.missing-where-update    database/migrations/V2026.12.15.1__order_api_v3.sql UPDATE sales.Orders SET Channel = 'web': UPDATE has no WHERE clause and will overwrite every row in the target. Confirm this is intentional. [database/migrations/V2026.12.15.1__order_api_v3.sql:7]
ERROR  call-site-positional-shift   inventory.usp_ReserveStock inventory.usp_ReserveStock: Positional call with 4 argument(s): position(s) now map to @OrderId, @WarehouseId, @Sku, @Quantity instead of @OrderId, @Sku, @Quantity, @ReservationId. [services/fulfillment/src/main/java/com/contoso/fulfillment/StockReservationDao.java:24]
ERROR  call-site-positional-shift   inventory.usp_ReserveStock inventory.usp_ReserveStock: Positional call with 4 argument(s): position(s) now map to @OrderId, @WarehouseId, @Sku, @Quantity instead of @OrderId, @Sku, @Quantity, @ReservationId. [workers/billing-worker/billing_worker/invoicing.py:16]
ERROR  param-inserted               inventory.usp_ReserveStock @WarehouseId: New optional parameter inserted at position 2, before existing parameters. Positional callers shift; append new parameters at the end instead. [database/procedures/inventory/usp_ReserveStock.sql:3]
ERROR  column-removed               sales.Orders LegacyRef: Column LegacyRef VARCHAR(30) removed. [database/tables/sales.sql:11]
ERROR  reference-to-removed         sales.Orders.LegacyRef LegacyRef: orm-mapping still references removed column sales.Orders.LegacyRef: e.Property(o => o.ExternalReference).HasColumnName("LegacyRef").HasMaxLength(30); [src/Contoso.Orders.Api/Data/RetailDbContext.cs:19]
ERROR  reference-to-removed         sales.Orders.LegacyRef LegacyRef: orm-raw-sql still references removed column sales.Orders.LegacyRef: Orders.FromSqlInterpolated($"SELECT * FROM sales.Orders WHERE LegacyRef = {reference}").ToListAsync( [src/Contoso.Orders.Api/Data/RetailDbContext.cs:28]
ERROR  reference-to-removed         sales.Orders.LegacyRef LegacyRef: orm-mapping still references removed column sales.Orders.LegacyRef: legacy_ref = Column("LegacyRef", String(30))  # reconciled against the old ERP export [workers/billing-worker/billing_worker/models.py:15]
ERROR  reference-to-removed         sales.Orders.LegacyRef LegacyRef: raw-sql still references removed column sales.Orders.LegacyRef: return conn.execute(text("SELECT OrderNumber, LegacyRef FROM sales.Orders WHERE LegacyRef IS NOT NUL [workers/billing-worker/billing_worker/reports.py:28]
ERROR  call-site-missing-required   sales.usp_GetOrderSummary @CustomerKey: Does not pass @CustomerKey, which is now required. [services/storefront/src/orders.ts:8]
ERROR  call-site-missing-required   sales.usp_GetOrderSummary @CustomerKey: Does not pass @CustomerKey, which is now required. [src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23]
ERROR  call-site-unknown-param      sales.usp_GetOrderSummary @CustomerId: Passes @CustomerId, which the new procedure does not declare. [services/storefront/src/orders.ts:8]
ERROR  call-site-unknown-param      sales.usp_GetOrderSummary @CustomerId: Passes @CustomerId, which the new procedure does not declare. [src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23]
ERROR  param-removed                sales.usp_GetOrderSummary @CustomerId: Removed. Named callers fail; positional callers shift every later argument. [database/procedures/sales/usp_GetOrderSummary.sql:1]
ERROR  param-required-added         sales.usp_GetOrderSummary @CustomerKey: New required parameter (no default). Every existing caller fails until updated. [database/procedures/sales/usp_GetOrderSummary.sql:3]
WARN   scan.destructive-ddl         database/migrations/V2026.12.15.1__order_api_v3.sql DROP COLUMN: DROP COLUMN destroys data. Verify data-loss impact, dependencies, backups, and staged (expand/contract) rollout. [database/migrations/V2026.12.15.1__order_api_v3.sql:9]
WAIVED param-type-narrowed          billing.usp_CreateInvoice @Notes: Type narrowed: NVARCHAR(500) -> NVARCHAR(200) can truncate values longer than 200. Existing values can be truncated, rounded or fail to convert. [database/procedures/billing/usp_CreateInvoice.sql:4] (API has rejected notes over 200 characters since v2.0 (BILL-311); longest stored note is 148 (until 2027-06-30))
Result: FAIL - 15 error(s), 1 warning(s), 1 waived
```

**Job summary on GitHub:**

## ❌ Blocking database contract changes

Compared `main` (`8c5c193a`) with this branch. **15 error(s)** · 1 warning(s) · 1 waived · 3 safe change(s).

### Blocking

| Rule | Object | Detail | Location | Evidence |
|---|---|---|---|---|
| `scan.missing-where-update` | `database/migrations/V2026.12.15.1__order_api_v3.sql` | UPDATE has no WHERE clause and will overwrite every row in the target. Confirm this is intentional. | `database/migrations/V2026.12.15.1__order_api_v3.sql:7` | confirmed |
| `call-site-positional-shift` | `inventory.usp_ReserveStock` | Positional call with 4 argument(s): position(s) now map to @OrderId, @WarehouseId, @Sku, @Quantity instead of @OrderId, @Sku, @Quantity, @ReservationId. | `services/fulfillment/src/main/java/com/contoso/fulfillment/StockReservationDao.java:24` | confirmed |
| `call-site-positional-shift` | `inventory.usp_ReserveStock` | Positional call with 4 argument(s): position(s) now map to @OrderId, @WarehouseId, @Sku, @Quantity instead of @OrderId, @Sku, @Quantity, @ReservationId. | `workers/billing-worker/billing_worker/invoicing.py:16` | confirmed |
| `param-inserted` | `inventory.usp_ReserveStock` | New optional parameter inserted at position 2, before existing parameters. Positional callers shift; append new parameters at the end instead. | `database/procedures/inventory/usp_ReserveStock.sql:3` | confirmed |
| `column-removed` | `sales.Orders` | Column LegacyRef VARCHAR(30) removed. | `database/tables/sales.sql:11` | confirmed |
| `reference-to-removed` | `sales.Orders.LegacyRef` | orm-mapping still references removed column sales.Orders.LegacyRef: e.Property(o => o.ExternalReference).HasColumnName("LegacyRef").HasMaxLength(30); | `src/Contoso.Orders.Api/Data/RetailDbContext.cs:19` | confirmed |
| `reference-to-removed` | `sales.Orders.LegacyRef` | orm-raw-sql still references removed column sales.Orders.LegacyRef: Orders.FromSqlInterpolated($"SELECT * FROM sales.Orders WHERE LegacyRef = {reference}").ToListAsync( | `src/Contoso.Orders.Api/Data/RetailDbContext.cs:28` | confirmed |
| `reference-to-removed` | `sales.Orders.LegacyRef` | orm-mapping still references removed column sales.Orders.LegacyRef: legacy_ref = Column("LegacyRef", String(30))  # reconciled against the old ERP export | `workers/billing-worker/billing_worker/models.py:15` | confirmed |
| `reference-to-removed` | `sales.Orders.LegacyRef` | raw-sql still references removed column sales.Orders.LegacyRef: return conn.execute(text("SELECT OrderNumber, LegacyRef FROM sales.Orders WHERE LegacyRef IS NOT NUL | `workers/billing-worker/billing_worker/reports.py:28` | confirmed |
| `call-site-missing-required` | `sales.usp_GetOrderSummary` | Does not pass @CustomerKey, which is now required. | `services/storefront/src/orders.ts:8` | confirmed |
| `call-site-missing-required` | `sales.usp_GetOrderSummary` | Does not pass @CustomerKey, which is now required. | `src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23` | confirmed |
| `call-site-unknown-param` | `sales.usp_GetOrderSummary` | Passes @CustomerId, which the new procedure does not declare. | `services/storefront/src/orders.ts:8` | confirmed |
| `call-site-unknown-param` | `sales.usp_GetOrderSummary` | Passes @CustomerId, which the new procedure does not declare. | `src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23` | confirmed |
| `param-removed` | `sales.usp_GetOrderSummary` | Removed. Named callers fail; positional callers shift every later argument. | `database/procedures/sales/usp_GetOrderSummary.sql:1` | confirmed |
| `param-required-added` | `sales.usp_GetOrderSummary` | New required parameter (no default). Every existing caller fails until updated. | `database/procedures/sales/usp_GetOrderSummary.sql:3` | confirmed |

### Warnings

| Rule | Object | Detail | Location | Evidence | Note |
|---|---|---|---|---|---|
| `scan.destructive-ddl` | `database/migrations/V2026.12.15.1__order_api_v3.sql` | DROP COLUMN destroys data. Verify data-loss impact, dependencies, backups, and staged (expand/contract) rollout. | `database/migrations/V2026.12.15.1__order_api_v3.sql:9` | confirmed |  |

### Waived

| Rule | Object | Detail | Location | Evidence | Note |
|---|---|---|---|---|---|
| `param-type-narrowed` | `billing.usp_CreateInvoice` | Type narrowed: NVARCHAR(500) -> NVARCHAR(200) can truncate values longer than 200. Existing values can be truncated, rounded or fail to convert. | `database/procedures/billing/usp_CreateInvoice.sql:4` | confirmed | API has rejected notes over 200 characters since v2.0 (BILL-311); longest stored note is 148 (until 2027-06-30) |

<details><summary>Safe changes</summary>

| Rule | Object | Detail | Location | Evidence |
|---|---|---|---|---|
| `column-added` | `inventory.Reservations` | Column WarehouseId INT added. | `database/tables/inventory.sql:24` | confirmed |
| `param-appended` | `sales.usp_GetCustomerOrders` | New optional parameter appended (default 0). Backward compatible for named and positional callers. | `database/procedures/sales/usp_GetCustomerOrders.sql:4` | confirmed |
| `result-column-appended` | `sales.vw_OrderTotals` | Column(s) added: LastActivity at the end. Name-based readers are fine; INSERT ... EXEC into a fixed table breaks. | `database/views/sales.vw_OrderTotals.sql:1` | confirmed |

</details>

**How to resolve:** make the change backward compatible (keep old names, append optional parameters, add columns as NULL or with a default, use expand/contract), update the callers listed above in the same pull request, or add a waiver with a reason and an expiry date to `sqlguard.json`.
