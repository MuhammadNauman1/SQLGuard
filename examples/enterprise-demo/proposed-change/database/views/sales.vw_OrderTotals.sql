CREATE OR ALTER VIEW sales.vw_OrderTotals
AS
SELECT o.OrderId,
       o.OrderNumber,
       o.CustomerId,
       o.Status,
       SUM(l.Quantity * l.UnitPrice) AS LinesTotal,
       COUNT(*) AS LineCount,
       MAX(o.OrderDate) AS LastActivity
FROM sales.Orders o
JOIN sales.OrderLines l ON l.OrderId = o.OrderId
GROUP BY o.OrderId, o.OrderNumber, o.CustomerId, o.Status;
GO
