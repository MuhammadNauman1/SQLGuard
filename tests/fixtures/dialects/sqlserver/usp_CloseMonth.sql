-- Realistic T-SQL month-end procedure: transaction, TRY/CATCH, temp tables, dynamic SQL.
SET ANSI_NULLS ON
GO
SET QUOTED_IDENTIFIER ON
GO
CREATE OR ALTER PROCEDURE [dbo].[usp_CloseMonth]
    @Period     CHAR(6),
    @CompanyId  INT,
    @TableName  SYSNAME,
    @UserId     INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @sql NVARCHAR(MAX);
    DECLARE @Lines TABLE (LineId INT PRIMARY KEY, Amount DECIMAL(18,2));
    CREATE TABLE #Totals (AccountId INT, Amount DECIMAL(18,2));

    BEGIN TRY
        BEGIN TRANSACTION;

        INSERT INTO #Totals (AccountId, Amount)
        SELECT j.AccountId, SUM(j.Amount)
        FROM dbo.JournalLine j WITH (NOLOCK) -- expect: MEDIUM nolock-hint
        WHERE j.Period = @Period AND j.CompanyId = @CompanyId
        GROUP BY j.AccountId;

        UPDATE b
        SET b.ClosingBalance = b.OpeningBalance + t.Amount,
            b.ClosedBy = @UserId,
            b.Status = CASE WHEN t.Amount = 0 THEN 'Z' ELSE 'C' END
        FROM dbo.AccountBalance b
        INNER JOIN #Totals t ON t.AccountId = b.AccountId
        WHERE b.Period = @Period;

        DELETE FROM #Totals; -- expect: LOW unbounded-delete
        DELETE FROM @Lines; -- expect: LOW unbounded-delete

        -- DELETE FROM dbo.JournalLine   (commented out: must not be reported)
        /* DROP TABLE dbo.AccountBalance; */

        SET @sql = N'UPDATE dbo.' + QUOTENAME(@TableName) + N' SET Locked = 1 WHERE Period = @p'; -- expect: LOW dynamic-sql-concatenation
        EXEC sp_executesql @sql, N'@p CHAR(6)', @p = @Period;

        SET @sql = N'DELETE FROM dbo.Staging WHERE Period = ''' + @Period + ''''; -- expect: HIGH dynamic-sql-concatenation
        EXEC (@sql);

        IF EXISTS (SELECT * FROM dbo.AccountBalance WHERE Period = @Period AND Status IS NULL)
            THROW 50001, N'Unclosed accounts remain', 1;

        UPDATE dbo.PeriodLock SET IsLocked = 1; -- expect: HIGH missing-where-update

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END
GO
