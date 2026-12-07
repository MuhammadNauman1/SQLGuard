# 4. Compatibility analysis

Each changed procedure compared with `main`, and every call site checked against the new signature.

```console
$ python $SQLGUARD/proc_compat.py --git-base main database/procedures/sales/usp_GetOrderSummary.sql --repo .
```

```console
$ python $SQLGUARD/proc_compat.py --git-base main database/procedures/inventory/usp_ReserveStock.sql --repo .
```

```console
$ python $SQLGUARD/proc_compat.py --git-base main database/procedures/billing/usp_CreateInvoice.sql --repo .
```

```console
$ python $SQLGUARD/proc_compat.py --git-base main database/procedures/sales/usp_GetCustomerOrders.sql --repo .
```

## `sales.usp_GetOrderSummary`: Breaking

6 breaking, 0 warning(s), 0 info.

| # | Old parameter | New parameter |
|---:|---|---|
| 1 | `@OrderId INT` | `@OrderId INT` |
| 2 | `@CustomerId INT` | `@CustomerKey UNIQUEIDENTIFIER` |

| Severity | Area | Subject | Finding | Location |
|---|---|---|---|---|
| BREAKING | call-site | `@CustomerId` | Passes @CustomerId, which the new procedure does not declare. | `services/storefront/src/orders.ts:8` |
| BREAKING | call-site | `@CustomerKey` | Does not pass @CustomerKey, which is now required. | `services/storefront/src/orders.ts:8` |
| BREAKING | call-site | `@CustomerId` | Passes @CustomerId, which the new procedure does not declare. | `src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23` |
| BREAKING | call-site | `@CustomerKey` | Does not pass @CustomerKey, which is now required. | `src/Contoso.Orders.Api/Repositories/OrderRepository.cs:23` |
| BREAKING | parameter | `@CustomerId` | Removed. Named callers fail; positional callers shift every later argument. |  |
| BREAKING | parameter | `@CustomerKey` | New required parameter (no default). Every existing caller fails until updated. |  |

_Heuristic, offline comparison. Result-set detection reads top-level SELECT statements; dynamic SQL, temporary-table shapes and conditional branches need manual review._

## `inventory.usp_ReserveStock`: Breaking

3 breaking, 0 warning(s), 0 info.

| # | Old parameter | New parameter |
|---:|---|---|
| 1 | `@OrderId INT` | `@OrderId INT` |
| 2 | `@Sku VARCHAR(20)` | `@WarehouseId INT = NULL` |
| 3 | `@Quantity INT` | `@Sku VARCHAR(20)` |
| 4 | `@ReservationId BIGINT OUTPUT` | `@Quantity INT` |
| 5 | - | `@ReservationId BIGINT OUTPUT` |

| Severity | Area | Subject | Finding | Location |
|---|---|---|---|---|
| BREAKING | call-site | `inventory.usp_ReserveStock` | Positional call with 4 argument(s): position(s) now map to @OrderId, @WarehouseId, @Sku, @Quantity instead of @OrderId, @Sku, @Quantity, @ReservationId. | `services/fulfillment/src/main/java/com/contoso/fulfillment/StockReservationDao.java:24` |
| BREAKING | call-site | `inventory.usp_ReserveStock` | Positional call with 4 argument(s): position(s) now map to @OrderId, @WarehouseId, @Sku, @Quantity instead of @OrderId, @Sku, @Quantity, @ReservationId. | `workers/billing-worker/billing_worker/invoicing.py:16` |
| BREAKING | parameter | `@WarehouseId` | New optional parameter inserted at position 2, before existing parameters. Positional callers shift; append new parameters at the end instead. |  |

_Heuristic, offline comparison. Result-set detection reads top-level SELECT statements; dynamic SQL, temporary-table shapes and conditional branches need manual review._

## `billing.usp_CreateInvoice`: Breaking

1 breaking, 0 warning(s), 2 info.

| # | Old parameter | New parameter |
|---:|---|---|
| 1 | `@OrderId INT` | `@OrderId INT` |
| 2 | `@DueDays INT = 30` | `@DueDays INT = 30` |
| 3 | `@Notes NVARCHAR(500) = NULL` | `@Notes NVARCHAR(200) = NULL` |
| 4 | `@InvoiceId INT OUTPUT` | `@InvoiceId INT OUTPUT` |

| Severity | Area | Subject | Finding | Location |
|---|---|---|---|---|
| BREAKING | parameter | `@Notes` | Type narrowed: NVARCHAR(500) -> NVARCHAR(200) can truncate values longer than 200. Existing values can be truncated, rounded or fail to convert. |  |
| INFO | call-site | `billing.usp_CreateInvoice` | Named arguments match the new signature. | `src/Contoso.Orders.Api/Repositories/InvoiceRepository.cs:15` |
| INFO | call-site | `billing.usp_CreateInvoice` | Named arguments match the new signature. | `workers/billing-worker/billing_worker/invoicing.py:8` |

_Heuristic, offline comparison. Result-set detection reads top-level SELECT statements; dynamic SQL, temporary-table shapes and conditional branches need manual review._

## `sales.usp_GetCustomerOrders`: Compatible

0 breaking, 0 warning(s), 2 info.

| # | Old parameter | New parameter |
|---:|---|---|
| 1 | `@CustomerId INT` | `@CustomerId INT` |
| 2 | `@From DATE = NULL` | `@From DATE = NULL` |
| 3 | - | `@IncludeCancelled BIT = 0` |

| Severity | Area | Subject | Finding | Location |
|---|---|---|---|---|
| INFO | call-site | `sales.usp_GetCustomerOrders` | Named arguments match the new signature. | `src/Contoso.Orders.Api/Repositories/OrderRepository.cs:32` |
| INFO | parameter | `@IncludeCancelled` | New optional parameter appended (default 0). Backward compatible for named and positional callers. |  |

_Heuristic, offline comparison. Result-set detection reads top-level SELECT statements; dynamic SQL, temporary-table shapes and conditional branches need manual review._
