CREATE OR ALTER PROCEDURE inventory.usp_GetStockLevels
    @Sku           VARCHAR(20) = NULL,
    @WarehouseCode CHAR(4)     = NULL
AS
BEGIN
    SET NOCOUNT ON;

    SELECT s.Sku,
           w.Code AS WarehouseCode,
           s.OnHand,
           s.Reserved,
           s.OnHand - s.Reserved AS Available
    FROM inventory.StockItems s
    JOIN inventory.Warehouses w ON w.WarehouseId = s.WarehouseId
    WHERE (@Sku IS NULL OR s.Sku = @Sku)
      AND (@WarehouseCode IS NULL OR w.Code = @WarehouseCode);
END
GO
