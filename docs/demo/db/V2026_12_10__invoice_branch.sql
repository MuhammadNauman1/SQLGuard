-- Proposed release: filter invoices by branch, rename two parameters
ALTER TABLE dbo.Invoice ADD BranchId INT NULL;
GO
CREATE OR ALTER PROCEDURE dbo.usp_GetInvoices
    @CustomerId INT,
    @FromDate   DATE = NULL,
    @StatusCode CHAR(1) = 'P',
    @Count      INT OUTPUT,
    @BranchId   INT = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SELECT i.InvoiceId, i.InvoiceNo, i.Total AS Amount, CustomerName = c.Name
    FROM dbo.Invoice i
    JOIN dbo.Customer c ON c.CustomerId = i.CustomerId
    WHERE i.CustomerId = @CustomerId
      AND (@FromDate IS NULL OR i.InvoiceDate >= @FromDate)
      AND (@BranchId IS NULL OR i.BranchId = @BranchId)
      AND i.Status = @StatusCode;
    SET @Count = @@ROWCOUNT;
END
GO
