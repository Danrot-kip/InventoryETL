
import os
import sys
import json
import time
import uuid
import argparse
from pathlib import Path
from datetime import datetime, timezone, date

import requests
from dotenv import load_dotenv


# Project root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

API_URL = os.getenv("INITIAL_INVENTORY_API_URL")
API_TOKEN = os.getenv("API_TOKEN")

OUTPUT_DIR = PROJECT_ROOT / "data" / "raw" / "initial_inventory"


def extract_initial_inventory(request_date):

    if not API_URL or not API_TOKEN:
        raise ValueError(
            "Missing INITIAL_INVENTORY_API_URL or API_TOKEN in .env"
        )

    # Validate date
    try:
        request_date = date.fromisoformat(request_date).isoformat()
    except ValueError:
        raise ValueError("Date must use YYYY-MM-DD format.")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    batch_id = str(uuid.uuid4())
    extraction_time = datetime.now(timezone.utc).isoformat()

    # Fixed API parameters
    payload = {
        "Date": f"{request_date}T00:00:00",
        "PostharvestId": "0",
        "WarehouseId": "0",
        "ProductMasterId": "0",
        "ProductId": "0",
        "VarietyId": "0",
        "ColorId": "-999",
        "CutTypeId": "-999"
    }

    headers = {
        "authorizationToken": API_TOKEN.strip(),
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    print("\nINITIAL INVENTORY EXTRACTION")
    print(f"Request date: {request_date}")
    print(f"Batch ID: {batch_id}")

    response_data = None

    # Retry up to 3 times
    for attempt in range(1, 4):
        try:
            print(f"API request attempt {attempt}/3...")

            response = requests.post(
                API_URL,
                headers=headers,
                json=payload,
                timeout=(15, 180)
            )

            response.raise_for_status()
            response_data = response.json()
            break

        except Exception as error:
            print(f"Request failed: {error}")

            if attempt == 3:
                raise

            time.sleep(5)

    # Validate API response
    if not isinstance(response_data, dict):
        raise ValueError("Unexpected API response structure.")

    if "listResult" not in response_data:
        raise ValueError("API response does not contain listResult.")

    records = response_data["listResult"]
    expected_count = response_data.get("totalRegister")

    if not isinstance(records, list):
        raise ValueError("listResult is not a list.")

    if expected_count is None:
        raise ValueError("API response does not contain totalRegister.")

    if expected_count != len(records):
        raise ValueError(
            f"Record count mismatch: API={expected_count}, "
            f"received={len(records)}"
        )

    print(f"API records: {expected_count}")
    print(f"Records received: {len(records)}")

    # File names
    raw_filename = (
        f"initial_inventory_{request_date}_{batch_id}.jsonl"
    )

    summary_filename = (
        f"initial_inventory_summary_{batch_id}.json"
    )

    raw_path = OUTPUT_DIR / raw_filename
    summary_path = OUTPUT_DIR / summary_filename

    # Preserve every original API record
    with open(raw_path, "w", encoding="utf-8") as file:

        for record in records:

            output_record = {
                "source_data": record,
                "etl_metadata": {
                    "BatchID": batch_id,
                    "ExtractionTimestamp": extraction_time,
                    "SourceSystem": "Inventory API",
                    "RequestDate": request_date
                }
            }

            file.write(
                json.dumps(output_record, ensure_ascii=False) + "\n"
            )

    # Extraction summary
    summary = {
        "batchID": batch_id,
        "requestDate": request_date,
        "totalRequests": 1,
        "successfulRequests": 1,
        "failedRequests": 0,
        "totalRegister": expected_count,
        "totalRecords": len(records),
        "countMismatch": False,
        "extractionTimestamp": extraction_time,
        "rawFile": str(raw_path),
        "status": "SUCCESS"
    }

    with open(summary_path, "w", encoding="utf-8") as file:
        json.dump(summary, file, indent=4, ensure_ascii=False)

    print("\nINITIAL INVENTORY EXTRACTION SUMMARY")
    print(f"Batch ID: {batch_id}")
    print(f"Request date: {request_date}")
    print(f"Records extracted: {len(records):,}")
    print(f"Raw file: {raw_path}")
    print(f"Summary file: {summary_path}")
    print("\nRAW EXTRACTION SUCCESSFUL")

    return {
        "batch_id": batch_id,
        "request_date": request_date,
        "record_count": len(records),
        "raw_path": raw_path,
        "summary_path": summary_path
    }


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Extract official Initial Inventory snapshot."
    )

    parser.add_argument(
        "--date",
        required=True,
        help="API request date in YYYY-MM-DD format."
    )

    args = parser.parse_args()

    extract_initial_inventory(args.date)
