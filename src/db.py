"""Uruchamianie zapytań z sql/queries.sql na bazie SQLite w pamięci."""

import re
import sqlite3

import pandas as pd

from src.config import FIRST_MONTH, LAST_MONTH, MIN_ORDERS, RETENTION_DAYS, SQL_FILE


def load_queries() -> dict[str, str]:
    parts = re.split(r"^-- name: (\w+)\s*$", SQL_FILE.read_text(encoding="utf-8"), flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def run_queries(
    orders: pd.DataFrame, items: pd.DataFrame, min_orders: int = MIN_ORDERS
) -> dict[str, pd.DataFrame]:
    """Zwraca wynik każdego zapytania. Opcjonalna kolumna in_scope zawęża analizę do filtrów."""
    params = {
        "min_orders": min_orders,
        "horizon": RETENTION_DAYS,
        "last_date": orders["purchase_date"].max(),
        "first_month": FIRST_MONTH,
        "last_month": LAST_MONTH,
    }
    con = sqlite3.connect(":memory:")
    try:
        for name, df in {"orders": orders, "items": items}.items():
            if "in_scope" not in df:
                df = df.assign(in_scope=1)
            df.to_sql(name, con, index=False)
        con.execute("CREATE INDEX ix_customer ON orders (customer_key, purchase_date)")
        con.execute("CREATE INDEX ix_items ON items (order_key)")

        results = {}
        for name, sql in load_queries().items():
            used = {k: v for k, v in params.items() if f":{k}" in sql}
            results[name] = pd.read_sql_query(sql, con, params=used)
        return results
    finally:
        con.close()
