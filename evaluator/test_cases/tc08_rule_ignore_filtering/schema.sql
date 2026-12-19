CREATE TABLE dbo.Orders (
    OrderId INT PRIMARY KEY,
    Total DECIMAL(10,2),
    CreatedBy NVARCHAR(50),
    ModifiedBy NVARCHAR(50)
);
CREATE TABLE dbo.__EFMigrationsHistory (MigrationId NVARCHAR(150));
