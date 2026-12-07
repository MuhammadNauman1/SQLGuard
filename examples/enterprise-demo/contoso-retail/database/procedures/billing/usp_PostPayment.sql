CREATE OR ALTER PROCEDURE billing.usp_PostPayment
    @InvoiceId INT,
    @Amount    DECIMAL(18,2),
    @Method    VARCHAR(10),
    @Reference VARCHAR(50) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRANSACTION;
        INSERT INTO billing.Payments (InvoiceId, Amount, PaidAt, Method, Reference)
        VALUES (@InvoiceId, @Amount, SYSUTCDATETIME(), @Method, @Reference);

        UPDATE billing.Invoices
        SET Status = 'P'
        WHERE InvoiceId = @InvoiceId
          AND Amount + TaxAmount <= (SELECT SUM(Amount) FROM billing.Payments WHERE InvoiceId = @InvoiceId);
    COMMIT TRANSACTION;
END
GO
