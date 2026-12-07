CREATE OR ALTER PROCEDURE inventory.usp_ReserveStock
    @OrderId       INT,
    @WarehouseId   INT = NULL,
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
        WHERE Sku = @Sku AND (@WarehouseId IS NULL OR WarehouseId = @WarehouseId)
          AND OnHand - Reserved >= @Quantity;

        IF @@ROWCOUNT = 0
            THROW 50020, N'Insufficient stock.', 1;

        INSERT INTO inventory.Reservations (OrderId, WarehouseId, Sku, Quantity, ExpiresAt)
        VALUES (@OrderId, @WarehouseId, @Sku, @Quantity, DATEADD(HOUR, 24, SYSUTCDATETIME()));

        SET @ReservationId = SCOPE_IDENTITY();
    COMMIT TRANSACTION;
END
GO
