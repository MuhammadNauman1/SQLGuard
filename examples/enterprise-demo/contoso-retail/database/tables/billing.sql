-- billing: invoices and payments
CREATE TABLE billing.Invoices (
    InvoiceId     INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Invoices PRIMARY KEY,
    InvoiceNumber VARCHAR(20)   NOT NULL,
    OrderId       INT           NOT NULL,
    IssuedAt      DATE          NOT NULL,
    DueDate       DATE          NOT NULL,
    Amount        DECIMAL(18,2) NOT NULL,
    TaxAmount     DECIMAL(18,2) NOT NULL CONSTRAINT DF_Invoices_Tax DEFAULT (0),
    Status        CHAR(1)       NOT NULL CONSTRAINT DF_Invoices_Status DEFAULT ('O'),
    Notes         NVARCHAR(500) NULL,
    CONSTRAINT UQ_Invoices_Number UNIQUE (InvoiceNumber),
    CONSTRAINT FK_Invoices_Orders FOREIGN KEY (OrderId) REFERENCES sales.Orders (OrderId)
);
GO
CREATE TABLE billing.Payments (
    PaymentId     BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Payments PRIMARY KEY,
    InvoiceId     INT           NOT NULL,
    Amount        DECIMAL(18,2) NOT NULL,
    PaidAt        DATETIME2(3)  NOT NULL,
    Method        VARCHAR(10)   NOT NULL,
    Reference     VARCHAR(50)   NULL,
    CONSTRAINT FK_Payments_Invoices FOREIGN KEY (InvoiceId) REFERENCES billing.Invoices (InvoiceId)
);
GO
