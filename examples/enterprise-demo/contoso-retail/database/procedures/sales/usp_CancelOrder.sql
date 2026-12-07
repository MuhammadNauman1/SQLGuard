CREATE OR ALTER PROCEDURE sales.usp_CancelOrder
    @OrderId INT,
    @Reason  NVARCHAR(200)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRANSACTION;
        UPDATE sales.Orders SET Status = 'X' WHERE OrderId = @OrderId AND Status <> 'X';
        EXEC inventory.usp_ReleaseStock @OrderId = @OrderId;
    COMMIT TRANSACTION;
END
GO
