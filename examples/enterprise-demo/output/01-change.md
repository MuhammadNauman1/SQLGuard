# 1. The change

Sara opens a pull request against `main` (release v2.2):

```text
d742137 Sara Ahmed 2026-12-07

    Order API v3: customer keys, multi-warehouse reservations, drop LegacyRef
```

```console
$ git diff --stat main...HEAD
```

```text
 database/migrations/V2026.12.15.1__order_api_v3.sql | 10 ++++++++++
 database/procedures/billing/usp_CreateInvoice.sql   |  2 +-
 database/procedures/inventory/usp_ReserveStock.sql  |  8 +++++---
 database/procedures/sales/usp_GetCustomerOrders.sql |  5 +++--
 database/procedures/sales/usp_GetOrderSummary.sql   |  6 +++---
 database/tables/inventory.sql                       |  1 +
 database/tables/sales.sql                           |  1 -
 database/views/sales.vw_OrderTotals.sql             |  3 ++-
 8 files changed, 25 insertions(+), 11 deletions(-)
```

```diff
diff --git a/database/procedures/billing/usp_CreateInvoice.sql b/database/procedures/billing/usp_CreateInvoice.sql
index 0eb270b..67f36f5 100644
--- a/database/procedures/billing/usp_CreateInvoice.sql
+++ b/database/procedures/billing/usp_CreateInvoice.sql
@@ -2,5 +2,5 @@ CREATE OR ALTER PROCEDURE billing.usp_CreateInvoice
     @OrderId   INT,
     @DueDays   INT           = 30,
-    @Notes     NVARCHAR(500) = NULL,
+    @Notes     NVARCHAR(200) = NULL,
     @InvoiceId INT OUTPUT
 AS
diff --git a/database/procedures/inventory/usp_ReserveStock.sql b/database/procedures/inventory/usp_ReserveStock.sql
index 350debb..cfafcaa 100644
--- a/database/procedures/inventory/usp_ReserveStock.sql
+++ b/database/procedures/inventory/usp_ReserveStock.sql
@@ -1,4 +1,5 @@
 CREATE OR ALTER PROCEDURE inventory.usp_ReserveStock
     @OrderId       INT,
+    @WarehouseId   INT = NULL,
     @Sku           VARCHAR(20),
     @Quantity      INT,
@@ -12,11 +13,12 @@ BEGIN
         UPDATE TOP (1) inventory.StockItems WITH (UPDLOCK, ROWLOCK)
         SET Reserved = Reserved + @Quantity
-        WHERE Sku = @Sku AND OnHand - Reserved >= @Quantity;
+        WHERE Sku = @Sku AND (@WarehouseId IS NULL OR WarehouseId = @WarehouseId)
+          AND OnHand - Reserved >= @Quantity;
 
         IF @@ROWCOUNT = 0
             THROW 50020, N'Insufficient stock.', 1;
 
-        INSERT INTO inventory.Reservations (OrderId, Sku, Quantity, ExpiresAt)
-        VALUES (@OrderId, @Sku, @Quantity, DATEADD(HOUR, 24, SYSUTCDATETIME()));
+        INSERT INTO inventory.Reservations (OrderId, WarehouseId, Sku, Quantity, ExpiresAt)
+        VALUES (@OrderId, @WarehouseId, @Sku, @Quantity, DATEADD(HOUR, 24, SYSUTCDATETIME()));
 
         SET @ReservationId = SCOPE_IDENTITY();
diff --git a/database/procedures/sales/usp_GetCustomerOrders.sql b/database/procedures/sales/usp_GetCustomerOrders.sql
index 5b59292..d81155b 100644
--- a/database/procedures/sales/usp_GetCustomerOrders.sql
+++ b/database/procedures/sales/usp_GetCustomerOrders.sql
@@ -1,5 +1,6 @@
 CREATE OR ALTER PROCEDURE sales.usp_GetCustomerOrders
     @CustomerId INT,
-    @From       DATE = NULL
+    @From       DATE = NULL,
+    @IncludeCancelled BIT = 0
 AS
 BEGIN
@@ -10,5 +11,5 @@ BEGIN
     WHERE o.CustomerId = @CustomerId
       AND (@From IS NULL OR o.OrderDate >= @From)
-      AND o.Status <> 'X'
+      AND (@IncludeCancelled = 1 OR o.Status <> 'X')
     ORDER BY o.OrderDate DESC;
 END
diff --git a/database/procedures/sales/usp_GetOrderSummary.sql b/database/procedures/sales/usp_GetOrderSummary.sql
index 82559d6..b76e92f 100644
--- a/database/procedures/sales/usp_GetOrderSummary.sql
+++ b/database/procedures/sales/usp_GetOrderSummary.sql
@@ -1,5 +1,5 @@
 CREATE OR ALTER PROCEDURE sales.usp_GetOrderSummary
-    @OrderId    INT,
-    @CustomerId INT
+    @OrderId     INT,
+    @CustomerKey UNIQUEIDENTIFIER
 AS
 BEGIN
@@ -15,5 +15,5 @@ BEGIN
     JOIN sales.Customers c ON c.CustomerId = o.CustomerId
     WHERE o.OrderId = @OrderId
-      AND o.CustomerId = @CustomerId;
+      AND c.CustomerKey = @CustomerKey;
 
     SELECT l.Sku, l.Quantity, l.UnitPrice
diff --git a/database/tables/inventory.sql b/database/tables/inventory.sql
index a88dd8d..f020fca 100644
--- a/database/tables/inventory.sql
+++ b/database/tables/inventory.sql
@@ -22,4 +22,5 @@ CREATE TABLE inventory.Reservations (
     Sku           VARCHAR(20)  NOT NULL,
     Quantity      INT          NOT NULL,
+    WarehouseId   INT          NULL,
     ReservedAt    DATETIME2(3) NOT NULL CONSTRAINT DF_Reservations_ReservedAt DEFAULT (SYSUTCDATETIME()),
     ExpiresAt     DATETIME2(3) NULL
diff --git a/database/tables/sales.sql b/database/tables/sales.sql
index 1d20288..9dd35bd 100644
--- a/database/tables/sales.sql
+++ b/database/tables/sales.sql
@@ -17,5 +17,4 @@ CREATE TABLE sales.Orders (
     Channel      VARCHAR(10)       NULL,
     TotalAmount  DECIMAL(18,2)     NOT NULL CONSTRAINT DF_Orders_Total DEFAULT (0),
-    LegacyRef    VARCHAR(30)       NULL,
     CONSTRAINT UQ_Orders_Number UNIQUE (OrderNumber),
     CONSTRAINT FK_Orders_Customers FOREIGN KEY (CustomerId) REFERENCES sales.Customers (CustomerId)
```
