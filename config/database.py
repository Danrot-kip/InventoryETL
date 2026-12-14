
import os
import pyodbc
from dotenv import load_dotenv

load_dotenv()

DB_SERVER = os.getenv("DB_SERVER")
DB_NAME = os.getenv("DB_NAME")
DB_DRIVER = os.getenv("DB_DRIVER")
DB_TRUST_CERTIFICATE = os.getenv("DB_TRUST_CERTIFICATE", "yes")


def get_connection():
    connection_string = (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER};"
        f"DATABASE={DB_NAME};"
        "Trusted_Connection=yes;"
        f"TrustServerCertificate={DB_TRUST_CERTIFICATE};"
    )

    return pyodbc.connect(connection_string)


if __name__ == "__main__":
    try:
        connection = get_connection()
        print("SQL SERVER CONNECTION SUCCESSFUL")
        print(f"Server: {DB_SERVER}")
        print(f"Database: {DB_NAME}")
        connection.close()

    except Exception as error:
        print("SQL SERVER CONNECTION FAILED")
        print(error)

def get_staging_connection():
    connection_string = (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER};"
        "DATABASE=fdim_Staging;"
        "Trusted_Connection=yes;"
        f"TrustServerCertificate={DB_TRUST_CERTIFICATE};"
    )
    return pyodbc.connect(connection_string)
