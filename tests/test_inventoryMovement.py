
import os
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


def fetch_movement_inventory(session, movement_type):

    payload = {
        "PostharvestId": "202",
        "WarehouseId": WAREHOUSE_ID,
        "FarmId": FARM_ID,
        "StartDate": START_DATE,
        "EndDate": END_DATE,
        "MovementTypeId": movement_type,
        "IsOwn": "0",
        "Usuario": "",
        "ProductId": "1",
        "IsDDRMP": False
    }

    headers = {
        "authorizationToken": API_TOKEN.strip(),
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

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

    return total, records


if __name__ == "__main__":

    if not API_URL or not API_TOKEN:
        raise ValueError("API URL or token is missing from .env")

    grand_total = 0

    print("MOVEMENT INVENTORY - MOVEMENT TYPE TEST")
    print("=" * 50)
    print(f"Workday: {START_DATE}")
    print("Product: ROSES")
    print("Postharvest ID: 202")
    print("=" * 50)

    with requests.Session() as session:

        for movement_type in MOVEMENT_TYPES:

            print(f"\nTesting movement type: {movement_type}")

            try:
                total, records = fetch_movement_inventory(
                    session,
                    movement_type
                )

                grand_total += len(records)

                print(f"API total: {total:,}")
                print(f"Records received: {len(records):,}")

                if total != len(records):
                    print("WARNING: Record counts do not match.")

            except Exception as error:
                print(f"FAILED: {movement_type}")
                print(error)
                break

    print("\n" + "=" * 50)
    print(f"TOTAL RECORDS RECEIVED: {grand_total:,}")
    print("MOVEMENT TYPE TEST FINISHED")

import os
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


def fetch_movement_inventory(session, movement_type):

    payload = {
        "PostharvestId": "202",
        "WarehouseId": WAREHOUSE_ID,
        "FarmId": FARM_ID,
        "StartDate": START_DATE,
        "EndDate": END_DATE,
        "MovementTypeId": movement_type,
        "IsOwn": "0",
        "Usuario": "",
        "ProductId": "1",
        "IsDDRMP": False
    }

    headers = {
        "authorizationToken": API_TOKEN.strip(),
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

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

    return total, records


if __name__ == "__main__":

    if not API_URL or not API_TOKEN:
        raise ValueError("API URL or token is missing from .env")

    grand_total = 0

    print("MOVEMENT INVENTORY - MOVEMENT TYPE TEST")
    print("=" * 50)
    print(f"Workday: {START_DATE}")
    print("Product: ROSES")
    print("Postharvest ID: 202")
    print("=" * 50)

    with requests.Session() as session:

        for movement_type in MOVEMENT_TYPES:

            print(f"\nTesting movement type: {movement_type}")

            try:
                total, records = fetch_movement_inventory(
                    session,
                    movement_type
                )

                grand_total += len(records)

                print(f"API total: {total:,}")
                print(f"Records received: {len(records):,}")

                if total != len(records):
                    print("WARNING: Record counts do not match.")

            except Exception as error:
                print(f"FAILED: {movement_type}")
                print(error)
                break

    print("\n" + "=" * 50)
    print(f"TOTAL RECORDS RECEIVED: {grand_total:,}")
    print("MOVEMENT TYPE TEST FINISHED")
