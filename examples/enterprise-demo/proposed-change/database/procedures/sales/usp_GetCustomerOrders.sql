CREATE OR ALTER PROCEDURE sales.usp_GetCustomerOrders
    @CustomerId INT,
    @From       DATE = NULL,
    @IncludeCancelled BIT = 0
AS
BEGIN
    SET NOCOUNT ON;

    SELECT o.OrderId, o.OrderNumber, o.OrderDate, o.Status, o.TotalAmount
    FROM sales.Orders o
    WHERE o.CustomerId = @CustomerId
      AND (@From IS NULL OR o.OrderDate >= @From)
      AND (@IncludeCancelled = 1 OR o.Status <> 'X')
    ORDER BY o.OrderDate DESC;
END
GO
