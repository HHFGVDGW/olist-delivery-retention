"""Małe SYNTETYCZNE pliki o schemacie Olist, z celowo wstawionymi błędami. Służą tylko testom."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import RAW_FILES, load_raw, prepare  # noqa: E402


def make_raw(out: Path, n: int = 6000, seed: int = 7) -> None:
    rng = np.random.default_rng(seed)
    oid = [f"o{i:05d}" for i in range(n)]
    days = rng.integers(0, 600, n)
    days[:150] = 326  # sztuczny szczyt sprzedaży jednego dnia
    bought = pd.Timestamp("2017-01-05") + pd.to_timedelta(days * 86400 + rng.integers(0, 86400, n), "s")
    shipped = bought + pd.to_timedelta(rng.gamma(2, 1.5, n), "D")
    delivered = shipped + pd.to_timedelta(rng.gamma(3, 3.2, n), "D")
    estimated = (bought + pd.to_timedelta(rng.integers(12, 32, n), "D")).normalize()
    late = delivered.normalize() > estimated

    orders = pd.DataFrame(
        {
            "order_id": oid,
            "customer_id": [f"c{i:05d}" for i in range(n)],
            "order_status": np.where(rng.random(n) < 0.03, "canceled", "delivered"),
            "order_purchase_timestamp": bought.floor("s"),
            "order_approved_at": bought.floor("s"),
            "order_delivered_carrier_date": shipped.floor("s"),
            "order_delivered_customer_date": delivered.floor("s"),
            "order_estimated_delivery_date": estimated,
        }
    )
    orders.loc[10:14, "order_status"] = "delivered"
    orders.loc[10:14, "order_delivered_customer_date"] = pd.NaT
    orders.loc[20:24, "order_delivered_carrier_date"] = bought[20:25].floor("s") - pd.Timedelta(days=1)

    customers = pd.DataFrame(
        {
            "customer_id": orders["customer_id"],
            "customer_unique_id": [f"u{x:05d}" for x in rng.integers(0, int(n * 0.9), n)],
            "customer_state": rng.choice(["SP", "RJ", "MG", "BA", "RS", "CE", "AC"], n,
                                         p=[0.42, 0.14, 0.13, 0.12, 0.1, 0.085, 0.005]),
        }
    )
    n_items = rng.choice([1, 2, 3], n, p=[0.85, 0.1, 0.05])
    idx = np.repeat(np.arange(n), n_items)
    items = pd.DataFrame(
        {
            "order_id": np.array(oid)[idx],
            "order_item_id": 1,
            "product_id": [f"p{x:03d}" for x in rng.integers(0, 200, len(idx))],
            "seller_id": [f"s{x:02d}" for x in rng.integers(0, 40, len(idx))],
            "shipping_limit_date": (bought[idx] + pd.Timedelta(days=5)).floor("s"),
            "price": rng.lognormal(4.4, 0.8, len(idx)).round(2),
            "freight_value": rng.gamma(4, 5, len(idx)).round(2),
        }
    )
    names = [f"cat_{i}" for i in range(12)]
    products = pd.DataFrame(
        {"product_id": [f"p{x:03d}" for x in range(200)],
         "product_category_name": [None if x % 40 == 0 else names[x % 12] for x in range(200)]}
    )
    translation = pd.DataFrame(
        {"product_category_name": names[:-1],
         "product_category_name_english": [f"category_{i}" for i in range(11)]}
    )
    score = np.where(late, rng.choice([1, 2, 3, 4, 5], n, p=[0.45, 0.1, 0.12, 0.13, 0.2]),
                     rng.choice([1, 2, 3, 4, 5], n, p=[0.07, 0.03, 0.08, 0.2, 0.62]))
    reviews = pd.DataFrame(
        {"review_id": oid, "order_id": oid, "review_score": score,
         "review_answer_timestamp": (delivered + pd.Timedelta(days=2)).floor("s")}
    ).iloc[60:]
    newer = reviews.head(5).assign(
        review_score=3, review_answer_timestamp=lambda d: d["review_answer_timestamp"] + pd.Timedelta(days=9)
    )
    frames = {
        "orders": orders, "items": items, "customers": customers, "products": products,
        "reviews": pd.concat([newer, reviews]), "translation": translation,
        "sellers": pd.DataFrame({"seller_id": [f"s{x:02d}" for x in range(40)], "seller_state": "SP"}),
    }
    for key, df in frames.items():
        df.to_csv(out / RAW_FILES[key], index=False,
                  encoding="utf-8-sig" if key == "translation" else "utf-8")


@pytest.fixture(scope="session")
def raw(tmp_path_factory):
    path = tmp_path_factory.mktemp("raw")
    make_raw(path)
    return load_raw(path)


@pytest.fixture(scope="session")
def tables(raw):
    return prepare(raw)
