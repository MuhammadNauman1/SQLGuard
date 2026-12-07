# 6. Contract history

Contracts rebuilt at every release and on this branch. Each breaking change names its last compatible release and the exact commit that introduced it, including one that arrived through a merged feature branch.

```console
$ python $SQLGUARD/contract_history.py --repo .
```

Paths: `database/schemas.sql`, `database/tables`, `database/views`, `database/procedures` · 6 contract(s): `v1.0` → `v1.1` → `v2.0` → `v2.1` → `v2.2` → `feature/order-api-v3 (unreleased)`

Baseline `v1.0` (2025-09-15): 8 table(s), 12 procedure(s)/view(s)/function(s).

## Summary

| Release | Date | Breaking | Risky | Safe |
|---|---|---:|---:|---:|
| `v1.1` | 2025-10-21 | 0 | 0 | 2 |
| `v2.0` | 2026-01-27 | **1** | 0 | 4 |
| `v2.1` | 2026-04-14 | **1** | 0 | 0 |
| `v2.2` | 2026-05-25 | **1** | 0 | 0 |
| `feature/order-api-v3 (unreleased)` | 2026-12-07 | **5** | 0 | 3 |

## Breaking changes and where they were introduced

| Release | Last compatible | Introduced by commit | Author | Date | Object | Rule | Change |
|---|---|---|---|---|---|---|---|
| `v2.0` | `v1.1` | `f59845ad` Track the sales channel of each order | Omar Haddad | 2026-01-12 | `sales.usp_CreateOrder` | `param-inserted` | New optional parameter inserted at position 3, before existing parameters. Positional callers shift; append new parameters at the end instead. |
| `v2.1` | `v2.0` | `fa34f493` Make the overdue filter a minimum, rename parameter | Priya Raman | 2026-03-30 | `billing.usp_GetOutstandingInvoices` | `param-renamed` | Renamed to @MinDaysOverdue. Callers passing @DaysOverdue by name fail with '@DaysOverdue is not a parameter for procedure'; positional callers are unaffected. Keep the old name, or rename only after every caller is updated. |
| `v2.2` | `v2.1` | `8c5c193a` Normalize SKU length to the 20-character catalogue format | Sam Okafor | 2026-05-25 | `inventory.StockItems` | `column-type-narrowed` | VARCHAR(40) -> VARCHAR(20) can truncate values longer than 20. |
| `feature/order-api-v3 (unreleased)` | `v2.2` | `d742137a` Order API v3: customer keys, multi-warehouse reservations, d | Sara Ahmed | 2026-12-07 | `billing.usp_CreateInvoice` | `param-type-narrowed` | Type narrowed: NVARCHAR(500) -> NVARCHAR(200) can truncate values longer than 200. Existing values can be truncated, rounded or fail to convert. |
| `feature/order-api-v3 (unreleased)` | `v2.2` | `d742137a` Order API v3: customer keys, multi-warehouse reservations, d | Sara Ahmed | 2026-12-07 | `inventory.usp_ReserveStock` | `param-inserted` | New optional parameter inserted at position 2, before existing parameters. Positional callers shift; append new parameters at the end instead. |
| `feature/order-api-v3 (unreleased)` | `v2.2` | `d742137a` Order API v3: customer keys, multi-warehouse reservations, d | Sara Ahmed | 2026-12-07 | `sales.Orders` | `column-removed` | Column LegacyRef VARCHAR(30) removed. |
| `feature/order-api-v3 (unreleased)` | `v2.2` | `d742137a` Order API v3: customer keys, multi-warehouse reservations, d | Sara Ahmed | 2026-12-07 | `sales.usp_GetOrderSummary` | `param-removed` | Removed. Named callers fail; positional callers shift every later argument. |
| `feature/order-api-v3 (unreleased)` | `v2.2` | `d742137a` Order API v3: customer keys, multi-warehouse reservations, d | Sara Ahmed | 2026-12-07 | `sales.usp_GetOrderSummary` | `param-required-added` | New required parameter (no default). Every existing caller fails until updated. |

## Timeline by object

**`billing.usp_CreateInvoice`**
- `feature/order-api-v3 (unreleased)` breaking: @Notes: Type narrowed: NVARCHAR(500) -> NVARCHAR(200) can truncate values longer than 200. Existing values can be truncated, rounded or fail to convert. (commit `d742137a`, Sara Ahmed, 2026-12-07)

**`billing.usp_GetOutstandingInvoices`**
- `v2.1` breaking: @DaysOverdue: Renamed to @MinDaysOverdue. Callers passing @DaysOverdue by name fail with '@DaysOverdue is not a parameter for procedure'; positional callers are unaffected. Keep the old name, or rename only after every caller is updated. (commit `fa34f493`, Priya Raman, 2026-03-30)

**`inventory.StockItems`**
- `v2.2` breaking: Sku: VARCHAR(40) -> VARCHAR(20) can truncate values longer than 20. (commit `8c5c193a`, Sam Okafor, 2026-05-25)

**`inventory.usp_ReserveStock`**
- `feature/order-api-v3 (unreleased)` breaking: @WarehouseId: New optional parameter inserted at position 2, before existing parameters. Positional callers shift; append new parameters at the end instead. (commit `d742137a`, Sara Ahmed, 2026-12-07)

**`sales.Orders`**
- `v2.0` safe: Channel: Column Channel VARCHAR(10) added.
- `feature/order-api-v3 (unreleased)` breaking: LegacyRef: Column LegacyRef VARCHAR(30) removed. (commit `d742137a`, Sara Ahmed, 2026-12-07)

**`sales.usp_CreateOrder`**
- `v2.0` breaking: @Channel: New optional parameter inserted at position 3, before existing parameters. Positional callers shift; append new parameters at the end instead. (commit `f59845ad`, Omar Haddad, 2026-01-12)

**`sales.usp_GetOrderSummary`**
- `feature/order-api-v3 (unreleased)` breaking: @CustomerId: Removed. Named callers fail; positional callers shift every later argument. (commit `d742137a`, Sara Ahmed, 2026-12-07)
- `feature/order-api-v3 (unreleased)` breaking: @CustomerKey: New required parameter (no default). Every existing caller fails until updated. (commit `d742137a`, Sara Ahmed, 2026-12-07)

_Contracts are rebuilt offline from the SQL files at each revision. Changes made directly in a database without a matching script cannot appear here._

## The objects in this pull request

```console
$ python $SQLGUARD/contract_history.py --repo . --object sales.usp_GetOrderSummary --object inventory.usp_ReserveStock --include-safe --format text
```

```text
v1.0 -> v1.1 (2025-10-21): 0 breaking, 0 risky, 0 safe
v1.1 -> v2.0 (2026-01-27): 0 breaking, 0 risky, 0 safe
v2.0 -> v2.1 (2026-04-14): 0 breaking, 0 risky, 0 safe
v2.1 -> v2.2 (2026-05-25): 0 breaking, 0 risky, 0 safe
v2.2 -> feature/order-api-v3 (unreleased) (2026-12-07): 3 breaking, 0 risky, 0 safe
  BREAKING param-inserted             inventory.usp_ReserveStock @WarehouseId  <- d742137a Sara Ahmed 2026-12-07 "Order API v3: customer keys, multi-warehouse reser"  [last compatible: v2.2]
  BREAKING param-removed              sales.usp_GetOrderSummary @CustomerId  <- d742137a Sara Ahmed 2026-12-07 "Order API v3: customer keys, multi-warehouse reser"  [last compatible: v2.2]
  BREAKING param-required-added       sales.usp_GetOrderSummary @CustomerKey  <- d742137a Sara Ahmed 2026-12-07 "Order API v3: customer keys, multi-warehouse reser"  [last compatible: v2.2]
```
