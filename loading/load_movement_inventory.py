
import json
import uuid
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from datetime import datetime
from config.database import get_connection


# ============================================================
# CONFIGURATION
# ============================================================


RAW_FILE = (
    PROJECT_ROOT
    /"extraction"
    / "data"
    / "raw"
    / "movement_inventory"
    / "movement_inventory_2026-12-17_f8bb0072-c7f8-4d16-8380-2b5b0f4ae3b6.jsonl"
)

EXPECTED_BATCH_ID = "f8bb0072-c7f8-4d16-8380-2b5b0f4ae3b6"

TABLE_NAME = "dbo.stg_InventoryMovementReport"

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

METADATA_COLUMNS = ["LoadDate", "SourceSystem", "BatchID"]

INSERT_COLUMNS = SOURCE_COLUMNS + METADATA_COLUMNS


# ============================================================
# READ AND VALIDATE RAW FILE
# ============================================================

def read_raw_file():

    if not RAW_FILE.exists():
        raise FileNotFoundError(f"Raw file not found: {RAW_FILE}")

    records = []
    load_date = datetime.now()

    print("Reading raw JSONL file...")

    with RAW_FILE.open("r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            item = json.loads(line)

            source_data = item["source_data"]
            metadata = item["etl_metadata"]

            if metadata["BatchID"] != EXPECTED_BATCH_ID:
                raise ValueError(
                    f"Unexpected BatchID at line {line_number}"
                )

            missing_columns = [
                column for column in SOURCE_COLUMNS
                if column not in source_data
            ]

            if missing_columns:
                raise ValueError(
                    f"Missing source fields at line {line_number}: "
                    f"{missing_columns}"
                )

            row = [source_data[column] for column in SOURCE_COLUMNS]

            row.extend([
                load_date,
                "Inventory API",
                uuid.UUID(EXPECTED_BATCH_ID)
            ])

            records.append(tuple(row))

    if len(records) != 85157:
        raise ValueError(
            f"Expected 85,157 records but found {len(records)}"
        )

    print(f"Validated records: {len(records):,}")

    return records


# ============================================================
# LOAD INTO SQL SERVER
# ============================================================

def load_to_staging(records):

    column_sql = ", ".join(f"[{column}]" for column in INSERT_COLUMNS)

    placeholders = ", ".join("?" for _ in INSERT_COLUMNS)

    insert_sql = f"""
        INSERT INTO {TABLE_NAME}
        ({column_sql})
        VALUES ({placeholders})
    """

    connection = get_connection()

    try:
        cursor = connection.cursor()

        # Prevent accidental duplicate loading of this batch.
        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM {TABLE_NAME}
            WHERE BatchID = ?
            """,
            uuid.UUID(EXPECTED_BATCH_ID)
        )

        existing_count = cursor.fetchone()[0]

        if existing_count > 0:
            raise RuntimeError(
                f"Batch already exists in staging: "
                f"{existing_count:,} records. Load cancelled."
            )

        print("Inserting records into staging...")

        cursor.fast_executemany = False
        cursor.executemany(insert_sql, records)

        connection.commit()

        print("STAGING LOAD SUCCESSFUL")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# VERIFY LOAD
# ============================================================

def verify_load():

    connection = get_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS RecordCount,
                COUNT(DISTINCT BatchID) AS BatchCount,
                MIN(LoadDate) AS FirstLoad,
                MAX(LoadDate) AS LastLoad
            FROM {TABLE_NAME}
            WHERE BatchID = ?
            """,
            uuid.UUID(EXPECTED_BATCH_ID)
        )

        result = cursor.fetchone()

        print("\nSTAGING VERIFICATION")
        print("====================")
        print(f"Batch ID: {EXPECTED_BATCH_ID}")
        print(f"Records loaded: {result[0]:,}")
        print(f"Distinct batches: {result[1]}")
        print(f"First load: {result[2]}")
        print(f"Last load: {result[3]}")

        if result[0] != 85157 or result[1] != 1:
            raise RuntimeError("Staging verification failed.")

    finally:
        connection.close()


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    print("=" * 60)
    print("MOVEMENT INVENTORY STAGING LOAD")
    print("=" * 60)

    raw_records = read_raw_file()

    print("\nCHECKING SOURCE DATA TYPES")
    print("=" * 50)

    for column_index, column_name in enumerate(INSERT_COLUMNS):
        values = [row[column_index] for row in raw_records]

        types_found = sorted({
            type(value).__name__
            for value in values
            if value is not None
        })

        print(f"{column_name}: {types_found}")

    load_to_staging(raw_records)

    verify_load()
