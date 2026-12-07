CREATE OR ALTER PROCEDURE sales.usp_SearchOrders
    @Status  CHAR(1)     = NULL,
    @Channel VARCHAR(10) = NULL,
    @Top     INT         = 100
AS
BEGIN
    SET NOCOUNT ON;

    SELECT TOP (@Top) o.OrderId, o.OrderNumber, o.OrderDate, o.Status, o.Channel, o.TotalAmount
    FROM sales.Orders o
    WHERE (@Status IS NULL OR o.Status = @Status)
      AND (@Channel IS NULL OR o.Channel = @Channel)
    ORDER BY o.OrderDate DESC;
END
GO
