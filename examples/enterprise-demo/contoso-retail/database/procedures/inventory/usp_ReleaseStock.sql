CREATE OR ALTER PROCEDURE inventory.usp_ReleaseStock
    @OrderId INT
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE s
    SET s.Reserved = s.Reserved - r.Quantity
    FROM inventory.StockItems s
    JOIN inventory.Reservations r ON r.Sku = s.Sku
    WHERE r.OrderId = @OrderId;

    DELETE FROM inventory.Reservations WHERE OrderId = @OrderId;
END
GO
