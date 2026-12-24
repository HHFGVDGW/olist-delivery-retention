"""Wskaźniki i proste statystyki wspólne dla notebooka, dashboardu i README."""

import math

import pandas as pd

from src.config import ANOMALY_Z

DELAY_LABELS = [
    "8+ dni przed",
    "1–7 dni przed",
    "w dniu terminu",
    "1–3 dni po",
    "4–7 dni po",
    "8+ dni po",
]


def score_by_delay(orders: pd.DataFrame) -> pd.DataFrame:
    """Średnia ocena i odsetek ocen 1–2 w przedziałach opóźnienia."""
    rated = orders.dropna(subset=["review_score"])
    bins = [-math.inf, -8, -1, 0, 3, 7, math.inf]
    bucket = pd.cut(rated["delay_days"], bins=bins, labels=DELAY_LABELS)
    return (
        rated.assign(bucket=bucket, bad=rated["review_score"] <= 2)
        .groupby("bucket", observed=False)
        .agg(orders=("order_key", "size"), avg_score=("review_score", "mean"), bad_pct=("bad", "mean"))
        .assign(bad_pct=lambda d: d["bad_pct"] * 100)
        .reset_index()
    )


def daily_anomalies(orders: pd.DataFrame, z: float = ANOMALY_Z) -> pd.DataFrame:
    """Odporny z-score względem 28-dniowej mediany.

    Mediana i MAD zamiast średniej i odchylenia: sam szczyt nie zawyża progu, który ma go wykryć.
    """
    daily = orders.groupby("purchase_date").size()
    daily.index = pd.to_datetime(daily.index)
    daily = daily.asfreq("D", fill_value=0).rename("orders").to_frame()
    daily["trend"] = daily["orders"].rolling(28, center=True, min_periods=14).median()
    residual = daily["orders"] - daily["trend"]
    mad = residual.abs().rolling(28, center=True, min_periods=14).median()
    daily["z"] = 0.6745 * residual / mad.where(mad > 0)
    daily["anomaly"] = daily["z"].abs() > z
    return daily.rename_axis("date").reset_index()


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% przedział ufności dla odsetka, w procentach."""
    if n == 0:
        return math.nan, math.nan
    p = successes / n
    centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    return 100 * (centre - half), 100 * (centre + half)


def two_proportion_p(x1: int, n1: int, x2: int, n2: int) -> float:
    """Dwustronna wartość p testu z dla dwóch odsetków."""
    if min(n1, n2) == 0:
        return math.nan
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    return math.erfc(abs(x1 / n1 - x2 / n2) / se / math.sqrt(2)) if se else math.nan


def retention_summary(cohorts: pd.DataFrame) -> pd.DataFrame:
    """Powroty klientów po pierwszej dostawie w terminie i po terminie, z przedziałem ufności."""
    out = cohorts.groupby("first_delivery")[["customers", "returned"]].sum()
    out = out.reindex(["w terminie", "po terminie"], fill_value=0)
    out["return_pct"] = 100 * out["returned"] / out["customers"].where(out["customers"] > 0)
    ci = [wilson_ci(r.returned, r.customers) for r in out.itertuples()]
    out["ci_low"], out["ci_high"] = zip(*ci)
    return out.reset_index()
