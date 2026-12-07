CREATE TABLE dbo.Customer (
    CustomerId INT IDENTITY(1,1) NOT NULL,
    Name       NVARCHAR(200) NOT NULL,
    Email      VARCHAR(320) NULL,
    CONSTRAINT PK_Customer PRIMARY KEY CLUSTERED (CustomerId)
);
GO
CREATE TABLE dbo.Invoice (
    InvoiceId     INT IDENTITY(1,1) NOT NULL,
    InvoiceNumber VARCHAR(30)   NOT NULL,
    CustomerId    INT           NOT NULL,
    Total         DECIMAL(19,4) NOT NULL CONSTRAINT DF_Invoice_Total DEFAULT (0),
    Notes         NVARCHAR(500) NULL,
    CONSTRAINT PK_Invoice PRIMARY KEY CLUSTERED (InvoiceId),
    CONSTRAINT FK_Invoice_Customer FOREIGN KEY (CustomerId) REFERENCES dbo.Customer (CustomerId),
    CONSTRAINT UQ_Invoice_Number UNIQUE (InvoiceNumber)
);
GO
CREATE TABLE dbo.InvoiceAudit (
    AuditId   BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    InvoiceId INT NOT NULL,
    ChangedAt DATETIME2(3) NOT NULL DEFAULT (SYSUTCDATETIME())
);
GO
CREATE NONCLUSTERED INDEX IX_Invoice_Customer ON dbo.Invoice (CustomerId) INCLUDE (Total, Notes);
GO
CREATE OR ALTER PROCEDURE dbo.usp_GetInvoiceTotals
    @CustomerId INT,
    @IncludeVoid BIT = 0
AS
BEGIN
    SET NOCOUNT ON;
    SELECT InvoiceId, Total FROM dbo.Invoice WHERE CustomerId = @CustomerId AND (@IncludeVoid = 1 OR Total <> 0);
END
GO
