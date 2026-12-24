"""Testy: czyszczenie danych oraz zgodność zapytań SQL z niezależnym wyliczeniem w pandas."""

import pandas as pd
import pytest

from src.db import run_queries
from src.metrics import daily_anomalies, retention_summary, two_proportion_p, wilson_ci
from src.report import compute, render


@pytest.fixture(scope="module")
def results(tables):
    return run_queries(*tables[:2])


def test_grain_and_reconciliation(raw, tables):
    orders, items, _ = tables
    o = raw["orders"]
    kept = o[(o["order_status"] == "delivered") & o["order_delivered_customer_date"].notna()]
    assert orders["order_key"].is_unique
    assert len(orders) == len(kept)
    expected = raw["items"].loc[lambda d: d["order_id"].isin(kept["order_id"]), "price"].sum()
    assert items["price"].sum() == pytest.approx(expected)
    assert orders["gmv"].sum() == pytest.approx(expected)


def test_cleaning(tables):
    orders, items, quality = tables
    assert items["category"].notna().all() and "cat_11" in set(items["category"])
    assert (orders["handling_days"].dropna() >= 0).all()
    log = quality.set_index("problem")["rekordy"]
    assert log["Dostarczone, ale bez daty dostawy"] == 5
    assert log["Dodatkowe recenzje tego samego zamówienia"] > 0


def test_delay_by_state(tables, results):
    orders = tables[0]
    df = results["delay_by_state"].set_index("customer_state")
    expected = orders.groupby("customer_state")["is_late"].agg(["size", "sum"])
    expected = expected[expected["size"] >= 100]
    assert df["late_orders"].to_dict() == expected["sum"].to_dict()
    assert df["avg_late_pct"].iloc[0] == pytest.approx(100 * orders["is_late"].mean(), abs=0.01)


def test_category_pareto(tables, results):
    items = tables[1]
    df = results["category_pareto"]
    assert df["gmv"].sum() == pytest.approx(items["price"].sum(), abs=0.1)
    assert df["cumulative_gmv_pct"].is_monotonic_increasing
    assert df["cumulative_gmv_pct"].iloc[-1] == pytest.approx(100, abs=0.01)
    assert df["abc_class"].iloc[0] == "A"


def test_retention_matches_pandas(tables, results):
    orders = tables[0].sort_values(["purchase_ts", "order_key"])
    date = pd.to_datetime(orders["purchase_date"])
    first = orders.assign(date=date).drop_duplicates("customer_key")
    first = first[first["date"] <= date.max() - pd.Timedelta(days=180)]
    pairs = first.merge(orders.assign(next=date)[["customer_key", "next"]], on="customer_key")
    gap = (pairs["next"] - pairs["date"]).dt.days
    returned = pairs.loc[gap.between(1, 180), "customer_key"].nunique()
    df = results["retention_by_cohort"]
    assert df["customers"].sum() == len(first)
    assert df["returned"].sum() == returned > 0


def test_retention_keeps_full_history_when_filtered(tables):
    """Filtr nie może zamienić kolejnego zakupu klienta w jego 'pierwszy' zakup."""
    orders, items, _ = tables
    scoped = orders.assign(in_scope=(orders["purchase_date"] >= "2017-06-01").astype(int))
    df = run_queries(scoped, items)["retention_by_cohort"]
    first = orders.groupby("customer_key")["purchase_date"].min()
    limit = (pd.Timestamp(orders["purchase_date"].max()) - pd.Timedelta(days=180)).strftime("%Y-%m-%d")
    assert df["customers"].sum() == first.between("2017-06-01", limit).sum()


def test_monthly_trend(results):
    df = results["monthly_trend"]
    expected = (df["gmv"].pct_change() * 100).round(1)
    pd.testing.assert_series_equal(df["mom_pct"], expected, check_names=False, atol=0.11)


def test_anomaly_detects_planted_peak(tables):
    daily = daily_anomalies(tables[0]).set_index("date")
    assert daily["orders"].idxmax() == pd.Timestamp("2017-11-27")
    assert daily.loc["2017-11-27", "anomaly"]


def test_statistics():
    low, high = wilson_ci(10, 100)
    assert (low, high) == pytest.approx((5.52, 17.44), abs=0.01)
    assert two_proportion_p(50, 100, 50, 100) == pytest.approx(1)
    assert two_proportion_p(60, 100, 40, 100) == pytest.approx(0.00468, abs=1e-4)


def test_report_has_no_missing_numbers(tables):
    orders, items, _ = tables
    metrics = compute(orders, items)
    text = render(metrics)
    assert "nan" not in text.lower() and "None" not in text
    assert metrics["avoided_late"] >= 0 and metrics["freight_saving"] >= 0
    assert retention_summary(run_queries(orders, items)["retention_by_cohort"])["ci_low"].notna().all()
