-- Order API v3 deployment (Sara Ahmed, CHG-2210)
ALTER TABLE inventory.Reservations ADD WarehouseId INT NULL;
GO
UPDATE inventory.Reservations SET WarehouseId = 1 WHERE WarehouseId IS NULL;
GO
-- Default channel for orders created before channel tracking
UPDATE sales.Orders SET Channel = 'web';
GO
ALTER TABLE sales.Orders DROP COLUMN LegacyRef;
GO
