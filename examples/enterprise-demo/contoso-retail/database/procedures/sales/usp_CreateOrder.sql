CREATE OR ALTER PROCEDURE sales.usp_CreateOrder
    @CustomerId  INT,
    @OrderNumber VARCHAR(20),
    @Channel     VARCHAR(10) = NULL,
    @OrderId     INT OUTPUT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF NOT EXISTS (SELECT 1 FROM sales.Customers WHERE CustomerId = @CustomerId)
        THROW 50010, N'Unknown customer.', 1;

    INSERT INTO sales.Orders (OrderNumber, CustomerId, Channel)
    VALUES (@OrderNumber, @CustomerId, @Channel);

    SET @OrderId = SCOPE_IDENTITY();
END
GO
