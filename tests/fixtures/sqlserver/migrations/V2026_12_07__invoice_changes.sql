-- Release 2026.12: invoice source tracking and cleanup
ALTER TABLE dbo.Invoice ADD SourceSystem VARCHAR(20) NULL;
GO
ALTER TABLE dbo.Invoice ADD Region NVARCHAR(10) NOT NULL;
GO
ALTER TABLE dbo.Invoice ALTER COLUMN Notes NVARCHAR(200) NULL;
GO
EXEC sp_rename 'dbo.Invoice.InvoiceNo', 'InvoiceNumber', 'COLUMN';
GO
ALTER TABLE dbo.Invoice ADD CONSTRAINT UQ_Invoice_Number UNIQUE (InvoiceNumber);
GO
DROP INDEX IX_Invoice_Customer ON dbo.Invoice;
GO
CREATE NONCLUSTERED INDEX IX_Invoice_Customer_Source ON dbo.Invoice (CustomerId, SourceSystem) WITH (ONLINE = ON);
GO
UPDATE dbo.Invoice SET SourceSystem = 'ERP' WHERE SourceSystem IS NULL;
GO
ALTER TABLE dbo.Invoice DROP COLUMN LegacyCode;
GO
CREATE OR ALTER PROCEDURE dbo.usp_GetInvoiceTotals
    @CustomerId INT,
    @SourceSystem VARCHAR(20)
AS
BEGIN
    SET NOCOUNT ON;
    SELECT InvoiceId, Total AS Amount FROM dbo.Invoice WHERE CustomerId = @CustomerId AND SourceSystem = @SourceSystem;
END
GO
