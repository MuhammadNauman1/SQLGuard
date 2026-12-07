CREATE OR ALTER PROCEDURE billing.usp_CreateInvoice
    @OrderId   INT,
    @DueDays   INT           = 30,
    @Notes     NVARCHAR(200) = NULL,
    @InvoiceId INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;

    INSERT INTO billing.Invoices (InvoiceNumber, OrderId, IssuedAt, DueDate, Amount, Notes)
    SELECT CONCAT('INV-', o.OrderNumber), o.OrderId, CAST(SYSUTCDATETIME() AS DATE),
           DATEADD(DAY, @DueDays, CAST(SYSUTCDATETIME() AS DATE)), o.TotalAmount, @Notes
    FROM sales.Orders o
    WHERE o.OrderId = @OrderId;

    SET @InvoiceId = SCOPE_IDENTITY();
END
GO
