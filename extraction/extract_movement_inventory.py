
import os
import json
import time
import uuid
import requests

from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("MOVEMENT_INVENTORY_API_URL")
API_TOKEN = os.getenv("API_TOKEN")

START_DATE = "2026-12-01"
END_DATE = "2026-12-01"

FARM_ID = "197"
WAREHOUSE_ID = "0"

MOVEMENT_TYPES = [
    "SC", "EP", "EF", "SM",
    "RN", "BJ", "IF", "ST",
    "ET", "GC", "AU", "SA",
    "EA", "SY", "DP", "E0"
]

COMBINATIONS = [
    (1, 202),
    (31, 201), (170, 201), (322, 201), (310, 201),
    (13, 201), (5, 201), (7, 201), (11, 201),
    (901, 201), (83, 201), (1074, 201), (591, 201),
    (593, 201), (18, 201), (407, 201), (594, 201),
    (24, 201), (2, 201), (68, 201), (69, 201), (4, 201),

    (1, 200), (31, 200), (170, 200), (322, 200),
    (310, 200), (13, 200), (5, 200), (7, 200),
    (11, 200), (901, 200), (83, 200), (1074, 200),
    (20, 200), (591, 200), (593, 200), (18, 200),
    (407, 200), (594, 200), (24, 200), (2, 200),
    (68, 200), (69, 200), (4, 200),

    (20, 204)
]

OUTPUT_FOLDER = "data/raw/movement_inventory"

os.makedirs(OUTPUT_FOLDER, exist_ok=True)


def fetch_records(session, product_id, postharvest_id, movement_type):

    payload = {
        "PostharvestId": str(postharvest_id),
        "WarehouseId": WAREHOUSE_ID,
        "FarmId": FARM_ID,
        "StartDate": START_DATE,
        "EndDate": END_DATE,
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

            return api_total, records

        except Exception:

            if attempt == 3:
                raise

            time.sleep(attempt * 2)


def main():

    if not API_URL or not API_TOKEN:
        raise ValueError("API URL or token missing from .env")

    batch_id = str(uuid.uuid4())

    extraction_time = datetime.now(timezone.utc).isoformat()

    output_file = os.path.join(
        OUTPUT_FOLDER,
        f"movement_inventory_{START_DATE}_{batch_id}.jsonl"
    )

    summary_file = os.path.join(
        OUTPUT_FOLDER,
        f"movement_inventory_summary_{batch_id}.json"
    )

    total_records = 0
    successful_requests = 0
    failed_requests = 0
    count_mismatches = 0
    type_mismatches = 0

    summary = []

    total_requests = len(COMBINATIONS) * len(MOVEMENT_TYPES)

    print("\nMOVEMENT INVENTORY RAW EXTRACTION")
    print("=" * 60)
    print(f"Workday: {START_DATE}")
    print(f"Total requests: {total_requests}")
    print(f"Batch ID: {batch_id}")
    print("=" * 60)

    with requests.Session() as session:

        with open(
            output_file,
            "w",
            encoding="utf-8"
        ) as raw_file:

            for product_id, postharvest_id in COMBINATIONS:

                for movement_type in MOVEMENT_TYPES:

                    print(
                        f"Product {product_id} | "
                        f"Postharvest {postharvest_id} | "
                        f"Movement {movement_type}"
                    )

                    try:

                        api_total, records = fetch_records(
                            session,
                            product_id,
                            postharvest_id,
                            movement_type
                        )

                        actual_types = {
                            str(record.get("movementTypeId"))
                            for record in records
                        }

                        count_ok = api_total == len(records)

                        type_ok = (
                            not records
                            or actual_types == {movement_type}
                        )

                        if not count_ok:
                            count_mismatches += 1

                        if not type_ok:
                            type_mismatches += 1

                        if not count_ok or not type_ok:
                            raise ValueError(
                                "Record count or movement type validation failed"
                            )

                        # Preserve source fields; add ETL metadata separately.
                        for record in records:

                            output_record = {
                                "source_data": record,
                                "etl_metadata": {
                                    "BatchID": batch_id,
                                    "ExtractionTimestamp": extraction_time,
                                    "SourceSystem": "Inventory API",
                                    "WorkDate": START_DATE,
                                    "RequestedProductID": product_id,
                                    "RequestedPostharvestID": postharvest_id,
                                    "RequestedMovementType": movement_type
                                }
                            }

                            raw_file.write(
                                json.dumps(
                                    output_record,
                                    ensure_ascii=False
                                ) + "\n"
                            )

                        total_records += len(records)
                        successful_requests += 1

                        summary.append({
                            "productId": product_id,
                            "postharvestId": postharvest_id,
                            "movementType": movement_type,
                            "apiTotal": api_total,
                            "recordsReceived": len(records),
                            "status": "SUCCESS"
                        })

                    except Exception as error:

                        failed_requests += 1

                        summary.append({
                            "productId": product_id,
                            "postharvestId": postharvest_id,
                            "movementType": movement_type,
                            "status": "FAILED",
                            "error": str(error)
                        })

                        print(f"ERROR: {error}")

                    time.sleep(0.2)

    summary_data = {
        "batchID": batch_id,
        "workDate": START_DATE,
        "endDate": END_DATE,
        "extractionTimestamp": extraction_time,
        "totalRequests": total_requests,
        "successfulRequests": successful_requests,
        "failedRequests": failed_requests,
        "countMismatches": count_mismatches,
        "typeMismatches": type_mismatches,
        "totalRecords": total_records,
        "details": summary
    }

    with open(
        summary_file,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            summary_data,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\n" + "=" * 60)
    print("RAW EXTRACTION SUMMARY")
    print("=" * 60)
    print(f"Batch ID: {batch_id}")
    print(f"Total requests: {total_requests}")
    print(f"Successful requests: {successful_requests}")
    print(f"Failed requests: {failed_requests}")
    print(f"Count mismatches: {count_mismatches}")
    print(f"Type mismatches: {type_mismatches}")
    print(f"Total records extracted: {total_records:,}")
    print(f"Raw file: {output_file}")
    print(f"Summary file: {summary_file}")
    print("=" * 60)


if __name__ == "__main__":
    main()
