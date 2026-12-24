"""Wylicza sekcję Business Impact z danych i wstawia ją do README.md.

Użycie: python -m src.report
Dzięki temu żadna liczba w README nie jest wpisana ręcznie.
"""

import re

import pandas as pd

from src.config import README_FILE, RETENTION_DAYS
from src.data import load_processed
from src.db import run_queries
from src.metrics import daily_anomalies, retention_summary, two_proportion_p

START, END = "<!-- IMPACT:START -->", "<!-- IMPACT:END -->"

# Założenia scenariuszy: jawne i łatwe do podważenia na rozmowie.
RETENTION_UPLIFT_PP = 1.0  # o tyle punktów procentowych rośnie odsetek powrotów
WORST_MONTHS = 3


def num(x: float, digits: int = 0) -> str:
    if pd.isna(x):
        return "[…]"
    return f"{x:,.{digits}f}".replace(",", "\u00a0").replace(".", ",")


def compute(orders: pd.DataFrame, items: pd.DataFrame) -> dict:
    res = run_queries(orders, items)
    m: dict = {
        "orders": len(orders),
        "gmv": items["price"].sum(),
        "late_pct": 100 * orders["is_late"].mean(),
    }

    # 1. Opóźnienia: stany z segmentu "priorytet" sprowadzone do średniej krajowej
    states = res["delay_by_state"]
    priority = states[states["segment"] == "priorytet"]
    biggest = states.iloc[0]
    excess = (priority["late_orders"] - priority["orders"] * orders["is_late"].mean()).sum()
    late = orders[orders["is_late"] == 1]
    rated = orders.dropna(subset=["review_score"])
    by_late = rated.assign(bad=rated["review_score"] <= 2).groupby("is_late")
    score, bad = by_late["review_score"].mean(), by_late["bad"].mean()
    m |= {
        "score_ok": score[0],
        "score_late": score[1],
        "bad_ok": 100 * bad[0],
        "bad_late": 100 * bad[1],
        "seller_delay": 100 * late["seller_missed_handover"].mean(),
        "days_early": -orders["delay_days"].median(),
        "priority": " i ".join(
            f"{r.customer_state} ({num(r.late_pct, 1)}%)" for r in priority.itertuples()
        ),
        "priority_share": 100 * priority["late_orders"].sum() / len(late),
        "big_state": biggest["customer_state"],
        "big_late": biggest["late_pct"],
        "big_seller": biggest["seller_delay_pct"],
        "avoided_state": excess,
        "avoided_bad": excess * (bad[1] - bad[0]),
    }

    # 2. Kategorie: sprowadzenie frachtu powyżej mediany klasy A do tej mediany
    cat = res["category_pareto"]
    a = cat[cat["abc_class"] == "A"]
    target = a["freight_share_pct"].median() / 100
    costly = a[a["freight_share_pct"] / 100 > target].sort_values("freight_share_pct", ascending=False)
    m |= {
        "n_cat": len(cat),
        "n_a": len(a),
        "a_share": 100 * a["gmv"].sum() / cat["gmv"].sum(),
        "freight_median": 100 * target,
        "costly": ", ".join(f"`{c}` ({num(s, 1)}%)" for c, s in
                            costly[["category", "freight_share_pct"]].head(3).itertuples(index=False)),
        "worst_rated": a.loc[a["avg_score"].idxmin(), "category"],
        "worst_rated_score": a["avg_score"].min(),
        "freight_saving": (costly["freight"] - costly["gmv"] * target / (1 - target)).sum(),
    }

    # 3. Retencja
    s = retention_summary(res["retention_by_cohort"]).set_index("first_delivery")
    ok, bad_first = s.loc["w terminie"], s.loc["po terminie"]
    customers = s["customers"].sum()
    m |= {
        "return_all": 100 * s["returned"].sum() / customers,
        "return_ok": ok["return_pct"],
        "return_late": bad_first["return_pct"],
        "p_value": two_proportion_p(
            ok["returned"], ok["customers"], bad_first["returned"], bad_first["customers"]
        ),
        "extra_gmv": customers * RETENTION_UPLIFT_PP / 100 * m["gmv"] / len(orders),
    }

    # 4. Sezonowość: najgorsze miesiące sprowadzone do mediany miesięcznej
    month = res["monthly_trend"]
    worst = month.nlargest(WORST_MONTHS, "late_pct")
    peak = month.loc[month["gmv"].idxmax()]
    typical = month["late_pct"].median()
    no_peak = worst.loc[worst["demand_flag"] != "szczyt", "month"]
    top_day = daily_anomalies(orders).nlargest(1, "orders").iloc[0]
    m |= {
        "peak_month": peak["month"],
        "peak_gmv": peak["gmv"] / 1e6,
        "no_peak": ", ".join(sorted(no_peak)),
        "top_day": f"{top_day['date']:%d.%m.%Y}",
        "top_day_orders": top_day["orders"],
        "top_day_trend": top_day["trend"],
        "worst_months": ", ".join(sorted(worst["month"])),
        "worst_orders_share": 100 * worst["orders"].sum() / month["orders"].sum(),
        "worst_late_share": 100 * worst["late_orders"].sum() / month["late_orders"].sum(),
        "typical_late": typical,
        "avoided_late": (worst["late_orders"] - worst["orders"] * typical / 100).sum(),
    }
    return m


def render(m: dict) -> str:
    lower_after_late = m["p_value"] < 0.05 and m["return_late"] < m["return_ok"]
    p = "p < 0,001" if m["p_value"] < 0.001 else f"p = {num(m['p_value'], 3)}"
    if lower_after_late:
        retention_finding = f"Różnica jest istotna statystycznie ({p}), więc spóźnienie idzie w parze z utratą klienta."
        retention_action = (
            "Automatyczne przeprosiny z kuponem w dniu przekroczenia terminu, "
            "a dla pozostałych klientów kampania drugiego zakupu. Efekt sprawdzić testem A/B."
        )
    else:
        retention_finding = (
            f"Różnica nie jest istotna statystycznie na poziomie 5% ({p}), a nawet klienci "
            "obsłużeni w terminie rzadko wracają. Niska retencja dotyczy całej platformy."
        )
        retention_action = (
            "Nie ograniczać się do klientów po spóźnionej dostawie. Uruchomić program drugiego "
            "zakupu dla wszystkich nowych klientów i sprawdzić efekt testem A/B."
        )

    no_peak = (
        f"Miesiące {m['no_peak']} nie były jednak szczytami popytu, więc sam wzrost sprzedaży nie tłumaczy problemu."
        if m["no_peak"]
        else "Wszystkie te miesiące były szczytami popytu."
    )

    return f"""\
**Skala analizy:** {num(m['orders'])} dostarczonych zamówień, {num(m['gmv'] / 1e6, 2)} mln BRL GMV, {num(m['late_pct'], 1)}% dostaw po terminie.

### 1. Spóźnione dostawy idą w parze z niskimi ocenami

- **Problem:** {num(m['late_pct'], 1)}% zamówień dociera po obiecanym terminie.
- **Wniosek z danych:** średnia ocena wynosi {num(m['score_late'], 2)} po terminie wobec {num(m['score_ok'], 2)} w terminie, a oceny 1–2 wystawia odpowiednio {num(m['bad_late'], 1)}% i {num(m['bad_ok'], 1)}% klientów. Priorytetem są {m['priority']}: razem {num(m['priority_share'])}% wszystkich spóźnień. {m['big_state']} ma ich najwięcej tylko przez skalę (odsetek {num(m['big_late'], 1)}%), za to {num(m['big_seller'])}% z nich poprzedza nadanie po limicie przez sprzedawcę (średnio w kraju {num(m['seller_delay'])}%).
- **Zalecane działanie:** w stanach priorytetowych renegocjować SLA przewoźników, a w {m['big_state']} egzekwować termin nadania od sprzedawców. Obiecany termin liczyć osobno dla każdej trasy: połowa paczek przychodzi co najmniej {num(m['days_early'])} dni przed nim, więc ogólne wydłużanie niczego nie naprawi.
- **Szacowany efekt:** zejście stanów priorytetowych do średniej krajowej to ok. **{num(m['avoided_state'])} mniej spóźnień i {num(m['avoided_bad'])} mniej ocen 1–2** w badanym okresie.

### 2. Fracht obciąża część kluczowych kategorii

- **Problem:** wysoki koszt dostawy podnosi cenę końcową w kategoriach, które budują sprzedaż.
- **Wniosek z danych:** {m['n_a']} z {m['n_cat']} kategorii daje {num(m['a_share'], 0)}% GMV. Mediana udziału frachtu w tej grupie to {num(m['freight_median'], 1)}% koszyka, a najwyżej są {m['costly']}. `{m['worst_rated']}` ma też najniższą ocenę w tej grupie ({num(m['worst_rated_score'], 2)}).
- **Zalecane działanie:** w tych kategoriach promować zestawy wysyłane jedną paczką, negocjować stawki za duże gabaryty i pozyskiwać sprzedawców bliżej klientów.
- **Szacowany efekt:** zejście z frachtem do mediany grupy to **{num(m['freight_saving'] / 1e3)} tys. BRL niższych kosztów dostawy** w badanym okresie.

### 3. Klienci prawie nie wracają

- **Problem:** tylko {num(m['return_all'], 2)}% klientów kupuje ponownie w ciągu {RETENTION_DAYS} dni.
- **Wniosek z danych:** wraca {num(m['return_ok'], 2)}% klientów po pierwszej dostawie w terminie i {num(m['return_late'], 2)}% po spóźnionej. {retention_finding}
- **Zalecane działanie:** {retention_action[0].lower() + retention_action[1:]}
- **Szacowany efekt:** wzrost odsetka powrotów o {num(RETENTION_UPLIFT_PP)} p.p. to ok. **{num(m['extra_gmv'] / 1e3)} tys. BRL dodatkowego GMV**. To ambitny cel wobec obecnych {num(m['return_all'], 2)}%, a zysk stanowi tylko {num(100 * m['extra_gmv'] / m['gmv'], 1)}% GMV, więc pierwszeństwo ma logistyka.

### 4. Spóźnienia kumulują się w kilku miesiącach

- **Problem:** logistyka nie utrzymuje równej jakości przez cały rok.
- **Wniosek z danych:** miesiące {m['worst_months']} to {num(m['worst_orders_share'], 0)}% zamówień, ale {num(m['worst_late_share'], 0)}% wszystkich spóźnień. Szczyt sprzedaży to {m['peak_month']} ({num(m['peak_gmv'], 2)} mln BRL), z rekordem {m['top_day']}: {num(m['top_day_orders'])} zamówień przy typowych {num(m['top_day_trend'])}. {no_peak}
- **Zalecane działanie:** przed szczytami rezerwować moce przewoźników, a przez cały rok śledzić tygodniowy odsetek spóźnień i po przekroczeniu progu przekierowywać paczki oraz korygować obiecany termin.
- **Szacowany efekt:** sprowadzenie tych miesięcy do typowego poziomu ({num(m['typical_late'], 1)}%) to ok. **{num(m['avoided_late'])} mniej spóźnionych zamówień**.

> Efekty to scenariusze oparte na korelacjach w danych historycznych, nie prognozy. Efekty 1 i 4 częściowo się pokrywają, więc nie należy ich sumować. Założenia są zapisane jako stałe w `src/report.py`."""


def update_readme(section: str) -> None:
    text = README_FILE.read_text(encoding="utf-8")
    pattern = re.compile(f"{START}.*?{END}", flags=re.S)
    if not pattern.search(text):
        raise ValueError(f"Brak znaczników {START} i {END} w README.md")
    README_FILE.write_text(pattern.sub(lambda _: f"{START}\n{section}\n{END}", text), encoding="utf-8")


if __name__ == "__main__":
    update_readme(render(compute(*load_processed())))
    print("README.md zaktualizowany.")
