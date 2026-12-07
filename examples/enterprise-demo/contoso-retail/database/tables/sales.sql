-- sales: customers, orders and order lines
CREATE TABLE sales.Customers (
    CustomerId   INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Customers PRIMARY KEY,
    CustomerKey  UNIQUEIDENTIFIER  NOT NULL CONSTRAINT DF_Customers_Key DEFAULT (NEWID()),
    Name         NVARCHAR(200)     NOT NULL,
    Email        VARCHAR(320)      NULL,
    CreatedAt    DATETIME2(3)      NOT NULL CONSTRAINT DF_Customers_CreatedAt DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT UQ_Customers_Key UNIQUE (CustomerKey)
);
GO
CREATE TABLE sales.Orders (
    OrderId      INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Orders PRIMARY KEY,
    OrderNumber  VARCHAR(20)       NOT NULL,
    CustomerId   INT               NOT NULL,
    OrderDate    DATETIME2(3)      NOT NULL CONSTRAINT DF_Orders_OrderDate DEFAULT (SYSUTCDATETIME()),
    Status       CHAR(1)           NOT NULL CONSTRAINT DF_Orders_Status DEFAULT ('N'),
    Channel      VARCHAR(10)       NULL,
    TotalAmount  DECIMAL(18,2)     NOT NULL CONSTRAINT DF_Orders_Total DEFAULT (0),
    LegacyRef    VARCHAR(30)       NULL,
    CONSTRAINT UQ_Orders_Number UNIQUE (OrderNumber),
    CONSTRAINT FK_Orders_Customers FOREIGN KEY (CustomerId) REFERENCES sales.Customers (CustomerId)
);
GO
CREATE TABLE sales.OrderLines (
    OrderLineId  BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_OrderLines PRIMARY KEY,
    OrderId      INT               NOT NULL,
    Sku          VARCHAR(20)       NOT NULL,
    Quantity     INT               NOT NULL,
    UnitPrice    DECIMAL(18,2)     NOT NULL,
    CONSTRAINT FK_OrderLines_Orders FOREIGN KEY (OrderId) REFERENCES sales.Orders (OrderId),
    CONSTRAINT CK_OrderLines_Quantity CHECK (Quantity > 0)
);
GO
CREATE NONCLUSTERED INDEX IX_Orders_Customer ON sales.Orders (CustomerId, OrderDate DESC) INCLUDE (Status, TotalAmount);
GO
