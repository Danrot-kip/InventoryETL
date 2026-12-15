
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

BATCH_ID = "6bcb08c9-76d3-4f18-965b-512c7f15bffe"
EXPECTED_RECORDS = 31473

STAGING_TABLE = "fdim_Staging.dbo.Stg_InitialInventory"
FACT_TABLE = "dwh.FactInitialInventory"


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
# LOAD FACT INITIAL INVENTORY
# --------------------------------------------------

def load_fact_initial_inventory():

    batch_uuid = UUID(BATCH_ID)

    print("\nINITIAL INVENTORY FACT LOAD")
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

                SUM(CASE WHEN dd.DateKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingDates,

                SUM(CASE WHEN dp.ProductKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingProducts,

                SUM(CASE WHEN dw.WarehouseKey IS NULL
                    THEN 1 ELSE 0 END) AS MissingWarehouses

            FROM {STAGING_TABLE} s

            LEFT JOIN dwh.DimDate dd
                ON dd.FullDate = CAST(s.closeDate AS DATE)

            LEFT JOIN dwh.DimProduct dp
                ON dp.ProductID = s.productId

            LEFT JOIN dwh.DimWarehouse dw
                ON dw.WarehouseKey =
                    CASE s.warehouseId
                        WHEN 512 THEN 1
                        WHEN 128 THEN 2
                        WHEN 8 THEN 6
                        WHEN 39 THEN 8
                    END

            WHERE s.BatchID = ?
            """,
            str(batch_uuid)
        )

        validation = cursor.fetchone()

        missing_dates = validation[1] or 0
        missing_products = validation[2] or 0
        missing_warehouses = validation[3] or 0

        print("\nDIMENSION VALIDATION")
        print(f"Missing dates: {missing_dates}")
        print(f"Missing products: {missing_products}")
        print(f"Missing warehouses: {missing_warehouses}")

        if missing_dates or missing_products or missing_warehouses:
            raise ValueError(
                "Dimension validation failed. "
                "Resolve missing dimension mappings before loading."
            )

        print("Dimension validation: PASSED")

        # ------------------------------------------
        # 4. INSERT INTO FACT TABLE
        # ------------------------------------------

        print("\nInserting records into FactInitialInventory...")

        insert_sql = f"""
        INSERT INTO {FACT_TABLE}
        (
            DateKey,
            ProductKey,
            WarehouseKey,
            StagingID,
            BatchID,
            RequestDate,
            LoadDate,
            SourceSystem,

            closeDate,
            postharvesId,
            postharvest,
            warehouseId,
            warehouse,
            empresa,
            firstEntryDate,
            entryHour,
            yearWeek,
            week,
            serial,
            productId,
            product,
            varietyId,
            variety,
            colorGroupId,
            colorGroup,
            colorId,
            color,
            gradeId,
            grade,
            gradeMasterId,
            gradeMaster,
            cutTypeId,
            cutType,
            stemsPerBunch,
            bunchesBalance,
            stemsBalance,
            totalStems,
            productMaster,
            brand,
            groupBrand,
            farm,
            packageType,
            [order],
            item,
            recipeId,
            client,
            location,
            dispatched,
            deleted,
            destinationWarehouse,
            gradeQualityId,
            gradeQuality,
            labelPostharvest,
            tunnelEntryDate,
            lastMovementType,
            masterCompany,
            StandardProductMaster
        )

        SELECT
            dd.DateKey,
            dp.ProductKey,
            dw.WarehouseKey,
            s.StagingID,
            s.BatchID,
            s.RequestDate,
            s.LoadDate,
            s.SourceSystem,

            s.closeDate,
            s.postharvesId,
            s.postharvest,
            s.warehouseId,
            s.warehouse,
            s.empresa,
            s.firstEntryDate,
            s.entryHour,
            s.yearWeek,
            s.week,
            s.serial,
            s.productId,
            s.product,
            s.varietyId,
            s.variety,
            s.colorGroupId,
            s.colorGroup,
            s.colorId,
            s.color,
            s.gradeId,
            s.grade,
            s.gradeMasterId,
            s.gradeMaster,
            s.cutTypeId,
            s.cutType,
            s.stemsPerBunch,
            s.bunchesBalance,
            s.stemsBalance,
            s.totalStems,
            s.productMaster,
            s.brand,
            s.groupBrand,
            s.farm,
            s.packageType,
            s.[order],
            s.item,
            s.recipeId,
            s.client,
            s.location,
            s.dispatched,
            s.deleted,
            s.destinationWarehouse,
            s.gradeQualityId,
            s.gradeQuality,
            s.labelPostharvest,
            s.tunnelEntryDate,
            s.lastMovementType,
            s.masterCompany,

            COALESCE(nm.StandardValue, s.productMaster)

        FROM {STAGING_TABLE} s

        INNER JOIN dwh.DimDate dd
            ON dd.FullDate = CAST(s.closeDate AS DATE)

        INNER JOIN dwh.DimProduct dp
            ON dp.ProductID = s.productId

        INNER JOIN dwh.DimWarehouse dw
            ON dw.WarehouseKey =
                CASE s.warehouseId
                    WHEN 512 THEN 1
                    WHEN 128 THEN 2
                    WHEN 8 THEN 6
                    WHEN 39 THEN 8
                END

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
            SELECT COUNT(*)
            FROM {FACT_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_uuid)
        )

        fact_count = cursor.fetchone()[0]

        print(f"\nFact records inserted: {fact_count:,}")

        if fact_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Fact count mismatch. Expected "
                f"{EXPECTED_RECORDS:,}, found {fact_count:,}."
            )

        # Verify unique staging records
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

        total_records, unique_records = cursor.fetchone()

        if total_records != unique_records:
            raise ValueError(
                "StagingID uniqueness validation failed."
            )

        # ------------------------------------------
        # 6. COMMIT
        # ------------------------------------------

        conn.commit()

        print("\n" + "=" * 55)
        print("INITIAL INVENTORY FACT LOAD SUCCESSFUL")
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
    load_fact_initial_inventory()
