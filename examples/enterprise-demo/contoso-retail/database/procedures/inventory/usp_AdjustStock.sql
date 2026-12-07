CREATE OR ALTER PROCEDURE inventory.usp_AdjustStock
    @Sku         VARCHAR(20),
    @WarehouseId INT,
    @Delta       INT,
    @Reason      NVARCHAR(100)
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE inventory.StockItems
    SET OnHand = OnHand + @Delta
    WHERE Sku = @Sku AND WarehouseId = @WarehouseId;

    IF @@ROWCOUNT = 0
        INSERT INTO inventory.StockItems (Sku, WarehouseId, OnHand) VALUES (@Sku, @WarehouseId, @Delta);
END
GO
