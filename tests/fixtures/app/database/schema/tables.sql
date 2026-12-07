CREATE TABLE dbo.Customer (
    CustomerId INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Customer PRIMARY KEY,
    Name       NVARCHAR(200) NOT NULL
);
GO
CREATE TABLE dbo.Invoice (
    InvoiceId   INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Invoice PRIMARY KEY,
    InvoiceNo   VARCHAR(30)   NOT NULL,
    CustomerId  INT           NOT NULL,
    InvoiceDate DATE          NOT NULL,
    DueDate     DATE          NULL,
    Status      CHAR(1)       NOT NULL,
    Total       DECIMAL(18,2) NOT NULL,
    Notes       NVARCHAR(500) NULL,
    Period      CHAR(6)       NULL,
    Closed      BIT           NOT NULL CONSTRAINT DF_Invoice_Closed DEFAULT (0),
    CONSTRAINT FK_Invoice_Customer FOREIGN KEY (CustomerId) REFERENCES dbo.Customer (CustomerId)
);
GO
CREATE TABLE dbo.InvoicePosting (
    PostingId BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    InvoiceId INT NOT NULL,
    PostedBy  INT NOT NULL,
    PostedAt  DATETIME2(3) NOT NULL,
    CONSTRAINT FK_Posting_Invoice FOREIGN KEY (InvoiceId) REFERENCES dbo.Invoice (InvoiceId)
);
GO
