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
