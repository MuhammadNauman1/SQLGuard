CREATE OR ALTER PROCEDURE dbo.usp_MonthEnd
    @Period CHAR(6)
AS
BEGIN
    SET NOCOUNT ON;
    -- EXEC dbo.usp_GetInvoices 1  (old call, commented out)
    EXEC dbo.usp_GetInvoices @CustomerId = 0, @Status = 'P';
    EXEC dbo.usp_PostInvoice 1, 2;
    UPDATE i SET i.Closed = 1 FROM dbo.Invoice i WHERE i.Period = @Period;
END
GO
