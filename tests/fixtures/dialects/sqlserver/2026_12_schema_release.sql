-- SQL Server release script with typical risky DDL.
ALTER TABLE dbo.Invoice ADD SourceSystem VARCHAR(20) NULL;
GO
ALTER TABLE dbo.Invoice ADD Region NVARCHAR(10) NOT NULL; -- expect: MEDIUM not-null-addition
GO
ALTER TABLE dbo.Invoice ADD Amount DECIMAL(18, 2) NOT NULL CONSTRAINT DF_Invoice_Amount DEFAULT (0); -- expect: MEDIUM not-null-addition
GO
ALTER TABLE dbo.Invoice ALTER COLUMN Notes NVARCHAR(200) NULL; -- expect: MEDIUM type-alteration
GO
EXEC sp_rename 'dbo.Invoice.InvoiceNo', 'InvoiceNumber', 'COLUMN'; -- expect: MEDIUM rename
GO
CREATE NONCLUSTERED INDEX IX_Invoice_Source ON dbo.Invoice (SourceSystem); -- expect: LOW blocking-index-build
GO
CREATE NONCLUSTERED INDEX IX_Invoice_Region ON dbo.Invoice (Region) WITH (ONLINE = ON);
GO
IF OBJECT_ID('dbo.usp_OldReport') IS NOT NULL DROP PROCEDURE dbo.usp_OldReport; -- expect: MEDIUM drop-object
GO
ALTER TABLE dbo.Invoice DROP COLUMN LegacyCode; -- expect: HIGH destructive-ddl
GO
TRUNCATE TABLE dbo.ImportStaging; -- expect: HIGH destructive-ddl
GO
GRANT SELECT, UPDATE, DELETE ON dbo.Invoice TO BillingRole;
GO
