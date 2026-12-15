
import argparse
import json
import sys
import uuid
from pathlib import Path
from datetime import datetime, date

# Project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from config.database import get_staging_connection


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


def load_raw_records(request_date):

    raw_directory = (
        PROJECT_ROOT
        / "data"
        / "raw"
        / "initial_inventory"
    )

    pattern = f"initial_inventory_{request_date}_*.jsonl"
    matching_files = list(raw_directory.glob(pattern))

    if not matching_files:
        raise FileNotFoundError(
            f"No raw extraction found for request date {request_date}"
        )

    if len(matching_files) > 1:
        raise ValueError(
            f"Multiple raw files found for {request_date}. "
            "Please check the extraction files."
        )

    raw_file = matching_files[0]

    print(f"Raw file: {raw_file}")
    print("Reading raw JSONL file...")

    records = []
    batch_ids = set()
    request_dates = set()

    with open(raw_file, "r", encoding="utf-8") as file:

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

            batch_id = metadata.get("BatchID")
            metadata_request_date = metadata.get("RequestDate")

            if not batch_id:
                raise ValueError(
                    f"Missing BatchID at line {line_number}"
                )

            if not metadata_request_date:
                raise ValueError(
                    f"Missing RequestDate at line {line_number}"
                )

            try:
                batch_uuid = str(uuid.UUID(batch_id))
                record_request_date = date.fromisoformat(
                    metadata_request_date
                )
            except (TypeError, ValueError):
                raise ValueError(
                    f"Invalid ETL metadata at line {line_number}"
                )

            if record_request_date != request_date:
                raise ValueError(
                    f"Unexpected RequestDate at line {line_number}: "
                    f"{record_request_date}"
                )

            missing_columns = [
                column
                for column in SOURCE_COLUMNS
                if column not in source_data
            ]

            if missing_columns:
                raise ValueError(
                    f"Missing source fields at line {line_number}: "
                    f"{missing_columns}"
                )

            batch_ids.add(batch_uuid)
            request_dates.add(record_request_date)
            records.append(source_data)

    if not records:
        raise ValueError("Raw file contains no records.")

    if len(batch_ids) != 1:
        raise ValueError(
            f"Expected one BatchID, found: {batch_ids}"
        )

    if len(request_dates) != 1:
        raise ValueError(
            f"Expected one RequestDate, found: {request_dates}"
        )

    batch_id = batch_ids.pop()

    print(f"Batch ID: {batch_id}")
    print(f"Request date: {request_date}")
    print(f"Records validated: {len(records):,}")

    return records, batch_id


def load_staging(request_date):

    print("\nINITIAL INVENTORY STAGING LOAD")

    raw_records, batch_id = load_raw_records(request_date)

    expected_records = len(raw_records)

    placeholders = ", ".join(
        ["?"] * len(INSERT_COLUMNS)
    )

    column_sql = ", ".join(
        f"[{column}]" for column in INSERT_COLUMNS
    )

    insert_sql = f"""
        INSERT INTO dbo.Stg_InitialInventory
        ({column_sql})
        VALUES ({placeholders})
    """

    load_date = datetime.now()

    rows = []

    for record in raw_records:

        row = [
            record[column]
            for column in SOURCE_COLUMNS
        ]

        row.extend([
            request_date,
            load_date,
            "Inventory API",
            batch_id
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
            batch_id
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

        # Verify records inserted for this batch
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM dbo.Stg_InitialInventory
            WHERE BatchID = ?
            """,
            batch_id
        )

        loaded_count = cursor.fetchone()[0]

        if loaded_count != expected_records:
            raise ValueError(
                f"Verification failed. "
                f"Expected {expected_records:,}, "
                f"found {loaded_count:,}"
            )

        connection.commit()

        print("\nSTAGING LOAD SUCCESSFUL")
        print(f"Batch ID: {batch_id}")
        print(f"Request date: {request_date}")
        print(f"Records inserted: {loaded_count:,}")

    except Exception:
        connection.rollback()
        raise

    finally:
        cursor.close()
        connection.close()


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Load Initial Inventory into staging."
    )

    parser.add_argument(
        "--date",
        required=True,
        help="API request date in YYYY-MM-DD format."
    )

    args = parser.parse_args()

    try:
        request_date = date.fromisoformat(args.date)
    except ValueError:
        parser.error("Date must be in YYYY-MM-DD format.")

    load_staging(request_date)
