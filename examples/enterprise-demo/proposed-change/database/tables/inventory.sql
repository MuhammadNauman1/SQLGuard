-- inventory: warehouses, stock and reservations
CREATE TABLE inventory.Warehouses (
    WarehouseId  INT          NOT NULL CONSTRAINT PK_Warehouses PRIMARY KEY,
    Code         CHAR(4)      NOT NULL,
    Name         NVARCHAR(100) NOT NULL,
    CONSTRAINT UQ_Warehouses_Code UNIQUE (Code)
);
GO
CREATE TABLE inventory.StockItems (
    StockItemId  INT IDENTITY(1,1) NOT NULL CONSTRAINT PK_StockItems PRIMARY KEY,
    Sku          VARCHAR(20)  NOT NULL,
    WarehouseId  INT          NOT NULL,
    OnHand       INT          NOT NULL CONSTRAINT DF_StockItems_OnHand DEFAULT (0),
    Reserved     INT          NOT NULL CONSTRAINT DF_StockItems_Reserved DEFAULT (0),
    CONSTRAINT UQ_StockItems_Sku_Warehouse UNIQUE (Sku, WarehouseId),
    CONSTRAINT FK_StockItems_Warehouses FOREIGN KEY (WarehouseId) REFERENCES inventory.Warehouses (WarehouseId)
);
GO
CREATE TABLE inventory.Reservations (
    ReservationId BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_Reservations PRIMARY KEY,
    OrderId       INT          NOT NULL,
    Sku           VARCHAR(20)  NOT NULL,
    Quantity      INT          NOT NULL,
    WarehouseId   INT          NULL,
    ReservedAt    DATETIME2(3) NOT NULL CONSTRAINT DF_Reservations_ReservedAt DEFAULT (SYSUTCDATETIME()),
    ExpiresAt     DATETIME2(3) NULL
);
GO
