"""Wykresy Plotly używane w notebooku i w dashboardzie."""

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def _style(fig: go.Figure, title: str, height: int = 420) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, x=0, xanchor="left", font=dict(size=17, color=INK)),
        font=dict(family="system-ui, -apple-system, Segoe UI, sans-serif", size=13, color=MUTED),
        plot_bgcolor="white",
        paper_bgcolor="white",
        height=height,
        margin=dict(l=10, r=30, t=90, b=10),
        bargap=0.35,
        separators=", ",
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom"),
    )
    fig.update_xaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, zeroline=False, automargin=True)
    return fig


def late_by_state(df: pd.DataFrame, top: int = 15) -> go.Figure:
    d = df.sort_values("late_pct", ascending=False).head(top).iloc[::-1]
    fig = go.Figure(
        go.Bar(
            x=d["late_pct"],
            y=d["customer_state"],
            orientation="h",
            marker=dict(color=BLUE, cornerradius=4),
            customdata=d[["orders", "late_orders", "share_of_late_pct", "seller_delay_pct"]].to_numpy(),
            hovertemplate=(
                "<b>%{y}</b>: %{x:.1f}% po terminie<br>"
                "%{customdata[1]:,} z %{customdata[0]:,} zamówień<br>"
                "Udział we wszystkich spóźnieniach: %{customdata[2]:.1f}%<br>"
                "Po spóźnionym nadaniu przez sprzedawcę: %{customdata[3]:.0f}%<extra></extra>"
            ),
        )
    )
    if len(df):
        avg = df["avg_late_pct"].iloc[0]
        fig.add_vline(x=avg, line=dict(color=INK, width=1.5))
        fig.add_annotation(
            x=avg, y=1.0, yref="paper", yanchor="bottom", showarrow=False,
            text=f"średnia {avg:.1f}%".replace(".", ","), font=dict(color=INK),
        )
    fig.update_xaxes(ticksuffix="%")
    fig.update_yaxes(showgrid=False)
    return _style(fig, "Odsetek dostaw po terminie według stanu klienta", height=520)


def score_by_delay(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure(
        go.Bar(
            x=df["bucket"].astype(str),
            y=df["avg_score"],
            marker=dict(color=BLUE, cornerradius=4),
            text=df["avg_score"],
            texttemplate="%{text:.2f}",
            textposition="outside",
            textfont=dict(color=INK),
            customdata=df[["orders", "bad_pct"]].to_numpy(),
            hovertemplate=(
                "<b>%{x}</b><br>Średnia ocena: %{y:.2f}<br>"
                "Oceny 1–2: %{customdata[1]:.1f}%<br>Zamówienia: %{customdata[0]:,}<extra></extra>"
            ),
        )
    )
    fig.update_yaxes(range=[0, 5.4], tickvals=[0, 1, 2, 3, 4, 5])
    fig.update_xaxes(title="Dostawa względem obiecanego terminu", showgrid=False)
    return _style(fig, "Średnia ocena zamówienia a termin dostawy")


def category_pareto(df: pd.DataFrame, top: int = 15) -> go.Figure:
    d = df.sort_values("gmv", ascending=False).head(top).iloc[::-1]
    fig = make_subplots(
        rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.06,
        subplot_titles=("GMV, mln BRL", "Udział frachtu w koszyku, %"),
    )
    fig.add_trace(
        go.Bar(
            x=d["gmv"] / 1e6, y=d["category"], orientation="h",
            marker=dict(color=BLUE, cornerradius=4),
            customdata=d[["abc_class", "cumulative_gmv_pct"]].to_numpy(),
            hovertemplate=(
                "<b>%{y}</b> (klasa %{customdata[0]})<br>GMV: %{x:.2f} mln BRL<br>"
                "Narastająco: %{customdata[1]:.1f}%<extra></extra>"
            ),
        ),
        row=1, col=1,
    )
    fig.add_trace(
        go.Bar(
            x=d["freight_share_pct"], y=d["category"], orientation="h",
            marker=dict(color=ORANGE, cornerradius=4),
            hovertemplate="<b>%{y}</b><br>Fracht: %{x:.1f}% koszyka<extra></extra>",
        ),
        row=1, col=2,
    )
    fig.update_yaxes(showgrid=False)
    _style(fig, f"{len(d)} największych kategorii: sprzedaż i koszt dostawy", height=540)
    return fig.update_layout(showlegend=False)


def retention_by_first_delivery(summary: pd.DataFrame) -> go.Figure:
    d = summary.dropna(subset=["return_pct"])
    fig = go.Figure(
        go.Scatter(
            x=d["return_pct"],
            y=d["first_delivery"],
            mode="markers+text",
            marker=dict(color=BLUE, size=13),
            text=d["return_pct"],
            texttemplate="%{text:.2f}%",
            textposition="top center",
            textfont=dict(color=INK),
            error_x=dict(
                type="data", symmetric=False, color=BLUE, thickness=2, width=6,
                array=d["ci_high"] - d["return_pct"],
                arrayminus=d["return_pct"] - d["ci_low"],
            ),
            customdata=d[["customers", "returned"]].to_numpy(),
            hovertemplate=(
                "<b>Pierwsza dostawa %{y}</b><br>Wróciło: %{x:.2f}%<br>"
                "%{customdata[1]:,} z %{customdata[0]:,} klientów<extra></extra>"
            ),
        )
    )
    fig.update_xaxes(ticksuffix="%", rangemode="tozero")
    fig.update_yaxes(type="category", range=[-0.6, 1.6], showgrid=False)
    return _style(fig, "Klienci z drugim zakupem w 180 dni, z 95% przedziałem ufności", height=300)


def retention_by_cohort(cohorts: pd.DataFrame, min_customers: int = 30) -> go.Figure:
    d = cohorts.groupby("cohort_month", as_index=False).agg(
        customers=("customers", "sum"), return_pct=("cohort_return_pct", "first")
    )
    d = d[d["customers"] >= min_customers]  # w kohortach po 1–2 osoby odsetek nic nie znaczy
    fig = go.Figure(
        go.Scatter(
            x=d["cohort_month"], y=d["return_pct"], mode="lines+markers",
            line=dict(color=BLUE, width=2), marker=dict(size=8),
            customdata=d[["customers"]].to_numpy(),
            hovertemplate=(
                "<b>%{x}</b><br>Wróciło: %{y:.2f}%<br>"
                "Nowi klienci: %{customdata[0]:,}<extra></extra>"
            ),
        )
    )
    fig.update_xaxes(title="Miesiąc pierwszego zakupu", type="category", showgrid=False)
    fig.update_yaxes(ticksuffix="%", rangemode="tozero")
    return _style(fig, "Odsetek powracających klientów według kohorty", height=360)


def daily_orders(daily: pd.DataFrame) -> go.Figure:
    peaks = daily[daily["anomaly"]]
    fig = go.Figure(
        [
            go.Scatter(
                x=daily["date"], y=daily["orders"], name="zamówienia dziennie", mode="lines",
                line=dict(color=BLUE, width=1.5),
            ),
            go.Scatter(
                x=daily["date"], y=daily["trend"], name="mediana 28-dniowa", mode="lines",
                line=dict(color=INK, width=2),
            ),
            go.Scatter(
                x=peaks["date"], y=peaks["orders"], name="anomalia", mode="markers",
                marker=dict(color=ORANGE, size=10, line=dict(color="white", width=2)),
            ),
        ]
    )
    if len(peaks):
        top = peaks.loc[peaks["orders"].idxmax()]
        fig.add_annotation(
            x=top["date"], y=top["orders"], text=f"{top['date']:%d.%m.%Y}: {top['orders']}",
            showarrow=False, xanchor="left", xshift=10, font=dict(color=INK),
        )
    fig.update_layout(hovermode="x unified")
    fig.update_yaxes(rangemode="tozero")
    fig.update_xaxes(showgrid=False)
    return _style(fig, "Dzienna liczba zamówień i wykryte anomalie")


def monthly_sales_and_delay(df: pd.DataFrame) -> go.Figure:
    mom = [f"{v:+.1f}%".replace(".", ",") if pd.notna(v) else "brak" for v in df["mom_pct"]]
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.14,
        subplot_titles=("GMV, mln BRL", "Dostawy po terminie, %"),
    )
    fig.add_trace(
        go.Bar(
            x=df["month"], y=df["gmv"] / 1e6, marker=dict(color=BLUE, cornerradius=4),
            customdata=list(zip(mom, df["demand_flag"])),
            hovertemplate=(
                "<b>%{x}</b><br>GMV: %{y:.2f} mln BRL<br>"
                "Zmiana m/m: %{customdata[0]}<br>Popyt: %{customdata[1]}<extra></extra>"
            ),
        ),
        row=1, col=1,
    )
    fig.add_trace(
        go.Scatter(
            x=df["month"], y=df["late_pct"], mode="lines+markers",
            line=dict(color=ORANGE, width=2), marker=dict(size=8),
            hovertemplate="<b>%{x}</b><br>Po terminie: %{y:.1f}%<extra></extra>",
        ),
        row=2, col=1,
    )
    fig.update_xaxes(type="category", showgrid=False)
    fig.update_yaxes(rangemode="tozero")
    _style(fig, "Miesięczna sprzedaż i terminowość dostaw", height=560)
    return fig.update_layout(showlegend=False)
