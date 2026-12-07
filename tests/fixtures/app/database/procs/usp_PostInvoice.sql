CREATE OR ALTER PROCEDURE dbo.usp_PostInvoice
    @InvoiceId INT,
    @UserId    INT
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE dbo.Invoice SET Status = 'P' WHERE InvoiceId = @InvoiceId;
    INSERT INTO dbo.InvoicePosting (InvoiceId, PostedBy, PostedAt) VALUES (@InvoiceId, @UserId, SYSUTCDATETIME());
END
GO
