# 7. Migration and rollback plan

The deployment (migration script plus the changed procedures and view) planned against the schema on `main`: risk and release phase per step, pre-deployment checks, release sequencing and a draft rollback ([`07-rollback.sql`](07-rollback.sql)).

```console
$ python $SQLGUARD/migration_plan.py plan database/migrations/V2026.12.15.1__order_api_v3.sql database/procedures/sales/usp_GetOrderSummary.sql database/procedures/inventory/usp_ReserveStock.sql database/procedures/billing/usp_CreateInvoice.sql database/procedures/sales/usp_GetCustomerOrders.sql database/views/sales.vw_OrderTotals.sql --before <main>/database/schemas.sql --before <main>/database/tables --before <main>/database/views --before <main>/database/procedures --rollback-out rollback.sql
```

**Overall risk:** HIGH &nbsp;|&nbsp; **Steps:** 9 &nbsp;|&nbsp; **Not reversible:** 3 &nbsp;|&nbsp; **Need manual rollback:** 0 &nbsp;|&nbsp; **Dialect:** sqlserver

## Steps

| # | Where | Change | Phase | Risk | Reversible |
|---:|---|---|---|---|---|
| 1 | V2026.12.15.1__order_api_v3.sql:2 | Add column inventory.Reservations.WarehouseId INT | expand | LOW | yes |
| 2 | V2026.12.15.1__order_api_v3.sql:4 | Update rows in inventory.Reservations | migrate | MEDIUM | no |
| 3 | V2026.12.15.1__order_api_v3.sql:7 | Update rows in sales.Orders | migrate | HIGH | no |
| 4 | V2026.12.15.1__order_api_v3.sql:9 | Drop column sales.Orders.LegacyRef | contract | HIGH | no |
| 5 | usp_GetOrderSummary.sql:1 | Create or alter procedure sales.usp_GetOrderSummary | contract | HIGH | yes |
| 6 | usp_ReserveStock.sql:1 | Create or alter procedure inventory.usp_ReserveStock | contract | HIGH | yes |
| 7 | usp_CreateInvoice.sql:1 | Create or alter procedure billing.usp_CreateInvoice | contract | HIGH | yes |
| 8 | usp_GetCustomerOrders.sql:1 | Create or alter procedure sales.usp_GetCustomerOrders | expand | MEDIUM | yes |
| 9 | sales.vw_OrderTotals.sql:1 | Create or alter view sales.vw_OrderTotals | expand | MEDIUM | yes |

## Step notes

**1. Add column inventory.Reservations.WarehouseId INT**
- Rollback discards values written to the new column.

**2. Update rows in inventory.Reservations**
- Run in bounded batches on large tables; make the step idempotent so a retry is safe.

**3. Update rows in sales.Orders**
- No WHERE clause: this UPDATE touches every row in sales.Orders. Add the intended filter (for a backfill, usually WHERE <column> IS NULL).
- Run in bounded batches on large tables; make the step idempotent so a retry is safe.

**4. Drop column sales.Orders.LegacyRef**
- Data in the column is destroyed. Drop dependent indexes, constraints, statistics and schema-bound views first. Ship only after no deployed application version reads or writes the column.

**5. Create or alter procedure sales.usp_GetOrderSummary**
- Contract break: @CustomerId: Removed. Named callers fail; positional callers shift every later argument.
- Contract break: @CustomerKey: New required parameter (no default). Every existing caller fails until updated.
- Run proc_compat.py against the previous version and its callers before deploying.

**6. Create or alter procedure inventory.usp_ReserveStock**
- Contract break: @WarehouseId: New optional parameter inserted at position 2, before existing parameters. Positional callers shift; append new parameters at the end instead.
- Run proc_compat.py against the previous version and its callers before deploying.

**7. Create or alter procedure billing.usp_CreateInvoice**
- Contract break: @Notes: Type narrowed: NVARCHAR(500) -> NVARCHAR(200) can truncate values longer than 200. Existing values can be truncated, rounded or fail to convert.
- Run proc_compat.py against the previous version and its callers before deploying.

**8. Create or alter procedure sales.usp_GetCustomerOrders**
- Run proc_compat.py against the previous version and its callers before deploying.

**9. Create or alter view sales.vw_OrderTotals**
- Check dependent objects and callers of the changed definition.

## Pre-deployment checks

Run against a production-sized copy before deploying.

```sql
-- Step 2: Update rows in inventory.Reservations
SELECT * INTO inventory.Reservations_rows_YYYYMMDD FROM inventory.Reservations WHERE WarehouseId IS NULL;
-- Step 3: Update rows in sales.Orders
SELECT * INTO sales.Orders_rows_YYYYMMDD FROM sales.Orders;
-- Step 4: Drop column sales.Orders.LegacyRef
SELECT * INTO sales.Orders_LegacyRef_backup_YYYYMMDD FROM sales.Orders;
```

## Release sequencing

This migration mixes 3 additive (expand) step(s) with 4 breaking (contract) step(s). If the previous application version can still be running during deployment, split it:

1. **Release N:** Add column inventory.Reservations.WarehouseId INT; Create or alter procedure sales.usp_GetCustomerOrders; Create or alter view sales.vw_OrderTotals; Update rows in inventory.Reservations; Update rows in sales.Orders.
2. Deploy application code that no longer depends on the old shape; verify in production.
3. **Release N+1:** Drop column sales.Orders.LegacyRef; Create or alter procedure sales.usp_GetOrderSummary; Create or alter procedure inventory.usp_ReserveStock; Create or alter procedure billing.usp_CreateInvoice.

## Draft rollback script

```sql
-- DRAFT ROLLBACK for V2026.12.15.1__order_api_v3.sql (+5 file(s))
-- Generated by SQL Change Guardian. Review every statement; test on a restored copy first.
-- Steps run in reverse order of the forward migration.

-- Step 9: Create or alter view sales.vw_OrderTotals
CREATE OR ALTER VIEW sales.vw_OrderTotals
AS
SELECT o.OrderId,
       o.OrderNumber,
       o.CustomerId,
       o.Status,
       SUM(l.Quantity * l.UnitPrice) AS LinesTotal,
       COUNT(*) AS LineCount
FROM sales.Orders o
JOIN sales.OrderLines l ON l.OrderId = o.OrderId
GROUP BY o.OrderId, o.OrderNumber, o.CustomerId, o.Status;
GO

-- Step 8: Create or alter procedure sales.usp_GetCustomerOrders
CREATE OR ALTER PROCEDURE sales.usp_GetCustomerOrders
    @CustomerId INT,
    @From       DATE = NULL
AS
BEGIN
    SET NOCOUNT ON;

    SELECT o.OrderId, o.OrderNumber, o.OrderDate, o.Status, o.TotalAmount
    FROM sales.Orders o
    WHERE o.CustomerId = @CustomerId
      AND (@From IS NULL OR o.OrderDate >= @From)
      AND o.Status <> 'X'
    ORDER BY o.OrderDate DESC;
END
GO

-- Step 7: Create or alter procedure billing.usp_CreateInvoice
CREATE OR ALTER PROCEDURE billing.usp_CreateInvoice
    @OrderId   INT,
    @DueDays   INT           = 30,
    @Notes     NVARCHAR(500) = NULL,
    @InvoiceId INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO billing.Invoices (InvoiceNumber, OrderId, IssuedAt, DueDate, Amount, Notes)
    SELECT CONCAT('INV-', o.OrderNumber), o.OrderId, CAST(SYSUTCDATETIME() AS DATE),
           DATEADD(DAY, @DueDays, CAST(SYSUTCDATETIME() AS DATE)), o.TotalAmount, @Notes
    FROM sales.Orders o
    WHERE o.OrderId = @OrderId;

    SET @InvoiceId = SCOPE_IDENTITY();
END
GO

-- Step 6: Create or alter procedure inventory.usp_ReserveStock
CREATE OR ALTER PROCEDURE inventory.usp_ReserveStock
    @OrderId       INT,
    @Sku           VARCHAR(20),
    @Quantity      INT,
    @ReservationId BIGINT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRANSACTION;
        UPDATE TOP (1) inventory.StockItems WITH (UPDLOCK, ROWLOCK)
        SET Reserved = Reserved + @Quantity
        WHERE Sku = @Sku AND OnHand - Reserved >= @Quantity;

        IF @@ROWCOUNT = 0
            THROW 50020, N'Insufficient stock.', 1;

        INSERT INTO inventory.Reservations (OrderId, Sku, Quantity, ExpiresAt)
        VALUES (@OrderId, @Sku, @Quantity, DATEADD(HOUR, 24, SYSUTCDATETIME()));

        SET @ReservationId = SCOPE_IDENTITY();
    COMMIT TRANSACTION;
END
GO

-- Step 5: Create or alter procedure sales.usp_GetOrderSummary
CREATE OR ALTER PROCEDURE sales.usp_GetOrderSummary
    @OrderId    INT,
    @CustomerId INT
AS
BEGIN
    SET NOCOUNT ON;

    SELECT o.OrderId,
           o.OrderNumber,
           o.OrderDate,
           o.Status,
           o.TotalAmount,
           c.Name AS CustomerName
    FROM sales.Orders o
    JOIN sales.Customers c ON c.CustomerId = o.CustomerId
    WHERE o.OrderId = @OrderId
      AND o.CustomerId = @CustomerId;

    SELECT l.Sku, l.Quantity, l.UnitPrice
    FROM sales.OrderLines l
    WHERE l.OrderId = @OrderId;
END
GO

-- Step 4: Drop column sales.Orders.LegacyRef  [NOT REVERSIBLE - needs backup]
ALTER TABLE sales.Orders ADD LegacyRef VARCHAR(30) NULL;
-- reload LegacyRef from the backup, then restore NOT NULL/DEFAULT if needed: LegacyRef VARCHAR(30) NULL

-- Step 3: Update rows in sales.Orders  [NOT REVERSIBLE - needs backup]
-- Restore affected rows of sales.Orders from Orders_rows_YYYYMMDD (taken by the pre-check).

-- Step 2: Update rows in inventory.Reservations  [NOT REVERSIBLE - needs backup]
-- Restore affected rows of inventory.Reservations from Reservations_rows_YYYYMMDD (taken by the pre-check).

-- Step 1: Add column inventory.Reservations.WarehouseId INT
ALTER TABLE inventory.Reservations DROP COLUMN WarehouseId;
```

_Generated drafts for review. Nothing was executed. A rollback script cannot restore data destroyed by a forward step; take and verify backups for every step marked NOT REVERSIBLE._
