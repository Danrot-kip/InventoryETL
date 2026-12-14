
import os
import pyodbc
from dotenv import load_dotenv

load_dotenv()

DB_SERVER = os.getenv("DB_SERVER")
DB_DRIVER = os.getenv("DB_DRIVER")
DB_TRUST_CERTIFICATE = os.getenv(
    "DB_TRUST_CERTIFICATE", "yes"
)

BATCH_ID = "c18a8bed-f796-40a4-9df1-53f936646232"
EXPECTED_RECORDS = 33801


def get_dwh_connection():
    connection_string = (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER};"
        "DATABASE=fdim_DWH;"
        "Trusted_Connection=yes;"
        f"TrustServerCertificate={DB_TRUST_CERTIFICATE};"
    )
    return pyodbc.connect(connection_string)


def main():

    connection = None

    try:
        print("=" * 60)
        print("FACT INVENTORY MOVEMENTS LOAD")
        print("=" * 60)

        connection = get_dwh_connection()
        cursor = connection.cursor()

        # Disable autocommit so the load is transactional.
        connection.autocommit = False

        print("Connected to DWH.")

        # Check staging record count.
        cursor.execute("""
            SELECT COUNT(*)
            FROM fdim_Staging.dbo.stg_InventoryMovementReport
            WHERE BatchID = ?
        """, BATCH_ID)

        staging_count = cursor.fetchone()[0]

        print(f"Staging records: {staging_count}")

        if staging_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Expected {EXPECTED_RECORDS} records, "
                f"found {staging_count}."
            )

        # Prevent reloading records already in the fact table.
        cursor.execute("""
            SELECT COUNT(*)
            FROM dwh.FactInventoryMovements F
            INNER JOIN fdim_Staging.dbo.stg_InventoryMovementReport S
                ON F.StagingID = S.StagingID
            WHERE S.BatchID = ?
        """, BATCH_ID)

        existing_count = cursor.fetchone()[0]

        if existing_count > 0:
            raise ValueError(
                f"{existing_count} records from this batch "
                "already exist in the fact table. Load cancelled."
            )

        # Verify all dimension and product mapping lookups.
        cursor.execute("""
            SELECT COUNT(*)
            FROM fdim_Staging.dbo.stg_InventoryMovementReport S

            LEFT JOIN dwh.DimDate D
                ON D.FullDate = CAST(S.workDate AS DATE)

            LEFT JOIN dwh.DimMovementType MT
                ON MT.MovementTypeID = S.movementTypeId

            LEFT JOIN dwh.DimProduct P
                ON P.ProductID = S.productId

            LEFT JOIN dwh.DimWarehouse W
                ON W.WarehouseName = S.warehouse

            LEFT JOIN dwh.DimWarehouse DW
                ON DW.WarehouseName = S.destinationWarehouse

            LEFT JOIN dwh.NameMapping NM
                ON NM.EntityType = 'PRODUCT_MASTER'
                AND NM.SourceValue = S.productMaster
                AND NM.IsActive = 1

            WHERE S.BatchID = ?
              AND (
                    D.DateKey IS NULL
                 OR MT.MovementTypeKey IS NULL
                 OR P.ProductKey IS NULL
                 OR W.WarehouseKey IS NULL
                 OR (
                      NULLIF(S.destinationWarehouse, '') IS NOT NULL
                      AND DW.WarehouseKey IS NULL
                    )
                 OR NM.MappingID IS NULL
              )
        """, BATCH_ID)

        unmatched_count = cursor.fetchone()[0]

        if unmatched_count > 0:
            raise ValueError(
                f"{unmatched_count} records have missing "
                "dimension or product mapping lookups."
            )

        print("All dimension lookups verified.")

        # Insert fact records.
        insert_sql = """
        INSERT INTO dwh.FactInventoryMovements
        (
            DateKey,
            MovementTypeKey,
            ProductKey,
            WarehouseKey,
            DestinationWarehouseKey,
            StagingID,

            consecutive,
            workDate,
            remission,
            purchaseOrder,
            entryNumber,
            movementTypeId,
            movementType,
            productMaster,
            StandardProductMaster,
            productId,
            productDetail,
            variety,
            color,
            colorGroup,
            grade,
            gradeMaster,
            packages,
            stemsPerBunch,
            totalStems,
            farm,
            postharvest,
            warehouse,
            cause,
            [type],
            movementDate,
            [hour],
            cutType,
            brand,
            location,
            isCertFV,
            isCertRAC,
            [order],
            item,
            recipeId,
            client,
            [status],
            [line],
            materialType,
            packageType,
            serial,
            thirdPartyId,
            [user],
            destinationWarehouse,
            transportType,
            createdAt,

            BatchID,
            LoadDate,
            SourceSystem
        )
        SELECT
            D.DateKey,
            MT.MovementTypeKey,
            P.ProductKey,
            W.WarehouseKey,
            DW.WarehouseKey,
            S.StagingID,

            S.consecutive,
            S.workDate,
            S.remission,
            S.purchaseOrder,
            S.entryNumber,
            S.movementTypeId,
            S.movementType,
            S.productMaster,
            NM.StandardValue,
            S.productId,
            S.productDetail,
            S.variety,
            S.color,
            S.colorGroup,
            S.grade,
            S.gradeMaster,
            S.packages,
            S.stemsPerBunch,
            S.totalStems,
            S.farm,
            S.postharvest,
            S.warehouse,
            S.cause,
            S.[type],
            S.movementDate,
            S.[hour],
            S.cutType,
            S.brand,
            S.location,
            S.isCertFV,
            S.isCertRAC,
            S.[order],
            S.item,
            S.recipeId,
            S.client,
            S.[status],
            S.[line],
            S.materialType,
            S.packageType,
            S.serial,
            S.thirdPartyId,
            S.[user],
            S.destinationWarehouse,
            S.transportType,
            S.createdAt,

            S.BatchID,
            S.LoadDate,
            S.SourceSystem

        FROM fdim_Staging.dbo.stg_InventoryMovementReport S

        INNER JOIN dwh.DimDate D
            ON D.FullDate = CAST(S.workDate AS DATE)

        INNER JOIN dwh.DimMovementType MT
            ON MT.MovementTypeID = S.movementTypeId

        INNER JOIN dwh.DimProduct P
            ON P.ProductID = S.productId

        INNER JOIN dwh.DimWarehouse W
            ON W.WarehouseName = S.warehouse

        LEFT JOIN dwh.DimWarehouse DW
            ON DW.WarehouseName = S.destinationWarehouse

        INNER JOIN dwh.NameMapping NM
            ON NM.EntityType = 'PRODUCT_MASTER'
            AND NM.SourceValue = S.productMaster
            AND NM.IsActive = 1

        WHERE S.BatchID = ?
        """

        print("Loading fact records...")

        cursor.execute(insert_sql, BATCH_ID)

        inserted_count = cursor.rowcount

        if inserted_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Expected {EXPECTED_RECORDS} inserted records, "
                f"but SQL Server reported {inserted_count}."
            )

        # Verify records within the transaction.
        cursor.execute("""
            SELECT COUNT(*)
            FROM dwh.FactInventoryMovements
            WHERE BatchID = ?
        """, BATCH_ID)

        fact_count = cursor.fetchone()[0]

        if fact_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Fact verification failed: {fact_count} records."
            )

        connection.commit()

        print("\nFACT LOAD SUCCESSFUL")
        print(f"Batch ID: {BATCH_ID}")
        print(f"Records inserted: {inserted_count}")
        print(f"Records verified: {fact_count}")

    except Exception as error:

        if connection is not None:
            connection.rollback()

        print("\nFACT LOAD FAILED")
        print(f"Error: {error}")
        print("Transaction rolled back.")

    finally:

        if connection is not None:
            connection.close()


if __name__ == "__main__":
    main()
