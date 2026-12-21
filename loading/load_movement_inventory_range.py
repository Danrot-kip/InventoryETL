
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

DRY_RUN = False

RAW_FOLDER = (
    PROJECT_ROOT
    / "extraction"
    / "data"
    / "raw"
    / "movement_inventory"
)

TABLE_NAME = "dbo.stg_InventoryMovementReport"

BATCHES = {
    "2026-12-02": ("649a1bbb-78da-4c1d-9436-f6d94cae6348", 30404),
    "2026-12-03": ("80c99773-7361-4b3a-9df5-3776f3b98951", 50699),
    "2026-12-04": ("dc808c6d-37fe-4eb9-9345-67c7b8d30a74", 30661),
    "2026-12-05": ("cc174d4c-6ea6-4b64-ab38-e27de534917f", 30955),
    "2026-12-06": ("0301cbab-9235-422e-954f-d59360288906", 42619),
    "2026-12-07": ("b9321d30-f511-466f-afa2-0addb083d0f5", 33127),
    "2026-12-08": ("2a27b79d-c4d4-423f-b240-fa06b6b0c945", 30540),
    "2026-12-09": ("8493dd46-c46b-4037-a91a-d8fdffcb9ba1", 27434),
    "2026-12-10": ("e4579495-13d9-4ea8-9201-72a834dcf47d", 42450),
    "2026-12-11": ("671a3717-526e-45d3-b643-456d9aad8b00", 26269),
    "2026-12-12": ("03b00871-e3ed-4d3f-9b0f-2d27117ec482", 28984),
    "2026-12-13": ("e3b7845d-75f5-47b1-8d6f-2988aa9c4a1f", 37462),
    "2026-12-14": ("6900657e-5107-459d-960e-4b659b76af72", 31076),
    "2026-12-15": ("727cf5f6-5049-4a39-95c9-e12115aa6be3", 31425),
    "2026-12-16": ("1e21500e-695d-4d1c-9062-4f0916f05bf1", 31848),
    "2026-12-18": ("ceebf219-6418-4272-9b91-ce0716598619", 30602),
    "2026-12-19": ("ea33000b-effa-474d-83f7-9cf334df8eb9", 28670),
}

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

EXPECTED_TOTAL = sum(count for _, count in BATCHES.values())


# ============================================================
# READ ONE RAW BATCH
# ============================================================

def read_batch(work_date, batch_id, expected_count):

    filename = f"movement_inventory_{work_date}_{batch_id}.jsonl"
    raw_file = RAW_FOLDER / filename

    if not raw_file.exists():
        raise FileNotFoundError(raw_file)

    records = []
    load_date = datetime.now()

    with open(raw_file, "r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            item = json.loads(line)
            source_data = item["source_data"]
            metadata = item["etl_metadata"]

            if metadata.get("BatchID") != batch_id:
                raise ValueError(
                    f"BatchID mismatch in {filename}, line {line_number}"
                )

            if metadata.get("WorkDate") != work_date:
                raise ValueError(
                    f"WorkDate mismatch in {filename}, line {line_number}"
                )

            missing = [
                column for column in SOURCE_COLUMNS
                if column not in source_data
            ]

            if missing:
                raise ValueError(
                    f"Missing source columns in {filename}, "
                    f"line {line_number}: {missing}"
                )

            row = [source_data[column] for column in SOURCE_COLUMNS]

            row.extend([
                load_date,
                "Inventory API",
                uuid.UUID(batch_id)
            ])

            records.append(tuple(row))

    if len(records) != expected_count:
        raise ValueError(
            f"{work_date}: expected {expected_count}, "
            f"found {len(records)}"
        )

    return records


# ============================================================
# CHECK EXISTING BATCHES
# ============================================================

def check_existing_batches():

    connection = get_staging_connection()
    existing = {}

    try:
        cursor = connection.cursor()

        for work_date, (batch_id, expected_count) in BATCHES.items():

            cursor.execute(
                f"""
                SELECT COUNT(*)
                FROM {TABLE_NAME}
                WHERE BatchID = ?
                """,
                uuid.UUID(batch_id)
            )

            count = cursor.fetchone()[0]
            existing[work_date] = count

            if count == 0:
                print(f"NOT LOADED | {work_date}")
            elif count == expected_count:
                print(f"ALREADY COMPLETE | {work_date} | {count:,}")
            else:
                print(
                    f"PARTIAL BATCH | {work_date} | "
                    f"{count:,} of {expected_count:,}"
                )

    finally:
        connection.close()

    return existing


# ============================================================
# INSERT ONE BATCH
# ============================================================

def load_one_batch(work_date, batch_id, records):

    placeholders = ", ".join(["?"] * len(INSERT_COLUMNS))
    columns_sql = ", ".join(
        f"[{column}]" for column in INSERT_COLUMNS
    )

    insert_sql = (
        f"INSERT INTO {TABLE_NAME} "
        f"({columns_sql}) VALUES ({placeholders})"
    )

    connection = get_staging_connection()

    try:
        cursor = connection.cursor()

        cursor.execute(
            f"SELECT COUNT(*) FROM {TABLE_NAME} WHERE BatchID = ?",
            uuid.UUID(batch_id)
        )

        if cursor.fetchone()[0] > 0:
            raise RuntimeError(
                f"Batch {work_date} appeared in staging before insert."
            )

        cursor.fast_executemany = False
        cursor.executemany(insert_sql, records)

        connection.commit()

        cursor.execute(
            f"SELECT COUNT(*) FROM {TABLE_NAME} WHERE BatchID = ?",
            uuid.UUID(batch_id)
        )

        loaded_count = cursor.fetchone()[0]

        if loaded_count != len(records):
            raise RuntimeError(
                f"Verification failed for {work_date}: "
                f"{loaded_count} records found."
            )

        print(
            f"LOADED AND VERIFIED | {work_date} | "
            f"{loaded_count:,} records"
        )

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    print("MOVEMENT INVENTORY RANGE LOADER")
    print("=" * 70)
    print(f"Mode: {'DRY RUN' if DRY_RUN else 'LIVE LOAD'}")
    print(f"Daily batches: {len(BATCHES)}")
    print(f"Expected records: {EXPECTED_TOTAL:,}")

    # First validate every file before checking or inserting.
    print("\nVALIDATING RAW FILES")

    for work_date, (batch_id, expected_count) in BATCHES.items():

        records = read_batch(work_date, batch_id, expected_count)

        print(
            f"PASSED | {work_date} | {len(records):,} records"
        )

        del records

    # Check all existing batches before starting any insert.
    print("\nCHECKING STAGING")

    existing = check_existing_batches()

    partial_batches = [
        date for date, count in existing.items()
        if count not in (
            0,
            BATCHES[date][1]
        )
    ]

    if partial_batches:
        raise RuntimeError(
            f"Partial batches detected: {partial_batches}. "
            "No new batches were loaded."
        )

    if DRY_RUN:

        print("\nDRY RUN COMPLETE.")
        print("No database inserts were performed.")

    else:

        total_loaded = 0

        for work_date, (batch_id, expected_count) in BATCHES.items():

            if existing[work_date] == expected_count:
                print(f"SKIPPED | {work_date} | Already complete")
                continue

            print(f"\nPROCESSING {work_date}")

            records = read_batch(
                work_date,
                batch_id,
                expected_count
            )

            load_one_batch(work_date, batch_id, records)

            total_loaded += len(records)

            del records

        print("\nLOADING PROCESS FINISHED")
        print(f"New records loaded: {total_loaded:,}")
