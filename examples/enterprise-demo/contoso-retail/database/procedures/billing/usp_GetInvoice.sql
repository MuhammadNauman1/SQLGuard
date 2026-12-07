CREATE OR ALTER PROCEDURE billing.usp_GetInvoice
    @InvoiceId INT
AS
BEGIN
    SET NOCOUNT ON;

    SELECT i.InvoiceId, i.InvoiceNumber, i.OrderId, i.IssuedAt, i.DueDate,
           i.Amount, i.TaxAmount, i.Status, i.Notes
    FROM billing.Invoices i
    WHERE i.InvoiceId = @InvoiceId;

    SELECT p.PaymentId, p.Amount, p.PaidAt, p.Method, p.Reference
    FROM billing.Payments p
    WHERE p.InvoiceId = @InvoiceId;
END
GO
