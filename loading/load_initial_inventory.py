
import json
import sys
import uuid
from pathlib import Path
from datetime import datetime, date

# Project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config.database import get_staging_connection

# Latest raw extraction
BATCH_ID = "f022715c-576c-4f48-b6af-d392113ff9b5"

RAW_FILE = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "initial_inventory"
    / f"initial_inventory_2026-12-01_{BATCH_ID}.jsonl"
)

EXPECTED_RECORDS = 28860

SOURCE_COLUMNS = [
    "closeDate",
    "postharvesId",
    "postharvest",
    "warehouseId",
    "warehouse",
    "empresa",
    "firstEntryDate",
    "entryHour",
    "yearWeek",
    "week",
    "serial",
    "productId",
    "product",
    "varietyId",
    "variety",
    "colorGroupId",
    "colorGroup",
    "colorId",
    "color",
    "gradeId",
    "grade",
    "gradeMasterId",
    "gradeMaster",
    "cutTypeId",
    "cutType",
    "stemsPerBunch",
    "bunchesBalance",
    "stemsBalance",
    "totalStems",
    "productMaster",
    "brand",
    "groupBrand",
    "farm",
    "packageType",
    "order",
    "item",
    "recipeId",
    "client",
    "location",
    "dispatched",
    "deleted",
    "destinationWarehouse",
    "gradeQualityId",
    "gradeQuality",
    "labelPostharvest",
    "tunnelEntryDate",
    "lastMovementType",
    "masterCompany"
]

INSERT_COLUMNS = SOURCE_COLUMNS + [
    "RequestDate",
    "LoadDate",
    "SourceSystem",
    "BatchID"
]


def load_raw_records():

    if not RAW_FILE.exists():
        raise FileNotFoundError(f"Raw file not found: {RAW_FILE}")

    records = []
    request_dates = set()

    print("Reading raw JSONL file...")

    with open(RAW_FILE, "r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            item = json.loads(line)

            if "source_data" not in item or "etl_metadata" not in item:
                raise ValueError(
                    f"Invalid JSONL structure at line {line_number}"
                )

            source_data = item["source_data"]
            metadata = item["etl_metadata"]

            if metadata.get("BatchID") != BATCH_ID:
                raise ValueError(
                    f"Unexpected BatchID at line {line_number}"
                )

            # Validate RequestDate from extraction metadata
            request_date_value = metadata.get("RequestDate")

            if not request_date_value:
                raise ValueError(
                    f"Missing RequestDate at line {line_number}"
                )

            try:
                request_date = date.fromisoformat(request_date_value)
            except (TypeError, ValueError):
                raise ValueError(
                    f"Invalid RequestDate at line {line_number}: "
                    f"{request_date_value}"
                )

            request_dates.add(request_date)

            missing_columns = [
                column for column in SOURCE_COLUMNS
                if column not in source_data
            ]

            if missing_columns:
                raise ValueError(
                    f"Missing source fields at line {line_number}: "
                    f"{missing_columns}"
                )

            records.append(source_data)

    if len(records) != EXPECTED_RECORDS:
        raise ValueError(
            f"Record count mismatch. "
            f"Expected {EXPECTED_RECORDS}, received {len(records)}"
        )

    if len(request_dates) != 1:
        raise ValueError(
            f"Expected one RequestDate for the batch, "
            f"found: {request_dates}"
        )

    request_date = request_dates.pop()

    print(f"Validated records: {len(records):,}")
    print(f"Request date: {request_date}")

    return records, request_date


def load_staging():

    print("\nINITIAL INVENTORY STAGING LOAD")

    raw_records, request_date = load_raw_records()

    placeholders = ", ".join(["?"] * len(INSERT_COLUMNS))

    column_sql = ", ".join(
        f"[{column}]" for column in INSERT_COLUMNS
    )

    insert_sql = f"""
        INSERT INTO dbo.Stg_InitialInventory
        ({column_sql})
        VALUES ({placeholders})
    """

    load_date = datetime.now()
    batch_uuid = str(uuid.UUID(BATCH_ID))

    rows = []

    for record in raw_records:

        row = [record[column] for column in SOURCE_COLUMNS]

        row.extend([
            request_date,
            load_date,
            "Inventory API",
            batch_uuid
        ])

        rows.append(tuple(row))

    connection = get_staging_connection()
    cursor = connection.cursor()

    try:

        # Prevent loading the same batch twice
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM dbo.Stg_InitialInventory
            WHERE BatchID = ?
            """,
            batch_uuid
        )

        existing_count = cursor.fetchone()[0]

        if existing_count > 0:
            raise ValueError(
                f"Batch already exists in staging: "
                f"{existing_count:,} records"
            )

        print("Inserting records into staging...")

        cursor.fast_executemany = False

        cursor.executemany(insert_sql, rows)

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM dbo.Stg_InitialInventory
            WHERE BatchID = ?
            """,
            batch_uuid
        )

        loaded_count = cursor.fetchone()[0]

        if loaded_count != EXPECTED_RECORDS:
            raise ValueError(
                f"Verification failed. "
                f"Expected {EXPECTED_RECORDS}, found {loaded_count}"
            )

        connection.commit()

        print("\nSTAGING LOAD SUCCESSFUL")
        print(f"Batch ID: {BATCH_ID}")
        print(f"Request date: {request_date}")
        print(f"Records inserted: {loaded_count:,}")

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":
    load_staging()
