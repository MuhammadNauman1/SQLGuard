CREATE OR ALTER VIEW billing.vw_InvoiceExport
AS
SELECT i.InvoiceNumber,
       o.OrderNumber,
       c.Name AS CustomerName,
       i.IssuedAt,
       i.DueDate,
       i.Amount,
       i.TaxAmount,
       i.Status
FROM billing.Invoices i
JOIN sales.Orders o ON o.OrderId = i.OrderId
JOIN sales.Customers c ON c.CustomerId = o.CustomerId;
GO
