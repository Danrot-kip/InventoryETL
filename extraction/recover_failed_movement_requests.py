
import os
import json
import time
import uuid
import requests

from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv()

API_URL = os.getenv("MOVEMENT_INVENTORY_API_URL")
API_TOKEN = os.getenv("API_TOKEN")

FARM_ID = "197"
WAREHOUSE_ID = "0"

OUTPUT_FOLDER = (
    Path(__file__).resolve().parent
    / "data"
    / "raw"
    / "movement_inventory"
)

OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------
# ONLY THE 10 FAILED REQUESTS
# --------------------------------------------------

RECOVERY_REQUESTS = [
    {
        "workDate": "2026-12-06",
        "productId": 983,
        "postharvestId": 200,
        "movementType": movement_type,
        "originalBatchID": "0301cbab-9235-422e-954f-d59360288906"
    }
    for movement_type in [
        "BJ", "IF", "ST", "ET", "GC",
        "AU", "SA", "EA", "SY"
    ]
]

RECOVERY_REQUESTS.append({
    "workDate": "2026-12-09",
    "productId": 901,
    "postharvestId": 201,
    "movementType": "EF",
    "originalBatchID": "8493dd46-c46b-4037-a91a-d8fdffcb9ba1"
})


# --------------------------------------------------
# API REQUEST
# --------------------------------------------------

def fetch_records(
    session,
    product_id,
    postharvest_id,
    movement_type,
    work_date
):

    payload = {
        "PostharvestId": str(postharvest_id),
        "WarehouseId": WAREHOUSE_ID,
        "FarmId": FARM_ID,
        "StartDate": work_date,
        "EndDate": work_date,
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
                raise ValueError(
                    "Unexpected API response format"
                )

            if not isinstance(records, list):
                raise ValueError(
                    "API records are not a list"
                )

            return api_total, records

        except Exception:

            if attempt == 3:
                raise

            print(f"Retrying request: attempt {attempt + 1}")
            time.sleep(attempt * 2)


# --------------------------------------------------
# MAIN RECOVERY PROCESS
# --------------------------------------------------

def main():

    if not API_URL or not API_TOKEN:
        raise ValueError(
            "API URL or token missing from .env"
        )

    recovery_batch_id = str(uuid.uuid4())

    extraction_time = datetime.now(
        timezone.utc
    ).isoformat()

    raw_file = OUTPUT_FOLDER / (
        f"movement_inventory_recovery_{recovery_batch_id}.jsonl"
    )

    summary_file = OUTPUT_FOLDER / (
        f"movement_inventory_recovery_summary_{recovery_batch_id}.json"
    )

    successful_requests = 0
    failed_requests = 0
    total_records = 0

    details = []

    print("\nMOVEMENT INVENTORY RECOVERY")
    print("=" * 65)
    print("Recovery Batch:", recovery_batch_id)
    print("Requests planned:", len(RECOVERY_REQUESTS))
    print("=" * 65)

    with requests.Session() as session:

        with raw_file.open("w", encoding="utf-8") as raw:

            for request in RECOVERY_REQUESTS:

                work_date = request["workDate"]
                product_id = request["productId"]
                postharvest_id = request["postharvestId"]
                movement_type = request["movementType"]

                print(
                    f"\nDate: {work_date} | "
                    f"Product: {product_id} | "
                    f"Postharvest: {postharvest_id} | "
                    f"Movement: {movement_type}"
                )

                try:

                    api_total, records = fetch_records(
                        session,
                        product_id,
                        postharvest_id,
                        movement_type,
                        work_date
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
                        raise ValueError(
                            f"Record count mismatch: "
                            f"API={api_total}, received={len(records)}"
                        )

                    if not type_ok:
                        raise ValueError(
                            f"Movement type mismatch: {actual_types}"
                        )

                    for record in records:

                        output_record = {
                            "source_data": record,
                            "etl_metadata": {
                                "BatchID": recovery_batch_id,
                                "ExtractionTimestamp": extraction_time,
                                "SourceSystem": "Inventory API",
                                "WorkDate": work_date,
                                "RequestedProductID": product_id,
                                "RequestedPostharvestID": postharvest_id,
                                "RequestedMovementType": movement_type,
                                "RecoveryBatch": True,
                                "OriginalBatchID": request["originalBatchID"]
                            }
                        }

                        raw.write(
                            json.dumps(
                                output_record,
                                ensure_ascii=False
                            ) + "\n"
                        )

                    total_records += len(records)
                    successful_requests += 1

                    details.append({
                        **request,
                        "apiTotal": api_total,
                        "recordsReceived": len(records),
                        "status": "SUCCESS"
                    })

                    print(
                        f"SUCCESS | Records: {len(records)}"
                    )

                except Exception as error:

                    failed_requests += 1

                    details.append({
                        **request,
                        "status": "FAILED",
                        "error": str(error)
                    })

                    print("FAILED:", error)

                time.sleep(0.2)

    # --------------------------------------------------
    # SAVE RECOVERY SUMMARY
    # --------------------------------------------------

    summary_data = {
        "batchID": recovery_batch_id,
        "extractionTimestamp": extraction_time,
        "sourceSystem": "Inventory API",
        "recoveryBatch": True,
        "totalRequests": len(RECOVERY_REQUESTS),
        "successfulRequests": successful_requests,
        "failedRequests": failed_requests,
        "totalRecords": total_records,
        "details": details
    }

    with summary_file.open("w", encoding="utf-8") as file:

        json.dump(
            summary_data,
            file,
            indent=4,
            ensure_ascii=False
        )

    # --------------------------------------------------
    # FINAL REPORT
    # --------------------------------------------------

    print("\n" + "=" * 65)
    print("RECOVERY SUMMARY")
    print("=" * 65)

    print("Recovery Batch:", recovery_batch_id)
    print("Requests:", len(RECOVERY_REQUESTS))
    print("Successful:", successful_requests)
    print("Failed:", failed_requests)
    print("Records recovered:", total_records)

    print("\nRaw file:", raw_file)
    print("Summary file:", summary_file)

    print("=" * 65)


if __name__ == "__main__":
    main()
