CREATE TABLE dbo.Orders (
    Id INT PRIMARY KEY,
    OrderDate TIMESTAMP NOT NULL
);

CREATE TABLE sales.Orders (
    Id INT PRIMARY KEY,
    TotalAmount DECIMAL(18,2) NOT NULL,
    Status VARCHAR(50) NOT NULL
);
