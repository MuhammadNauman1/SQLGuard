-- Open invoices at least @MinDaysOverdue days past their due date.
CREATE OR ALTER PROCEDURE billing.usp_GetOutstandingInvoices
    @MinDaysOverdue INT = 0
AS
BEGIN
    SET NOCOUNT ON;

    SELECT i.InvoiceId, i.InvoiceNumber, i.DueDate, i.Amount + i.TaxAmount AS AmountDue,
           DATEDIFF(DAY, i.DueDate, CAST(SYSUTCDATETIME() AS DATE)) AS DaysOverdue
    FROM billing.Invoices i
    WHERE i.Status = 'O'
      AND DATEDIFF(DAY, i.DueDate, CAST(SYSUTCDATETIME() AS DATE)) >= @MinDaysOverdue;
END
GO
