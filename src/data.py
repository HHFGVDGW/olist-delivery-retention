"""Wczytanie surowych plików Olist, czyszczenie i inżynieria cech.

Użycie: python -m src.data
"""

from pathlib import Path

import pandas as pd

from src.config import PROCESSED_DIR, RAW_DIR

RAW_FILES = {
    "orders": "olist_orders_dataset.csv",
    "items": "olist_order_items_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "translation": "product_category_name_translation.csv",
}
ORDER_DATES = [
    "order_purchase_timestamp",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]


def load_raw(raw_dir: Path = RAW_DIR) -> dict[str, pd.DataFrame]:
    missing = [name for name in RAW_FILES.values() if not (raw_dir / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"Brak plików w {raw_dir}: {', '.join(missing)}. "
            "Pobierz zbiór: https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce"
        )
    # utf-8-sig usuwa BOM z pliku tłumaczeń
    return {k: pd.read_csv(raw_dir / f, encoding="utf-8-sig") for k, f in RAW_FILES.items()}


def upper_fence(s: pd.Series, k: float = 3.0) -> float:
    """Górna granica Tukeya; k=3 oznacza tylko skrajne odstępstwa."""
    q1, q3 = s.quantile([0.25, 0.75])
    return q3 + k * (q3 - q1)


def prepare(raw: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Zwraca (orders, items, quality): dwie tabele analityczne i log jakości danych."""
    log: list[tuple[str, int, str]] = []

    # --- Zamówienia: tylko dostarczone, z kompletem dat ---
    orders = raw["orders"].drop_duplicates("order_id").copy()
    for col in ORDER_DATES:
        orders[col] = pd.to_datetime(orders[col], errors="coerce")

    not_delivered = orders["order_status"] != "delivered"
    log.append(("Zamówienia o statusie innym niż delivered", int(not_delivered.sum()), "usunięte"))
    orders = orders[~not_delivered]

    no_date = orders["order_delivered_customer_date"].isna()
    log.append(("Dostarczone, ale bez daty dostawy", int(no_date.sum()), "usunięte"))
    orders = orders[~no_date]

    # --- Pozycje: kategorie po angielsku, braki jako jawna kategoria ---
    products = raw["products"].merge(raw["translation"], on="product_category_name", how="left")
    products["category"] = (
        products["product_category_name_english"]
        .fillna(products["product_category_name"])  # kategorie bez tłumaczenia
        .fillna("unknown")
    )
    items = (
        raw["items"]
        .loc[lambda d: d["order_id"].isin(orders["order_id"])]
        .merge(products[["product_id", "category"]], on="product_id", how="left")
        .merge(raw["sellers"][["seller_id", "seller_state"]], on="seller_id", how="left")
        .rename(columns={"freight_value": "freight"})
    )
    items["category"] = items["category"].fillna("unknown")
    items["shipping_limit_date"] = pd.to_datetime(items["shipping_limit_date"], errors="coerce")
    log.append(
        ("Pozycje bez kategorii", int((items["category"] == "unknown").sum()), "kategoria 'unknown'")
    )
    price_cap = upper_fence(items["price"])
    log.append(
        (
            f"Pozycje o skrajnej cenie (> {price_cap:.0f} BRL)",
            int((items["price"] > price_cap).sum()),
            "zostawione: to realny przychód",
        )
    )

    # --- Recenzje: ostatnia ocena na zamówienie ---
    reviews = raw["reviews"].loc[lambda d: d["order_id"].isin(orders["order_id"])]
    n_dup = int(reviews.duplicated("order_id").sum())
    log.append(("Dodatkowe recenzje tego samego zamówienia", n_dup, "zostaje najnowsza"))
    reviews = (
        reviews.assign(ts=pd.to_datetime(reviews["review_answer_timestamp"], errors="coerce"))
        .sort_values("ts")
        .drop_duplicates("order_id", keep="last")
    )

    # --- Tabela zamówień ---
    per_order = items.groupby("order_id").agg(
        gmv=("price", "sum"), freight=("freight", "sum"), shipping_limit=("shipping_limit_date", "max")
    )
    orders = (
        orders.merge(raw["customers"], on="customer_id", how="left", validate="one_to_one")
        .merge(per_order, on="order_id", how="inner")
        .merge(reviews[["order_id", "review_score"]], on="order_id", how="left")
        .sort_values(["order_purchase_timestamp", "order_id"])
        .reset_index(drop=True)
    )
    log.append(
        ("Zamówienia bez oceny", int(orders["review_score"].isna().sum()), "pominięte w średnich ocen")
    )

    bought = orders["order_purchase_timestamp"]
    shipped = orders["order_delivered_carrier_date"]
    delivered = orders["order_delivered_customer_date"]

    # Termin to dzień kalendarzowy, więc porównujemy daty bez godzin.
    delay = (delivered.dt.normalize() - orders["order_estimated_delivery_date"].dt.normalize()).dt.days
    delivery_days = (delivered - bought).dt.total_seconds() / 86400
    handling_days = (shipped - bought).dt.total_seconds() / 86400
    transit_days = (delivered - shipped).dt.total_seconds() / 86400

    bad_sequence = (handling_days < 0) | (transit_days < 0)
    log.append(("Niemożliwa kolejność dat wysyłki", int(bad_sequence.sum()), "etapy ustawione na brak"))
    slow_cap = upper_fence(delivery_days)
    log.append(
        (
            f"Skrajnie długie dostawy (> {slow_cap:.0f} dni)",
            int((delivery_days > slow_cap).sum()),
            "zostawione, raportujemy mediany",
        )
    )

    # Krótkie klucze liczbowe zamiast 32-znakowych hashy zmniejszają plik kilkukrotnie.
    orders["order_key"] = range(1, len(orders) + 1)
    orders_out = pd.DataFrame(
        {
            "order_key": orders["order_key"],
            "customer_key": pd.factorize(orders["customer_unique_id"])[0] + 1,
            "purchase_ts": bought.dt.strftime("%Y-%m-%d %H:%M:%S"),
            "purchase_date": bought.dt.strftime("%Y-%m-%d"),
            "customer_state": orders["customer_state"],
            "gmv": orders["gmv"].round(2),
            "freight": orders["freight"].round(2),
            "delivery_days": delivery_days.round(1),
            "handling_days": handling_days.mask(bad_sequence).round(1),
            "transit_days": transit_days.mask(bad_sequence).round(1),
            "delay_days": delay,
            "is_late": (delay > 0).astype(int),
            "seller_missed_handover": (shipped > orders["shipping_limit"]).astype(int),
            "review_score": orders["review_score"],
        }
    )
    items_out = items.merge(orders[["order_id", "order_key"]], on="order_id")[
        ["order_key", "category", "seller_state", "price", "freight"]
    ]
    quality = pd.DataFrame(log, columns=["problem", "rekordy", "decyzja"])
    return orders_out, items_out, quality


def save_processed(orders: pd.DataFrame, items: pd.DataFrame, out_dir: Path = PROCESSED_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    orders.to_csv(out_dir / "orders.csv.gz", index=False)
    items.to_csv(out_dir / "items.csv.gz", index=False)


def load_processed(out_dir: Path = PROCESSED_DIR) -> tuple[pd.DataFrame, pd.DataFrame]:
    return pd.read_csv(out_dir / "orders.csv.gz"), pd.read_csv(out_dir / "items.csv.gz")


if __name__ == "__main__":
    orders_df, items_df, quality_df = prepare(load_raw())
    save_processed(orders_df, items_df)
    print(quality_df.to_string(index=False))
    print(f"\nZapisano {len(orders_df):,} zamówień i {len(items_df):,} pozycji w {PROCESSED_DIR}")
