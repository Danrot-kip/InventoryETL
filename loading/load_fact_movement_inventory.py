import os
import sys
import pyodbc
from uuid import UUID
from pathlib import Path
from dotenv import load_dotenv


# --------------------------------------------------
# PROJECT CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

SERVER = os.getenv("DB_SERVER")
DRIVER = os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server")
TRUST_CERTIFICATE = os.getenv("DB_TRUST_CERTIFICATE", "yes")

DATABASE = "fdim_DWH"

BATCH_ID = "f8bb0072-c7f8-4d16-8380-2b5b0f4ae3b6"
EXPECTED_RECORDS = 85157

STAGING_TABLE = "fdim_Staging.dbo.stg_InventoryMovementReport"
FACT_TABLE = "dwh.FactInventoryMovements"


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_connection():
    if not SERVER:
        raise ValueError("DB_SERVER is missing from .env")

    connection_string = (
        f"DRIVER={{{DRIVER}}};"
        f"SERVER={SERVER};"
        f"DATABASE={DATABASE};"
        "Trusted_Connection=yes;"
        f"TrustServerCertificate={TRUST_CERTIFICATE};"
    )

    return pyodbc.connect(connection_string, autocommit=False)


# --------------------------------------------------
# LOAD FACT MOVEMENT INVENTORY
# --------------------------------------------------

def load_fact_movement_inventory():
    batch_uuid = UUID(BATCH_ID)

    print("\nMOVEMENT INVENTORY FACT LOAD")
    print("-" * 55)
    print(f"Batch ID: {BATCH_ID}")
    print(f"Expected records: {EXPECTED_RECORDS:,}")

    conn = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # ------------------------------------------
        # 1. CHECK STAGING RECORD COUNT
        # ------------------------------------------

        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {STAGING_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_uuid)
        )

        staging_count = cursor.fetchone()[0]
        print(f"\nStaging records: {staging_count:,}")

        if staging_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Staging count mismatch. "
                f"Expected {EXPECTED_RECORDS:,}, "
                f"found {staging_count:,}."
            )

        # ------------------------------------------
        # 2. PREVENT DUPLICATE FACT LOADING
        # ------------------------------------------

        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {FACT_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_uuid)
        )

        existing_batch_records = cursor.fetchone()[0]

        if existing_batch_records > 0:
            raise ValueError(
                f"Batch already exists in fact table: "
                f"{existing_batch_records:,} records."
            )

        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {STAGING_TABLE} s
            INNER JOIN {FACT_TABLE} f
                ON f.StagingID = s.StagingID
            WHERE s.BatchID = ?
            """,
            str(batch_uuid)
        )

        existing_staging_records = cursor.fetchone()[0]

        if existing_staging_records > 0:
            raise ValueError(
                f"{existing_staging_records:,} staging records "
                f"have already been loaded into the fact table."
            )

        print("Duplicate check: PASSED")

        # ------------------------------------------
        # 3. VALIDATE DIMENSION MAPPINGS
        # ------------------------------------------

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS TotalRecords,

                SUM(CASE WHEN s.movementDate IS NULL
                    THEN 1 ELSE 0 END) AS MissingMovementDates,

                SUM(CASE WHEN dd.DateKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingDates,

                SUM(CASE WHEN mt.MovementTypeKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingMovementTypes,

                SUM(CASE WHEN dp.ProductKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingProducts,

                SUM(CASE WHEN dw.WarehouseKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingWarehouses,

                SUM(CASE
                    WHEN NULLIF(
                        LTRIM(RTRIM(s.destinationWarehouse)), ''
                    ) IS NOT NULL
                     AND ddw.WarehouseKey IS NULL
                    THEN 1 ELSE 0
                END) AS MissingDestinationWarehouses

            FROM {STAGING_TABLE} s

            LEFT JOIN dwh.DimDate dd
                ON dd.FullDate = CAST(s.movementDate AS DATE)

            LEFT JOIN dwh.DimMovementType mt
                ON mt.MovementTypeID = s.movementTypeId

            LEFT JOIN dwh.DimProduct dp
                ON dp.ProductID = s.productId

            LEFT JOIN dwh.DimWarehouse dw
                ON dw.WarehouseName = s.warehouse

            LEFT JOIN dwh.DimWarehouse ddw
                ON ddw.WarehouseName = s.destinationWarehouse

            WHERE s.BatchID = ?
            """,
            str(batch_uuid)
        )

        validation = cursor.fetchone()

        total_records = validation[0] or 0
        missing_movement_dates = validation[1] or 0
        missing_dates = validation[2] or 0
        missing_movement_types = validation[3] or 0
        missing_products = validation[4] or 0
        missing_warehouses = validation[5] or 0
        missing_destination_warehouses = validation[6] or 0

        print("\nDIMENSION VALIDATION")
        print(f"Total records: {total_records:,}")
        print(f"Missing movement dates: {missing_movement_dates}")
        print(f"Missing date dimension: {missing_dates}")
        print(f"Missing movement types: {missing_movement_types}")
        print(f"Missing products: {missing_products}")
        print(f"Missing source warehouses: {missing_warehouses}")
        print(
            "Missing nonblank destination warehouses: "
            f"{missing_destination_warehouses}"
        )

        if total_records != EXPECTED_RECORDS:
            raise ValueError(
                f"Validation total mismatch. Expected "
                f"{EXPECTED_RECORDS:,}, found {total_records:,}."
            )

        if any((
            missing_movement_dates,
            missing_dates,
            missing_movement_types,
            missing_products,
            missing_warehouses,
            missing_destination_warehouses
        )):
            raise ValueError(
                "Dimension validation failed. "
                "Resolve missing mappings before loading."
            )

        print("Dimension validation: PASSED")

        # ------------------------------------------
        # 4. INSERT INTO FACT TABLE
        # ------------------------------------------

        print(
            "\nInserting records into FactInventoryMovements..."
        )

        insert_sql = f"""
        INSERT INTO {FACT_TABLE}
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
            hour,
            cutType,
            brand,
            location,
            isCertFV,
            isCertRAC,
            [order],
            item,
            recipeId,
            client,
            status,
            line,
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
            dd.DateKey,
            mt.MovementTypeKey,
            dp.ProductKey,
            dw.WarehouseKey,
            ddw.WarehouseKey,
            s.StagingID,

            s.consecutive,
            s.workDate,
            s.remission,
            s.purchaseOrder,
            s.entryNumber,
            s.movementTypeId,
            s.movementType,
            s.productMaster,
            COALESCE(nm.StandardValue, s.productMaster),
            s.productId,
            s.productDetail,
            s.variety,
            s.color,
            s.colorGroup,
            s.grade,
            s.gradeMaster,
            s.packages,
            s.stemsPerBunch,
            s.totalStems,
            s.farm,
            s.postharvest,
            s.warehouse,
            s.cause,
            s.[type],
            s.movementDate,
            s.hour,
            s.cutType,
            s.brand,
            s.location,
            s.isCertFV,
            s.isCertRAC,
            s.[order],
            s.item,
            s.recipeId,
            s.client,
            s.status,
            s.line,
            s.materialType,
            s.packageType,
            s.serial,
            s.thirdPartyId,
            s.[user],
            s.destinationWarehouse,
            s.transportType,
            s.createdAt,

            s.BatchID,
            s.LoadDate,
            s.SourceSystem

        FROM {STAGING_TABLE} s

        INNER JOIN dwh.DimDate dd
            ON dd.FullDate = CAST(s.movementDate AS DATE)

        INNER JOIN dwh.DimMovementType mt
            ON mt.MovementTypeID = s.movementTypeId

        INNER JOIN dwh.DimProduct dp
            ON dp.ProductID = s.productId

        INNER JOIN dwh.DimWarehouse dw
            ON dw.WarehouseName = s.warehouse

        LEFT JOIN dwh.DimWarehouse ddw
            ON ddw.WarehouseName = s.destinationWarehouse

        OUTER APPLY
        (
            SELECT TOP 1
                n.StandardValue
            FROM dwh.NameMapping n
            WHERE n.EntityType = 'PRODUCT_MASTER'
              AND n.SourceValue = s.productMaster
              AND n.IsActive = 1
            ORDER BY n.MappingID DESC
        ) nm

        WHERE s.BatchID = ?
        """

        cursor.execute(insert_sql, str(batch_uuid))

        # ------------------------------------------
        # 5. VERIFY INSERTED RECORDS
        # ------------------------------------------

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS TotalRecords,
                COUNT(DISTINCT StagingID) AS UniqueStagingRecords
            FROM {FACT_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_uuid)
        )

        fact_count, unique_records = cursor.fetchone()

        print(f"\nFact records inserted: {fact_count:,}")
        print(f"Unique staging records: {unique_records:,}")

        if fact_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Fact count mismatch. Expected "
                f"{EXPECTED_RECORDS:,}, found {fact_count:,}."
            )

        if fact_count != unique_records:
            raise ValueError(
                "StagingID uniqueness validation failed."
            )

        # ------------------------------------------
        # 6. COMMIT
        # ------------------------------------------

        conn.commit()

        print("\n" + "=" * 55)
        print("MOVEMENT INVENTORY FACT LOAD SUCCESSFUL")
        print("=" * 55)
        print(f"Batch ID: {BATCH_ID}")
        print(f"Records loaded: {fact_count:,}")
        print(f"Unique staging records: {unique_records:,}")
        print("Transaction committed successfully.")

    except Exception as error:
        if conn:
            conn.rollback()

        print("\nFACT LOAD FAILED")
        print(f"Error: {error}")
        print("Transaction rolled back.")
        raise

    finally:
        if conn:
            conn.close()


# --------------------------------------------------
# MAIN
# --------------------------------------------------

if __name__ == "__main__":
    load_fact_movement_inventory()
