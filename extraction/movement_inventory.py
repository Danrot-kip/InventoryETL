import os
import requests
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

API_URL = os.getenv("MOVEMENT_INVENTORY_API_URL")
API_TOKEN = os.getenv("API_TOKEN")

# First test: 1 December 2026
START_DATE = "2026-12-01"
END_DATE = "2026-12-01"

FARM_ID = "197"
WAREHOUSE_ID = "0"


def fetch_movement_inventory():

    if not API_URL:
        raise ValueError("Movement Inventory API URL is missing from .env")

    if not API_TOKEN:
        raise ValueError("API token is missing from .env")

    payload = {
        "PostharvestId": "202",
        "WarehouseId": WAREHOUSE_ID,
        "FarmId": FARM_ID,
        "StartDate": START_DATE,
        "EndDate": END_DATE,
        "MovementTypeId": "ep",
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

    print("Connecting to Movement Inventory API...")
    print(f"Workday: {START_DATE}")

    response = requests.post(
        API_URL,
        headers=headers,
        json=payload,
        timeout=(15, 120)
    )

    response.raise_for_status()

    data = response.json()

    if isinstance(data, dict):
        total_register = data.get("totalRegister", 0)
        records = data.get("listResult", [])
    elif isinstance(data, list):
        total_register = len(data)
        records = data
    else:
        raise ValueError("Unexpected API response format")

    print("\nAPI EXTRACTION SUCCESSFUL")
    print("-------------------------")
    print(f"API registered records: {total_register}")
    print(f"Records received: {len(records)}")

    if total_register != len(records):
        print("WARNING: API total and received record count differ.")

    if records:
        print("\nFIRST RECORD:")
        print(records[0])

    return records


if __name__ == "__main__":
    try:
        fetch_movement_inventory()
    except Exception as error:
        print("\nAPI EXTRACTION FAILED")
        print(error)