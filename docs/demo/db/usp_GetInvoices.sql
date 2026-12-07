-- Current production version
CREATE OR ALTER PROCEDURE dbo.usp_GetInvoices
    @CustomerId INT,
    @From       DATE = NULL,
    @Status     CHAR(1) = 'P',
    @Count      INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SELECT i.InvoiceId, i.InvoiceNo, i.Total AS Amount, CustomerName = c.Name
    FROM dbo.Invoice i
    JOIN dbo.Customer c ON c.CustomerId = i.CustomerId
    WHERE i.CustomerId = @CustomerId
      AND (@From IS NULL OR i.InvoiceDate >= @From)
      AND i.Status = @Status;
    SET @Count = @@ROWCOUNT;
END
GO
