from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
SQL_FILE = ROOT / "sql" / "queries.sql"
README_FILE = ROOT / "README.md"

FIRST_MONTH = "2017-01"
LAST_MONTH = "2018-08"

RETENTION_DAYS = 180
MIN_ORDERS = 100
ANOMALY_Z = 3.5
