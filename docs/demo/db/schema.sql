CREATE TABLE dbo.Invoice (
    InvoiceId   INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    InvoiceNo   VARCHAR(30)   NOT NULL,
    CustomerId  INT           NOT NULL,
    InvoiceDate DATE          NOT NULL,
    Status      CHAR(1)       NOT NULL,
    Total       DECIMAL(18,2) NOT NULL
);
GO
