"""Dashboard Olist. Uruchomienie: streamlit run app.py"""

import pandas as pd
import streamlit as st

from src import charts
from src.config import FIRST_MONTH, LAST_MONTH, PROCESSED_DIR, RETENTION_DAYS
from src.data import load_processed
from src.db import run_queries
from src.metrics import daily_anomalies, retention_summary, score_by_delay

st.set_page_config(page_title="Olist: dostawy i retencja", page_icon="📦", layout="wide")


@st.cache_data
def get_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    orders, items = load_processed()
    orders["month"] = orders["purchase_date"].str[:7]
    return orders, items


def apply_filters(
    period: tuple[str, str], states: tuple[str, ...], categories: tuple[str, ...]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Oznacza rekordy kolumną in_scope. Nie usuwa ich, bo retencja wymaga pełnej historii klienta."""
    orders, items = get_data()
    items_mask = items["category"].isin(categories) if categories else pd.Series(True, items.index)
    orders_mask = orders["month"].between(*period)
    if states:
        orders_mask &= orders["customer_state"].isin(states)
    if categories:
        orders_mask &= orders["order_key"].isin(items.loc[items_mask, "order_key"])
    items_mask &= items["order_key"].isin(orders.loc[orders_mask, "order_key"])
    return (
        orders.assign(in_scope=orders_mask.astype(int)),
        items.assign(in_scope=items_mask.astype(int)),
    )


@st.cache_data(max_entries=10, show_spinner="Liczę…")
def get_results(period: tuple[str, str], states: tuple[str, ...], categories: tuple[str, ...]):
    orders, items = apply_filters(period, states, categories)
    results = run_queries(orders, items, min_orders=30)
    return orders[orders["in_scope"] == 1], items[items["in_scope"] == 1], results


def fmt(x: float, digits: int = 0, suffix: str = "") -> str:
    if pd.isna(x):
        return "brak danych"
    return f"{x:,.{digits}f}".replace(",", "\u00a0").replace(".", ",") + suffix


def show(fig) -> None:
    st.plotly_chart(fig, theme=None, config={"displayModeBar": False})


def table(df: pd.DataFrame, name: str) -> None:
    with st.expander("Tabela danych"):
        st.dataframe(df, hide_index=True)
        st.download_button(
            "Pobierz CSV", df.to_csv(index=False).encode("utf-8-sig"), f"{name}.csv", "text/csv"
        )


if not (PROCESSED_DIR / "orders.csv.gz").exists():
    st.error("Brak danych w data/processed. Uruchom najpierw: python -m src.data")
    st.stop()

all_orders, all_items = get_data()

# --- Filtry ---
with st.sidebar:
    st.header("Filtry")
    months = sorted(m for m in all_orders["month"].unique() if FIRST_MONTH <= m <= LAST_MONTH)
    selected_period = st.select_slider(
        "Miesiąc zakupu", options=months, value=(months[0], months[-1])
    )
    selected_states = st.multiselect(
        "Stan klienta", sorted(all_orders["customer_state"].unique()), placeholder="Wszystkie"
    )
    selected_categories = st.multiselect(
        "Kategoria produktu", sorted(all_items["category"].unique()), placeholder="Wszystkie"
    )
    st.caption(
        "Dane: Brazilian E-Commerce Public Dataset by Olist (CC BY-NC-SA 4.0). "
        "Tylko zamówienia dostarczone."
    )

orders, items, res = get_results(
    tuple(selected_period), tuple(selected_states), tuple(selected_categories)
)

st.title("Olist: dostawy, sprzedaż i retencja")

if orders.empty:
    st.warning("Brak zamówień dla wybranych filtrów. Poszerz zakres.")
    st.stop()

# --- KPI ---
gmv = items["price"].sum()
retention = retention_summary(res["retention_by_cohort"])
observed = retention["customers"].sum()
return_pct = 100 * retention["returned"].sum() / observed if observed else float("nan")

kpis = st.columns(6)
kpis[0].metric("Zamówienia", fmt(len(orders)))
kpis[1].metric("GMV, mln BRL", fmt(gmv / 1e6, 2), help="Suma cen produktów bez frachtu")
kpis[2].metric("Średni koszyk, BRL", fmt(gmv / len(orders), 0))
kpis[3].metric("Po terminie", fmt(100 * orders["is_late"].mean(), 1, "%"))
kpis[4].metric("Średnia ocena", fmt(orders["review_score"].mean(), 2))
kpis[5].metric(
    f"Powroty w {RETENTION_DAYS} dni",
    fmt(return_pct, 2, "%"),
    help="Liczone tylko dla klientów, których można było obserwować przez pełne okno",
)

# --- Pytania biznesowe ---
delivery, category, returning, season = st.tabs(["Dostawy", "Kategorie", "Retencja", "Sezonowość"])

with delivery:
    left, right = st.columns(2)
    with left:
        if res["delay_by_state"].empty:
            st.info("Żaden stan nie ma co najmniej 30 zamówień w tym zakresie.")
        else:
            show(charts.late_by_state(res["delay_by_state"]))
    with right:
        show(charts.score_by_delay(score_by_delay(orders)))
    table(res["delay_by_state"], "opoznienia_wg_stanu")

with category:
    show(charts.category_pareto(res["category_pareto"]))
    table(res["category_pareto"], "kategorie_pareto")

with returning:
    if observed == 0:
        st.info(f"W tym zakresie nie ma klientów z pełnym oknem {RETENTION_DAYS} dni obserwacji.")
    else:
        show(charts.retention_by_first_delivery(retention))
        show(charts.retention_by_cohort(res["retention_by_cohort"]))
        table(res["retention_by_cohort"], "retencja_kohorty")

with season:
    show(charts.monthly_sales_and_delay(res["monthly_trend"]))
    show(charts.daily_orders(daily_anomalies(orders)))
    table(res["monthly_trend"], "trend_miesieczny")
