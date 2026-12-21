
import os
import json
import time
import uuid
import requests

from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("MOVEMENT_INVENTORY_API_URL")
API_TOKEN = os.getenv("API_TOKEN")

# Extraction date range
START_DATE = "2026-12-02"
END_DATE = "2026-12-19"

# Dates already extracted successfully
EXCLUDED_DATES = {
    "2026-12-01",
    "2026-12-17"
}

FARM_ID = "197"
WAREHOUSE_ID = "0"

MOVEMENT_TYPES = [
    "SC", "EP", "EF", "SM",
    "RN", "BJ", "IF", "ST",
    "ET", "GC", "AU", "SA",
    "EA", "SY", "DP", "E0"
]

PRODUCT_MATRIX = {
    1: [202, 200],
    2: [200, 201],
    5: [200, 201],
    6: [200, 201],
    7: [200, 201],
    8: [200, 201],
    11: [200, 201],
    12: [200, 201],
    13: [200, 201],
    16: [200, 201],
    18: [200, 201],
    19: [200, 201],
    20: [204, 200],
    24: [200, 201],
    31: [200, 201],
    34: [200, 201],
    68: [200, 201],
    69: [200, 201],
    83: [200, 201],
    129: [200, 201],
    145: [200, 201],
    153: [200, 201],
    170: [200, 201],
    185: [200, 201],
    268: [200, 201],
    270: [200, 201],
    310: [200, 201],
    322: [200, 201],
    407: [200, 201],
    564: [200, 201],
    591: [200, 201],
    593: [200, 201],
    594: [200, 201],
    882: [200, 201],
    981: [200, 201],
    982: [200, 201],
    983: [200, 201],
    1030: [200, 201],
    1033: [200, 201],
    1074: [200, 201],
    1075: [200, 201],
    1088: [200, 201],
    1091: [200, 201],
    901: [200, 201]
}

COMBINATIONS = [
    (product_id, postharvest_id)
    for product_id, postharvest_ids in PRODUCT_MATRIX.items()
    for postharvest_id in postharvest_ids
]

OUTPUT_FOLDER = "data/raw/movement_inventory"

os.makedirs(OUTPUT_FOLDER, exist_ok=True)


def fetch_records(session, product_id, postharvest_id, movement_type, work_date):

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

    start = datetime.strptime(START_DATE, "%Y-%m-%d").date()
    end = datetime.strptime(END_DATE, "%Y-%m-%d").date()

    if end < start:
        raise ValueError("END_DATE cannot be earlier than START_DATE")

    dates = []
    current_date = start

    while current_date <= end:

        work_date = current_date.isoformat()

        if work_date not in EXCLUDED_DATES:
            dates.append(work_date)

        current_date += timedelta(days=1)

    total_requests = len(COMBINATIONS) * len(MOVEMENT_TYPES)

    print("\nMOVEMENT INVENTORY RANGE EXTRACTION")
    print("=" * 60)
    print(f"Date range: {START_DATE} to {END_DATE}")
    print(f"Dates to extract: {len(dates)}")
    print(f"Requests per date: {total_requests:,}")
    print(f"Total planned requests: {len(dates) * total_requests:,}")
    print(f"Excluded dates: {sorted(EXCLUDED_DATES)}")
    print("=" * 60)

    range_summary = []

    for work_date in dates:

        batch_id = str(uuid.uuid4())
        extraction_time = datetime.now(timezone.utc).isoformat()

        output_file = os.path.join(
            OUTPUT_FOLDER,
            f"movement_inventory_{work_date}_{batch_id}.jsonl"
        )

        summary_file = os.path.join(
            OUTPUT_FOLDER,
            f"movement_inventory_summary_{work_date}_{batch_id}.json"
        )

        total_records = 0
        successful_requests = 0
        failed_requests = 0
        count_mismatches = 0
        type_mismatches = 0

        summary = []

        print("\n" + "=" * 60)
        print(f"EXTRACTING WORKDAY: {work_date}")
        print(f"Batch ID: {batch_id}")
        print("=" * 60)

        with requests.Session() as session:

            with open(output_file, "w", encoding="utf-8") as raw_file:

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
                                count_mismatches += 1

                            if not type_ok:
                                type_mismatches += 1

                            if not count_ok or not type_ok:
                                raise ValueError(
                                    "Record count or movement type validation failed"
                                )

                            # Preserve original source fields.
                            # Add ETL metadata separately.
                            for record in records:

                                output_record = {
                                    "source_data": record,
                                    "etl_metadata": {
                                        "BatchID": batch_id,
                                        "ExtractionTimestamp": extraction_time,
                                        "SourceSystem": "Inventory API",
                                        "WorkDate": work_date,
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

        # Save individual daily summary
        summary_data = {
            "batchID": batch_id,
            "workDate": work_date,
            "endDate": work_date,
            "extractionTimestamp": extraction_time,
            "totalRequests": total_requests,
            "successfulRequests": successful_requests,
            "failedRequests": failed_requests,
            "countMismatches": count_mismatches,
            "typeMismatches": type_mismatches,
            "totalRecords": total_records,
            "details": summary
        }

        with open(summary_file, "w", encoding="utf-8") as file:

            json.dump(
                summary_data,
                file,
                indent=4,
                ensure_ascii=False
            )

        range_summary.append({
            "workDate": work_date,
            "batchID": batch_id,
            "successfulRequests": successful_requests,
            "failedRequests": failed_requests,
            "totalRecords": total_records,
            "rawFile": output_file,
            "summaryFile": summary_file
        })

        print("\nDAILY EXTRACTION SUMMARY")
        print("=" * 60)
        print(f"Workday: {work_date}")
        print(f"Batch ID: {batch_id}")
        print(f"Successful requests: {successful_requests}")
        print(f"Failed requests: {failed_requests}")
        print(f"Count mismatches: {count_mismatches}")
        print(f"Type mismatches: {type_mismatches}")
        print(f"Total records: {total_records:,}")
        print(f"Raw file: {output_file}")
        print(f"Summary file: {summary_file}")
        print("=" * 60)

    # Final range summary
    print("\nCOMPLETE RANGE EXTRACTION SUMMARY")
    print("=" * 70)

    for item in range_summary:

        print(
            f"{item['workDate']} | "
            f"Records: {item['totalRecords']:,} | "
            f"Successful: {item['successfulRequests']} | "
            f"Failed: {item['failedRequests']}"
        )

    print("=" * 70)
    print(f"Dates processed: {len(range_summary)}")
    print(
        f"Total records extracted: "
        f"{sum(item['totalRecords'] for item in range_summary):,}"
    )
    print(
        f"Total failed requests: "
        f"{sum(item['failedRequests'] for item in range_summary)}"
    )
    print("=" * 70)


if __name__ == "__main__":
    main()
