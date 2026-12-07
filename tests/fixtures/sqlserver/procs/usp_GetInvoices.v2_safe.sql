CREATE OR ALTER PROCEDURE [dbo].[usp_GetInvoices]
    @CustomerId INT,
    @From       DATE = NULL,
    @Status     CHAR(1) = 'P',
    @Count      INT OUTPUT,
    @BranchId   INT = NULL
AS
BEGIN
    SET NOCOUNT ON;

    SELECT i.InvoiceId,
           i.InvoiceNo,
           i.Total AS Amount,
           CustomerName = c.Name,
           CASE WHEN i.PaidOn IS NULL THEN 0 ELSE 1 END AS IsPaid
    FROM dbo.Invoice i
    JOIN dbo.Customer c ON c.CustomerId = i.CustomerId
    WHERE i.CustomerId = @CustomerId
      AND (@BranchId IS NULL OR i.BranchId = @BranchId)
      AND (@From IS NULL OR i.InvoiceDate >= @From)
      AND i.Status = @Status;

    SET @Count = @@ROWCOUNT;
END
GO
