"""Ścieżki i założenia analizy w jednym miejscu."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
SQL_FILE = ROOT / "sql" / "queries.sql"
README_FILE = ROOT / "README.md"

# Pełne miesiące w zbiorze: skrajne (2016 oraz od 09.2018) mają tylko pojedyncze zamówienia.
FIRST_MONTH = "2017-01"
LAST_MONTH = "2018-08"

RETENTION_DAYS = 180  # okno, w którym szukamy drugiego zakupu
MIN_ORDERS = 100  # minimalna próba, żeby pokazać stan w rankingu
ANOMALY_Z = 3.5  # próg odpornego z-score dla dziennej liczby zamówień
