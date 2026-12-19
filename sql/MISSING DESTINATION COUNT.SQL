USE fdim_DWH;
GO

DECLARE @BatchID UNIQUEIDENTIFIER =
'f8bb0072-c7f8-4d16-8380-2b5b0f4ae3b6';

SELECT
    COUNT(*) AS TotalRecords,

    SUM(CASE WHEN s.movementDate IS NULL
        THEN 1 ELSE 0 END) AS MissingMovementDate,

    SUM(CASE WHEN d.DateKey IS NULL
        THEN 1 ELSE 0 END) AS MissingDateDimension,

    SUM(CASE WHEN mt.MovementTypeKey IS NULL
        THEN 1 ELSE 0 END) AS MissingMovementType,

    SUM(CASE WHEN p.ProductKey IS NULL
        THEN 1 ELSE 0 END) AS MissingProduct,

    SUM(CASE WHEN w.WarehouseKey IS NULL
        THEN 1 ELSE 0 END) AS MissingWarehouse,

    SUM(CASE
        WHEN NULLIF(LTRIM(RTRIM(s.destinationWarehouse)), '') IS NOT NULL
         AND dw.WarehouseKey IS NULL
        THEN 1 ELSE 0
    END) AS MissingDestinationWarehouse

FROM fdim_Staging.dbo.stg_InventoryMovementReport s

LEFT JOIN dwh.DimDate d
    ON d.FullDate = CAST(s.movementDate AS DATE)

LEFT JOIN dwh.DimMovementType mt
    ON mt.MovementTypeID = s.movementTypeId

LEFT JOIN dwh.DimProduct p
    ON p.ProductID = s.productId

LEFT JOIN dwh.DimWarehouse w
    ON w.WarehouseName = s.warehouse

LEFT JOIN dwh.DimWarehouse dw
    ON dw.WarehouseName = s.destinationWarehouse

WHERE s.BatchID = @BatchID;