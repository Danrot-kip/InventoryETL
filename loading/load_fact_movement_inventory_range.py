
import os
import sys
import pyodbc
from dotenv import load_dotenv

# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

DATABASE = "fdim_DWH"

STAGING_TABLE = "fdim_Staging.dbo.stg_InventoryMovementReport"
FACT_TABLE = "dwh.FactInventoryMovements"

DRY_RUN =False

EXPECTED_DAILY_COUNTS = {
    "2026-12-02": [30404],
    "2026-12-03": [50699],
    "2026-12-04": [30661],
    "2026-12-05": [30955],
    "2026-12-06": [42619],
    "2026-12-07": [33127],
    "2026-12-08": [30540],
    "2026-12-09": [27434, 188],
    "2026-12-10": [42450],
    "2026-12-11": [26269],
    "2026-12-12": [28984],
    "2026-12-13": [37462],
    "2026-12-14": [31076],
    "2026-12-15": [31425],
    "2026-12-16": [31848],
    "2026-12-18": [30602],
    "2026-12-19": [28670],
}

EXPECTED_TOTAL = 565413

EXCLUDED_TARGET_DATE = "2026-12-17"


# ============================================================
# DATABASE CONNECTION
# ============================================================

def get_connection():

    server = os.getenv("DB_SERVER")
    driver = os.getenv("DB_DRIVER")
    trust_certificate = os.getenv(
        "DB_TRUST_CERTIFICATE", "yes"
    )

    if not server or not driver:
        raise RuntimeError(
            "DB_SERVER or DB_DRIVER is missing from .env"
        )

    connection_string = (
        f"DRIVER={{{driver}}};"
        f"SERVER={server};"
        f"DATABASE={DATABASE};"
        "Trusted_Connection=yes;"
        f"TrustServerCertificate={trust_certificate};"
    )

    return pyodbc.connect(
        connection_string,
        autocommit=False
    )


# ============================================================
# DISCOVER AND VALIDATE STAGING BATCHES
# ============================================================

def discover_batches(cursor):

    cursor.execute(f"""
        SELECT
            CAST(workDate AS date) AS WorkDate,
            BatchID,
            COUNT(*) AS RecordCount
        FROM {STAGING_TABLE}
        WHERE workDate >= '2026-12-02'
          AND workDate < '2026-12-20'
          AND CAST(workDate AS date) <> ?
        GROUP BY CAST(workDate AS date), BatchID
        ORDER BY WorkDate, BatchID;
    """, EXCLUDED_TARGET_DATE)

    rows = cursor.fetchall()

    discovered = {}

    for row in rows:

        work_date = row.WorkDate.strftime("%Y-%m-%d")
        batch_id = str(row.BatchID)
        record_count = int(row.RecordCount)

        discovered.setdefault(work_date, []).append(
            (batch_id, record_count)
        )

    errors = []

    for work_date, expected_counts in EXPECTED_DAILY_COUNTS.items():

        actual_batches = discovered.get(work_date, [])

        actual_counts = sorted(
            count for _, count in actual_batches
        )

        if sorted(expected_counts) != actual_counts:
            errors.append(
                f"{work_date}: expected counts "
                f"{sorted(expected_counts)}, found {actual_counts}"
            )

    unexpected_dates = set(discovered) - set(
        EXPECTED_DAILY_COUNTS
    )

    if unexpected_dates:
        errors.append(
            f"Unexpected dates found: {sorted(unexpected_dates)}"
        )

    batches = []

    for work_date in sorted(discovered):

        for batch_id, count in discovered[work_date]:

            batches.append({
                "date": work_date,
                "batch_id": batch_id,
                "expected": count
            })

    if len(batches) != 18:
        errors.append(
            f"Expected 18 batches, found {len(batches)}"
        )

    total = sum(batch["expected"] for batch in batches)

    if total != EXPECTED_TOTAL:
        errors.append(
            f"Expected {EXPECTED_TOTAL:,} records, "
            f"found {total:,}"
        )

    if errors:
        raise RuntimeError(
            "BATCH VALIDATION FAILED:\n"
            + "\n".join(errors)
        )

    return batches


# ============================================================
# CHECK TABLE COLUMNS
# ============================================================



def get_table_columns(cursor, table_name):

    parts = table_name.split(".")

    if len(parts) == 3:
        database, schema, table = parts

    elif len(parts) == 2:
        schema, table = parts
        database = DATABASE

    else:
        raise ValueError(
            f"Invalid table name: {table_name}"
        )

    query = f"""
        SELECT c.name
        FROM [{database}].sys.columns c
        INNER JOIN [{database}].sys.tables t
            ON c.object_id = t.object_id
        INNER JOIN [{database}].sys.schemas sc
            ON t.schema_id = sc.schema_id
        WHERE sc.name = ?
          AND t.name = ?;
    """

    cursor.execute(query, schema, table)

    return {row[0] for row in cursor.fetchall()}


# ============================================================
# CHECK DIMENSION READINESS
# ============================================================

def validate_dimensions(cursor, batch_id):

    cursor.execute(f"""
        SELECT
            COUNT(*) AS TotalRecords,

            SUM(CASE WHEN s.movementDate IS NULL
                THEN 1 ELSE 0 END) AS MissingMovementDates,

            SUM(CASE WHEN dd.DateKey IS NULL
                THEN 1 ELSE 0 END) AS MissingDates,

            SUM(CASE WHEN dmt.MovementTypeKey IS NULL
                THEN 1 ELSE 0 END) AS MissingMovementTypes,

            SUM(CASE WHEN dp.ProductKey IS NULL
                THEN 1 ELSE 0 END) AS MissingProducts,

            SUM(CASE WHEN dw.WarehouseKey IS NULL
                THEN 1 ELSE 0 END) AS MissingSourceWarehouses,

            SUM(CASE
                WHEN NULLIF(
                    LTRIM(RTRIM(s.destinationWarehouse)), ''
                ) IS NOT NULL
                AND ddw.WarehouseKey IS NULL
                THEN 1 ELSE 0
            END) AS MissingDestinationWarehouses

        FROM {STAGING_TABLE} s

        LEFT JOIN dwh.DimDate dd
            ON dd.FullDate = CAST(s.movementDate AS date)

        LEFT JOIN dwh.DimMovementType dmt
            ON dmt.MovementTypeID = s.movementTypeId

        LEFT JOIN dwh.DimProduct dp
            ON dp.ProductID = s.productId

        LEFT JOIN dwh.DimWarehouse dw
            ON dw.WarehouseName = s.warehouse

        LEFT JOIN dwh.DimWarehouse ddw
            ON ddw.WarehouseName = s.destinationWarehouse

        WHERE s.BatchID = ?;
    """, batch_id)

    row = cursor.fetchone()

    problems = {
        "Missing movement dates": row.MissingMovementDates or 0,
        "Missing dates": row.MissingDates or 0,
        "Missing movement types": row.MissingMovementTypes or 0,
        "Missing products": row.MissingProducts or 0,
        "Missing source warehouses": row.MissingSourceWarehouses or 0,
        "Missing destination warehouses":
            row.MissingDestinationWarehouses or 0,
    }

    failed = {
        name: count
        for name, count in problems.items()
        if count > 0
    }

    if failed:
        raise RuntimeError(
            f"Dimension validation failed for {batch_id}: {failed}"
        )

    return int(row.TotalRecords)


# ============================================================
# CHECK EXISTING FACT RECORDS
# ============================================================

def check_existing_records(cursor, batch_id, expected):

    cursor.execute(f"""
        SELECT COUNT(*)
        FROM {FACT_TABLE}
        WHERE BatchID = ?;
    """, batch_id)

    fact_batch_count = int(cursor.fetchone()[0])

    cursor.execute(f"""
        SELECT COUNT(*)
        FROM {STAGING_TABLE} s
        INNER JOIN {FACT_TABLE} f
            ON f.StagingID = s.StagingID
        WHERE s.BatchID = ?;
    """, batch_id)

    matching_staging_ids = int(cursor.fetchone()[0])

    if fact_batch_count != 0 or matching_staging_ids != 0:

        if (
            fact_batch_count == expected
            and matching_staging_ids == expected
        ):
            return "COMPLETE"

        raise RuntimeError(
            f"Partial or duplicate fact records detected "
            f"for BatchID {batch_id}. "
            f"Fact records: {fact_batch_count}; "
            f"matching StagingIDs: {matching_staging_ids}."
        )

    return "NEW"


# ============================================================
# BUILD INSERT USING EXISTING TABLE COLUMN NAMES
# ============================================================

def build_insert_sql(cursor):

    staging_columns = get_table_columns(
        cursor,
        STAGING_TABLE
    )

    fact_columns = get_table_columns(
        cursor,
        FACT_TABLE
    )

    dimension_columns = {
        "FactMovementID",
        "DateKey",
        "MovementTypeKey",
        "ProductKey",
        "WarehouseKey",
        "DestinationWarehouseKey",
    }

    common_columns = [
        column
        for column in staging_columns
        if column in fact_columns
        and column not in dimension_columns
    ]

    required = {
        "StagingID",
        "BatchID",
        "LoadDate",
        "SourceSystem",
    }

    missing = required - set(common_columns)

    if missing:
        raise RuntimeError(
            f"Required matching columns missing: {missing}"
        )

    target_columns = [
        "DateKey",
        "MovementTypeKey",
        "ProductKey",
        "WarehouseKey",
        "DestinationWarehouseKey",
    ] + common_columns

    select_columns = [
        "dd.DateKey",
        "dmt.MovementTypeKey",
        "dp.ProductKey",
        "dw.WarehouseKey",
        "ddw.WarehouseKey",
    ] + [f"s.[{column}]" for column in common_columns]

    # Standardized product master, if the fact table has this column.
    if "StandardProductMaster" in fact_columns:

        if "StandardProductMaster" in target_columns:
            target_columns.remove("StandardProductMaster")

        target_columns.append("StandardProductMaster")

        select_columns.append(
            "COALESCE(nm.StandardValue, s.productMaster)"
        )

    target_sql = ",\n            ".join(
        f"[{column}]" for column in target_columns
    )

    select_sql = ",\n            ".join(select_columns)

    return f"""
        INSERT INTO {FACT_TABLE}
        (
            {target_sql}
        )
        SELECT
            {select_sql}

        FROM {STAGING_TABLE} s

        INNER JOIN dwh.DimDate dd
            ON dd.FullDate = CAST(s.movementDate AS date)

        INNER JOIN dwh.DimMovementType dmt
            ON dmt.MovementTypeID = s.movementTypeId

        INNER JOIN dwh.DimProduct dp
            ON dp.ProductID = s.productId

        INNER JOIN dwh.DimWarehouse dw
            ON dw.WarehouseName = s.warehouse

        LEFT JOIN dwh.DimWarehouse ddw
            ON ddw.WarehouseName = s.destinationWarehouse

        OUTER APPLY (
            SELECT TOP 1 nm.StandardValue
            FROM dwh.NameMapping nm
            WHERE nm.EntityType = 'PRODUCT_MASTER'
              AND nm.SourceValue = s.productMaster
              AND nm.IsActive = 1
        ) nm

        WHERE s.BatchID = ?;
    """


# ============================================================
# MAIN PROCESS
# ============================================================

def main():

    print("=" * 65)
    print("MOVEMENT INVENTORY RANGE FACT LOAD")
    print("=" * 65)

    print(
        "Mode:",
        "DRY RUN - NO INSERTS" if DRY_RUN
        else "LIVE LOAD"
    )

    connection = get_connection()
    cursor = connection.cursor()

    try:

        print("\nSTEP 1: DISCOVERING STAGING BATCHES")

        batches = discover_batches(cursor)
        insert_sql = build_insert_sql(cursor)
        print("FACT INSERT MAPPING VERIFIED")

        print(f"Batches discovered: {len(batches)}")
        print(f"Expected records: {EXPECTED_TOTAL:,}")

        print("\nSTEP 2: VALIDATING BATCHES")

        total_new = 0
        total_complete = 0

        for index, batch in enumerate(batches, start=1):

            batch_id = batch["batch_id"]
            expected = batch["expected"]
            work_date = batch["date"]

            print(
                f"\n[{index}/18] {work_date} "
                f"| Batch {batch_id}"
            )

            cursor.execute(f"""
                SELECT COUNT(*)
                FROM {STAGING_TABLE}
                WHERE BatchID = ?;
            """, batch_id)

            staging_count = int(cursor.fetchone()[0])

            if staging_count != expected:
                raise RuntimeError(
                    f"Staging count mismatch for {batch_id}: "
                    f"expected {expected}, found {staging_count}"
                )

            dimension_count = validate_dimensions(
                cursor,
                batch_id
            )

            if dimension_count != expected:
                raise RuntimeError(
                    f"Dimension validation count mismatch "
                    f"for {batch_id}"
                )

            status = check_existing_records(
                cursor,
                batch_id,
                expected
            )

            if status == "COMPLETE":

                print(
                    f"ALREADY COMPLETE: {expected:,} records"
                )

                total_complete += expected
                continue

            print(
                f"STAGING VERIFIED: {staging_count:,}"
            )
            print("DIMENSIONS VERIFIED")
            print("FACT TABLE: No existing records")

            total_new += expected

            if DRY_RUN:
                print("DRY RUN: INSERT NOT EXECUTED")
                continue

            # Reached only in live mode.


            try:

                cursor.execute(insert_sql, batch_id)

                cursor.execute("SELECT @@ROWCOUNT;")
                inserted = cursor.fetchone()[0]

                if inserted != expected:
                    raise RuntimeError(
                        f"Insert count mismatch for {batch_id}: "
                        f"expected {expected}, inserted {inserted}"
                    )

                cursor.execute(f"""
                    SELECT
                        COUNT(*),
                        COUNT(DISTINCT StagingID)
                    FROM {FACT_TABLE}
                    WHERE BatchID = ?;
                """, batch_id)

                fact_count, unique_staging_ids = cursor.fetchone()

                if (
                    fact_count != expected
                    or unique_staging_ids != expected
                ):
                    raise RuntimeError(
                        f"Fact verification failed for {batch_id}"
                    )

                connection.commit()

                print(
                    f"COMMITTED AND VERIFIED: {fact_count:,} records"
                )

            except Exception:

                connection.rollback()
                raise

        print("\n" + "=" * 65)
        print("PROCESS SUMMARY")
        print("=" * 65)

        print(f"Batches checked: {len(batches)}")
        print(f"New records identified: {total_new:,}")
        print(f"Already complete records: {total_complete:,}")

        if DRY_RUN:
            print("\nDRY RUN COMPLETE.")
            print("NO DATABASE INSERTS WERE PERFORMED.")

        else:
            print("\nLIVE FACT LOAD FINISHED.")

    except Exception as error:

        connection.rollback()

        print("\nPROCESS FAILED:")
        print(error)

        sys.exit(1)

    finally:

        cursor.close()
        connection.close()


if __name__ == "__main__":
    main()
