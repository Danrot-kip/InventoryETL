import argparse
import os
import sys
from datetime import date
from pathlib import Path
from uuid import UUID

import pyodbc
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
STAGING_TABLE = "fdim_Staging.dbo.Stg_InitialInventory"
FACT_TABLE = "dwh.FactInitialInventory"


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


def load_fact_initial_inventory(request_date):
    conn = None

    print("\nINITIAL INVENTORY FACT LOAD")
    print("-" * 60)
    print(f"Request date: {request_date}")

    try:
        conn = get_connection()
        cursor = conn.cursor()

        # 1. Identify exactly one staging batch for this request date.
        cursor.execute(
            f"""
            SELECT
                BatchID,
                COUNT(*) AS RecordCount
            FROM {STAGING_TABLE}
            WHERE RequestDate = ?
            GROUP BY BatchID
            ORDER BY BatchID
            """,
            request_date,
        )
        batches = cursor.fetchall()

        if not batches:
            raise ValueError(
                f"No staging batch found for RequestDate {request_date}."
            )

        if len(batches) > 1:
            batch_details = "; ".join(
                f"{row.BatchID} ({row.RecordCount:,} records)"
                for row in batches
            )
            raise ValueError(
                "More than one staging batch exists for this request date. "
                "No batch was loaded. Batches: " + batch_details
            )

        batch_id = UUID(str(batches[0].BatchID))
        expected_records = int(batches[0].RecordCount)

        print(f"Batch ID: {batch_id}")
        print(f"Expected staging records: {expected_records:,}")

        # 2. Confirm staging count.
        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {STAGING_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_id),
        )
        staging_count = cursor.fetchone()[0]
        print(f"Staging records: {staging_count:,}")

        if staging_count != expected_records:
            raise ValueError(
                f"Staging count mismatch: expected {expected_records:,}, "
                f"found {staging_count:,}."
            )

        # 3. Prevent loading the same batch or staging rows twice.
        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {FACT_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_id),
        )
        existing_batch_records = cursor.fetchone()[0]

        if existing_batch_records:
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
            str(batch_id),
        )
        existing_staging_records = cursor.fetchone()[0]

        if existing_staging_records:
            raise ValueError(
                f"{existing_staging_records:,} staging rows have already "
                "been loaded into the fact table."
            )

        print("Duplicate check: PASSED")

        # 4. Validate date, product and warehouse dimension mappings.
        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS TotalRecords,
                SUM(CASE WHEN dd.DateKey IS NULL THEN 1 ELSE 0 END)
                    AS MissingDates,
                SUM(CASE WHEN dp.ProductKey IS NULL THEN 1 ELSE 0 END)
                    AS MissingProducts,
                SUM(CASE WHEN dw.WarehouseKey IS NULL THEN 1 ELSE 0 END)
                    AS MissingWarehouses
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
            str(batch_id),
        )
        validation = cursor.fetchone()

        missing_dates = validation.MissingDates or 0
        missing_products = validation.MissingProducts or 0
        missing_warehouses = validation.MissingWarehouses or 0

        print("\nDIMENSION VALIDATION")
        print(f"Missing dates: {missing_dates}")
        print(f"Missing products: {missing_products}")
        print(f"Missing warehouses: {missing_warehouses}")

        if missing_dates or missing_products or missing_warehouses:
            raise ValueError(
                "Dimension validation failed. Resolve missing dimension "
                "mappings before loading. No records were committed."
            )

        print("Dimension validation: PASSED")

        # 5. Insert the original staging fields and DWH keys.
        insert_sql = f"""
        INSERT INTO {FACT_TABLE}
        (
            DateKey, ProductKey, WarehouseKey, StagingID, BatchID,
            RequestDate, LoadDate, SourceSystem,
            closeDate, postharvesId, postharvest, warehouseId, warehouse,
            empresa, firstEntryDate, entryHour, yearWeek, week, serial,
            productId, product, varietyId, variety, colorGroupId, colorGroup,
            colorId, color, gradeId, grade, gradeMasterId, gradeMaster,
            cutTypeId, cutType, stemsPerBunch, bunchesBalance, stemsBalance,
            totalStems, productMaster, brand, groupBrand, farm, packageType,
            [order], item, recipeId, client, location, dispatched, deleted,
            destinationWarehouse, gradeQualityId, gradeQuality,
            labelPostharvest, tunnelEntryDate, lastMovementType, masterCompany,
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
            SELECT TOP 1 n.StandardValue
            FROM dwh.NameMapping n
            WHERE n.EntityType = 'PRODUCT_MASTER'
              AND n.SourceValue = s.productMaster
              AND n.IsActive = 1
            ORDER BY n.MappingID DESC
        ) nm
        WHERE s.BatchID = ?
        """

        print("\nInserting records into FactInitialInventory...")
        cursor.execute(insert_sql, str(batch_id))

        # 6. Verify inserted count and unique staging lineage.
        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS TotalRecords,
                COUNT(DISTINCT StagingID) AS UniqueStagingRecords
            FROM {FACT_TABLE}
            WHERE BatchID = ?
            """,
            str(batch_id),
        )
        fact_count, unique_staging_count = cursor.fetchone()

        print(f"Fact records inserted: {fact_count:,}")
        print(f"Unique staging records: {unique_staging_count:,}")

        if fact_count != expected_records:
            raise ValueError(
                f"Fact count mismatch: expected {expected_records:,}, "
                f"found {fact_count:,}."
            )

        if fact_count != unique_staging_count:
            raise ValueError("StagingID uniqueness validation failed.")

        conn.commit()

        print("\n" + "=" * 60)
        print("INITIAL INVENTORY FACT LOAD SUCCESSFUL")
        print("=" * 60)
        print(f"Batch ID: {batch_id}")
        print(f"Request date: {request_date}")
        print(f"Records loaded: {fact_count:,}")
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Load an Initial Inventory staging batch into the DWH fact."
    )
    parser.add_argument(
        "--date",
        required=True,
        help="Request date in YYYY-MM-DD format.",
    )
    args = parser.parse_args()

    try:
        request_date = date.fromisoformat(args.date)
    except ValueError:
        parser.error("Date must use YYYY-MM-DD format.")

    load_fact_initial_inventory(request_date)
