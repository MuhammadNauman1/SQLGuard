CREATE TABLE dbo.Customer (
    CustomerId INT IDENTITY(1,1) NOT NULL,
    Name       NVARCHAR(200) NOT NULL,
    CONSTRAINT PK_Customer PRIMARY KEY CLUSTERED (CustomerId)
);
GO
CREATE TABLE dbo.Invoice (
    InvoiceId   INT IDENTITY(1,1) NOT NULL,
    InvoiceNo   VARCHAR(30)   NOT NULL,
    CustomerId  INT           NOT NULL,
    Total       DECIMAL(18,2) NOT NULL CONSTRAINT DF_Invoice_Total DEFAULT (0),
    Notes       NVARCHAR(500) NULL,
    LegacyCode  VARCHAR(20)   NULL,
    CONSTRAINT PK_Invoice PRIMARY KEY CLUSTERED (InvoiceId),
    CONSTRAINT FK_Invoice_Customer FOREIGN KEY (CustomerId) REFERENCES dbo.Customer (CustomerId)
);
GO
CREATE NONCLUSTERED INDEX IX_Invoice_Customer ON dbo.Invoice (CustomerId) INCLUDE (Total);
GO
CREATE OR ALTER PROCEDURE dbo.usp_GetInvoiceTotals
    @CustomerId INT
AS
BEGIN
    SET NOCOUNT ON;
    SELECT InvoiceId, Total FROM dbo.Invoice WHERE CustomerId = @CustomerId;
END
GO
