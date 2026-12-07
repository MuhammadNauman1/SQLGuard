-- Intentionally risky sample for scanner tests and demos
ALTER TABLE dbo.Customer ADD LegacyCode VARCHAR(20) NOT NULL;
SELECT * FROM dbo.Customer;
DROP TABLE dbo.CustomerArchive;
