
import os
import csv
import time
import requests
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

# All 46 product/postharvest combinations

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
    901:  [200, 201]
}

COMBINATIONS = [
    (product_id, postharvest_id)
    for product_id, postharvest_ids in PRODUCT_MATRIX.items()
    for postharvest_id in postharvest_ids
]


REPORT_FILE = "movement_inventory_test_summary.csv"


def fetch_data(session, product_id, postharvest_id, movement_type):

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
                total = data.get("totalRegister", 0)
                records = data.get("listResult", [])

            elif isinstance(data, list):
                records = data
                total = len(records)

            else:
                raise ValueError("Unexpected API response format")

            if not isinstance(records, list):
                raise ValueError("API listResult is not a list")

            return total, records, None

        except Exception as error:

            if attempt == 3:
                return None, [], str(error)

            time.sleep(attempt * 2)

    return None, [], "Unknown API error"


def run_test():

    if not API_URL or not API_TOKEN:
        raise ValueError("API URL or token is missing from .env")

    results = []

    total_requests = len(COMBINATIONS) * len(MOVEMENT_TYPES)
    completed = 0

    grand_total = 0
    successful = 0
    failed = 0
    count_mismatches = 0
    type_mismatches = 0

    print("\nMOVEMENT INVENTORY FULL API TEST")
    print("=" * 65)
    print(f"Workday: {START_DATE}")
    print(f"Product/postharvest combinations: {len(COMBINATIONS)}")
    print(f"Movement types: {len(MOVEMENT_TYPES)}")
    print(f"Total API requests: {total_requests}")
    print("=" * 65)

    with requests.Session() as session:

        for product_id, postharvest_id in COMBINATIONS:

            print(
                f"\nProduct ID: {product_id} | "
                f"Postharvest ID: {postharvest_id}"
            )

            for movement_type in MOVEMENT_TYPES:

                completed += 1

                print(
                    f"[{completed}/{total_requests}] "
                    f"Testing {movement_type}...",
                    end=" "
                )

                total, records, error = fetch_data(
                    session,
                    product_id,
                    postharvest_id,
                    movement_type
                )

                result = {
                    "workDate": START_DATE,
                    "productId": product_id,
                    "postharvestId": postharvest_id,
                    "requestedMovementType": movement_type,
                    "apiTotal": total,
                    "recordsReceived": len(records),
                    "actualMovementTypes": "",
                    "countValidation": "",
                    "typeValidation": "",
                    "status": ""
                }

                if error:

                    result["status"] = "API_ERROR"
                    result["error"] = error
                    failed += 1

                    print("API ERROR")

                else:

                    grand_total += len(records)

                    actual_types = {
                        str(record.get("movementTypeId"))
                        for record in records
                    }

                    result["actualMovementTypes"] = ", ".join(
                        sorted(actual_types)
                    )

                    count_ok = total == len(records)
                    type_ok = (
                        not records or actual_types == {movement_type}
                    )

                    result["countValidation"] = (
                        "PASS" if count_ok else "FAIL"
                    )

                    result["typeValidation"] = (
                        "PASS" if type_ok else "FAIL"
                    )

                    if not count_ok:
                        count_mismatches += 1

                    if not type_ok:
                        type_mismatches += 1

                    if count_ok and type_ok:
                        result["status"] = "SUCCESS"
                        successful += 1
                        print(f"OK - {len(records):,} records")
                    else:
                        result["status"] = "VALIDATION_FAILED"
                        failed += 1
                        print("VALIDATION FAILED")

                results.append(result)

                time.sleep(0.2)

    # Save the test summary
    fieldnames = [
        "workDate",
        "productId",
        "postharvestId",
        "requestedMovementType",
        "apiTotal",
        "recordsReceived",
        "actualMovementTypes",
        "countValidation",
        "typeValidation",
        "status",
        "error"
    ]

    with open(
        REPORT_FILE,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
            extrasaction="ignore"
        )

        writer.writeheader()
        writer.writerows(results)

    print("\n" + "=" * 65)
    print("FULL API TEST SUMMARY")
    print("=" * 65)
    print(f"Total requests:       {total_requests}")
    print(f"Successful requests:  {successful}")
    print(f"Failed requests:      {failed}")
    print(f"Count mismatches:     {count_mismatches}")
    print(f"Type mismatches:      {type_mismatches}")
    print(f"Total records:        {grand_total:,}")
    print(f"Summary report:       {REPORT_FILE}")
    print("=" * 65)


if __name__ == "__main__":
    run_test()
