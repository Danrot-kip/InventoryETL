
import os
import json
import time
import requests

from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

API_URL = os.getenv("MOVEMENT_INVENTORY_API_URL")
API_TOKEN = os.getenv("API_TOKEN")

WORK_DATE = "2026-12-17"
BATCH_ID = "f8bb0072-c7f8-4d16-8380-2b5b0f4ae3b6"

FARM_ID = "197"
WAREHOUSE_ID = "0"

FAILED_COMBINATIONS = [
    (268, 201, "EP"),
    (268, 201, "EF"),
    (268, 201, "SM"),
    (268, 201, "RN"),
    (268, 201, "BJ"),
    (268, 201, "IF"),
    (268, 201, "ST"),
]

OUTPUT_FOLDER = (
    PROJECT_ROOT / "extraction" / "data" / "raw" / "movement_inventory"
)

RAW_FILE = (
    OUTPUT_FOLDER /
    f"movement_inventory_{WORK_DATE}_{BATCH_ID}.jsonl"
)

SUMMARY_FILE = (
    OUTPUT_FOLDER /
    f"movement_inventory_summary_{BATCH_ID}.json"
)


# --------------------------------------------------
# API REQUEST
# --------------------------------------------------

def fetch_records(session, product_id, postharvest_id, movement_type):

    payload = {
        "PostharvestId": str(postharvest_id),
        "WarehouseId": WAREHOUSE_ID,
        "FarmId": FARM_ID,
        "StartDate": WORK_DATE,
        "EndDate": WORK_DATE,
        "MovementTypeId": movement_type,
        "IsOwn": "0",
        "Usuario": "",
        "ProductId": str(product_id),
        "IsDDRMP": False
    }

    headers = {
        "authorizationToken": API_TOKEN.strip(),
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    for attempt in range(1, 4):

        try:
            print(f"API attempt {attempt}/3...")

            response = session.post(
                API_URL,
                headers=headers,
                json=payload,
                timeout=(15, 120)
            )

            response.raise_for_status()
            data = response.json()

            if isinstance(data, dict):
                api_total = data.get("totalRegister", 0)
                records = data.get("listResult", [])

            elif isinstance(data, list):
                records = data
                api_total = len(records)

            else:
                raise ValueError("Unexpected API response format")

            if not isinstance(records, list):
                raise ValueError("API records are not a list")

            if api_total != len(records):
                raise ValueError(
                    f"Count mismatch: API={api_total}, "
                    f"received={len(records)}"
                )

            actual_types = {
                str(record.get("movementTypeId"))
                for record in records
            }

            if records and actual_types != {movement_type}:
                raise ValueError(
                    f"Movement type mismatch: {actual_types}"
                )

            return records

        except Exception as error:
            print(f"Request failed: {error}")

            if attempt == 3:
                raise

            time.sleep(attempt * 3)


# --------------------------------------------------
# MAIN RECOVERY
# --------------------------------------------------

def main():

    if not API_URL or not API_TOKEN:
        raise ValueError("API URL or token missing from .env")

    if not RAW_FILE.exists():
        raise FileNotFoundError(RAW_FILE)

    if not SUMMARY_FILE.exists():
        raise FileNotFoundError(SUMMARY_FILE)

    with open(SUMMARY_FILE, "r", encoding="utf-8") as file:
        summary = json.load(file)

    if summary["batchID"] != BATCH_ID:
        raise ValueError("Batch ID does not match.")

    if summary["workDate"] != WORK_DATE:
        raise ValueError("WorkDate does not match.")

    # Verify original failed combinations.
    details = summary["details"]

    for product_id, postharvest_id, movement_type in FAILED_COMBINATIONS:

        matching = [
            item for item in details
            if item.get("productId") == product_id
            and item.get("postharvestId") == postharvest_id
            and item.get("movementType") == movement_type
        ]

        if len(matching) != 1:
            raise ValueError(
                f"Expected exactly one summary entry for "
                f"{product_id}/{postharvest_id}/{movement_type}"
            )

        if matching[0].get("status") != "FAILED":
            raise ValueError(
                f"{movement_type} is not marked FAILED. "
                "Stopping to prevent duplicate recovery."
            )

    print("\nMOVEMENT INVENTORY RECOVERY")
    print("=" * 60)
    print(f"WorkDate: {WORK_DATE}")
    print(f"Batch ID: {BATCH_ID}")
    print(f"Requests to recover: {len(FAILED_COMBINATIONS)}")
    print("=" * 60)

    recovered = []
    recovered_details = []

    with requests.Session() as session:

        for product_id, postharvest_id, movement_type in FAILED_COMBINATIONS:

            print(
                f"\nProduct {product_id} | "
                f"Postharvest {postharvest_id} | "
                f"Movement {movement_type}"
            )

            try:
                records = fetch_records(
                    session,
                    product_id,
                    postharvest_id,
                    movement_type
                )

                extraction_time = datetime.now(
                    timezone.utc
                ).isoformat()

                for record in records:

                    recovered.append({
                        "source_data": record,
                        "etl_metadata": {
                            "BatchID": BATCH_ID,
                            "ExtractionTimestamp": extraction_time,
                            "SourceSystem": "Inventory API",
                            "WorkDate": WORK_DATE,
                            "RequestedProductID": product_id,
                            "RequestedPostharvestID": postharvest_id,
                            "RequestedMovementType": movement_type
                        }
                    })

                recovered_details.append({
                    "productId": product_id,
                    "postharvestId": postharvest_id,
                    "movementType": movement_type,
                    "apiTotal": len(records),
                    "recordsReceived": len(records),
                    "status": "SUCCESS"
                })

                print(f"SUCCESS: {len(records)} records")

            except Exception as error:

                recovered_details.append({
                    "productId": product_id,
                    "postharvestId": postharvest_id,
                    "movementType": movement_type,
                    "status": "FAILED",
                    "error": str(error)
                })

                print(f"RECOVERY FAILED: {error}")

            time.sleep(0.2)

    # Append recovered records only after requests finish.
    if recovered:

        with open(RAW_FILE, "a", encoding="utf-8") as file:

            for record in recovered:
                file.write(
                    json.dumps(record, ensure_ascii=False) + "\n"
                )

    # Update the original summary.
    for new_detail in recovered_details:

        for index, old_detail in enumerate(details):

            if (
                old_detail.get("productId") == new_detail["productId"]
                and old_detail.get("postharvestId") == new_detail["postharvestId"]
                and old_detail.get("movementType") == new_detail["movementType"]
            ):
                details[index] = new_detail
                break

    summary["totalRecords"] += len(recovered)
    summary["successfulRequests"] = sum(
        1 for item in details if item.get("status") == "SUCCESS"
    )
    summary["failedRequests"] = sum(
        1 for item in details if item.get("status") == "FAILED"
    )
    summary["countMismatches"] = 0
    summary["typeMismatches"] = 0

    temp_file = SUMMARY_FILE.with_suffix(".tmp")

    with open(temp_file, "w", encoding="utf-8") as file:
        json.dump(summary, file, indent=4, ensure_ascii=False)

    os.replace(temp_file, SUMMARY_FILE)

    print("\n" + "=" * 60)
    print("RECOVERY SUMMARY")
    print("=" * 60)
    print(f"Recovered records: {len(recovered):,}")
    print(f"Successful requests: {summary['successfulRequests']}")
    print(f"Failed requests remaining: {summary['failedRequests']}")
    print(f"Total records in batch: {summary['totalRecords']:,}")
    print(f"Raw file: {RAW_FILE}")
    print(f"Summary file: {SUMMARY_FILE}")
    print("=" * 60)


if __name__ == "__main__":
    main()
