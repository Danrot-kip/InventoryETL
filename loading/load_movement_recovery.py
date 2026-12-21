
import json
import uuid
import sys
from pathlib import Path
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config.database import get_staging_connection


# ============================================================
# CONFIGURATION
# ============================================================

RECOVERY_BATCH_ID = "b249d945-c3bd-4dd4-bb78-64111ed62a68"

RAW_FILE = (
    PROJECT_ROOT
    / "extraction"
    / "data"
    / "raw"
    / "movement_inventory"
    / f"movement_inventory_recovery_{RECOVERY_BATCH_ID}.jsonl"
)

TABLE_NAME = "dbo.stg_InventoryMovementReport"

EXPECTED_RECORDS = 188

DRY_RUN = False

SOURCE_COLUMNS = [
    "consecutive", "workDate", "remission", "purchaseOrder",
    "entryNumber", "movementTypeId", "movementType",
    "productMaster", "productId", "productDetail", "variety",
    "color", "colorGroup", "grade", "gradeMaster", "packages",
    "stemsPerBunch", "totalStems", "farm", "postharvest",
    "warehouse", "cause", "type", "movementDate", "hour",
    "cutType", "brand", "location", "isCertFV", "isCertRAC",
    "order", "item", "recipeId", "client", "status", "line",
    "materialType", "packageType", "serial", "thirdPartyId",
    "user", "destinationWarehouse", "transportType"
]

METADATA_COLUMNS = [
    "LoadDate",
    "SourceSystem",
    "BatchID"
]

INSERT_COLUMNS = SOURCE_COLUMNS + METADATA_COLUMNS


# ============================================================
# READ AND VALIDATE RAW FILE
# ============================================================

def read_raw_file():

    if not RAW_FILE.exists():
        raise FileNotFoundError(f"Raw file not found: {RAW_FILE}")

    records = []
    load_date = datetime.now()

    with open(RAW_FILE, "r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            item = json.loads(line)

            source_data = item["source_data"]
            metadata = item["etl_metadata"]

            if metadata.get("BatchID") != RECOVERY_BATCH_ID:
                raise ValueError(
                    f"BatchID mismatch at line {line_number}"
                )

            missing_columns = [
                column for column in SOURCE_COLUMNS
                if column not in source_data
            ]

            if missing_columns:
                raise ValueError(
                    f"Missing source columns at line {line_number}: "
                    f"{missing_columns}"
                )

            row = [
                source_data[column]
                for column in SOURCE_COLUMNS
            ]

            row.extend([
                load_date,
                "Inventory API",
                uuid.UUID(RECOVERY_BATCH_ID)
            ])

            records.append(tuple(row))

    if len(records) != EXPECTED_RECORDS:
        raise ValueError(
            f"Expected {EXPECTED_RECORDS} records, "
            f"but found {len(records)}"
        )

    return records


# ============================================================
# LOAD TO STAGING
# ============================================================

def load_to_staging(records):

    placeholders = ", ".join(["?"] * len(INSERT_COLUMNS))
    columns_sql = ", ".join(f"[{column}]" for column in INSERT_COLUMNS)

    insert_sql = (
        f"INSERT INTO {TABLE_NAME} "
        f"({columns_sql}) "
        f"VALUES ({placeholders})"
    )

    connection = get_staging_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {TABLE_NAME}
            WHERE BatchID = ?
            """,
            uuid.UUID(RECOVERY_BATCH_ID)
        )

        existing_count = cursor.fetchone()[0]

        if existing_count > 0:
            raise RuntimeError(
                f"Recovery batch already exists in staging: "
                f"{existing_count} records. Load cancelled."
            )

        cursor.fast_executemany = False

        cursor.executemany(insert_sql, records)

        connection.commit()

        print("STAGING INSERT SUCCESSFUL")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# VERIFY STAGING LOAD
# ============================================================

def verify_load():

    connection = get_staging_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS TotalRecords,
                COUNT(DISTINCT BatchID) AS BatchCount,
                MIN(LoadDate) AS FirstLoadDate,
                MAX(LoadDate) AS LastLoadDate
            FROM {TABLE_NAME}
            WHERE BatchID = ?
            """,
            uuid.UUID(RECOVERY_BATCH_ID)
        )

        result = cursor.fetchone()

        print("\nSTAGING VERIFICATION")
        print("--------------------")
        print(f"Records: {result[0]}")
        print(f"Distinct batches: {result[1]}")
        print(f"First load date: {result[2]}")
        print(f"Last load date: {result[3]}")

        if result[0] != EXPECTED_RECORDS:
            raise ValueError("Staging record count does not match.")

        if result[1] != 1:
            raise ValueError("Unexpected number of batches.")

        print("\nRECOVERY STAGING LOAD VERIFIED")

    finally:
        connection.close()


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    print("MOVEMENT RECOVERY STAGING LOAD")
    print("==============================")

    print(f"Recovery Batch: {RECOVERY_BATCH_ID}")
    print(f"Expected records: {EXPECTED_RECORDS}")
    print(f"Mode: {'DRY RUN' if DRY_RUN else 'LIVE LOAD'}")

    records = read_raw_file()

    print(f"Raw records validated: {len(records)}")

    if DRY_RUN:
        print("\nDRY RUN COMPLETE.")
        print("NO DATABASE INSERTS WERE PERFORMED.")

    else:
        print("\nLoading into fdim_Staging...")

        load_to_staging(records)

        verify_load()
