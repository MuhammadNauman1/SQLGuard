CREATE OR ALTER VIEW dbo.vw_OpenInvoices
AS
SELECT i.InvoiceId, i.InvoiceNo, c.Name AS CustomerName, i.Total, i.DueDate
FROM dbo.Invoice i
JOIN dbo.Customer c ON c.CustomerId = i.CustomerId
WHERE i.Status = 'O';
GO
