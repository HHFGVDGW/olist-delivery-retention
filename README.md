# Olist: dostawy, sprzedaż i retencja

Projekt na danych brazylijskiego marketplace'u Olist (ok. 100 tys. zamówień z lat 2016–2018). Sprawdzam w nim, skąd biorą się opóźnienia dostaw, które kategorie robią największą sprzedaż i czy spóźniona paczka zniechęca klienta do kolejnych zakupów.

[Dashboard na żywo](https://olist-dostawy-retencja.streamlit.app) · [Notebook](https://nbviewer.org/github/HHFGVDGW/olist-delivery-retention/blob/main/notebooks/eda.ipynb) · [Zapytania SQL](sql/queries.sql)

## Rekomendacje biznesowe i wpływ (Business Impact)

<!-- IMPACT:START -->
**Skala analizy:** 96 470 dostarczonych zamówień, 13,22 mln BRL GMV, 6,8% dostaw po terminie.

### 1. Spóźnione dostawy idą w parze z niskimi ocenami

- **Problem:** 6,8% zamówień dociera po obiecanym terminie.
- **Wniosek z danych:** średnia ocena wynosi 2,27 po terminie wobec 4,29 w terminie, a oceny 1–2 wystawia odpowiednio 62,4% i 9,3% klientów. Priorytetem są RJ (12,1%) i BA (12,2%): razem 29% wszystkich spóźnień. SP ma ich najwięcej tylko przez skalę (odsetek 4,5%), za to 41% z nich poprzedza nadanie po limicie przez sprzedawcę (średnio w kraju 28%).
- **Zalecane działanie:** w stanach priorytetowych renegocjować SLA przewoźników, a w SP egzekwować termin nadania od sprzedawców. Obiecany termin liczyć osobno dla każdej trasy: połowa paczek przychodzi co najmniej 12 dni przed nim, więc ogólne wydłużanie niczego nie naprawi.
- **Szacowany efekt:** zejście stanów priorytetowych do średniej krajowej to ok. **834 mniej spóźnień i 443 mniej ocen 1–2** w badanym okresie.

### 2. Fracht obciąża część kluczowych kategorii

- **Problem:** wysoki koszt dostawy podnosi cenę końcową w kategoriach, które budują sprzedaż.
- **Wniosek z danych:** 18 z 74 kategorii daje 81% GMV. Mediana udziału frachtu w tej grupie to 14,4% koszyka, a najwyżej są `office_furniture` (20,0%), `furniture_decor` (19,1%), `housewares` (18,8%). `office_furniture` ma też najniższą ocenę w tej grupie (3,64).
- **Zalecane działanie:** w tych kategoriach promować zestawy wysyłane jedną paczką, negocjować stawki za duże gabaryty i pozyskiwać sprzedawców bliżej klientów.
- **Szacowany efekt:** zejście z frachtem do mediany grupy to **188 tys. BRL niższych kosztów dostawy** w badanym okresie.

### 3. Klienci prawie nie wracają

- **Problem:** tylko 1,98% klientów kupuje ponownie w ciągu 180 dni.
- **Wniosek z danych:** wraca 2,01% klientów po pierwszej dostawie w terminie i 1,60% po spóźnionej. Różnica nie jest istotna statystycznie na poziomie 5% (p = 0,079), a nawet klienci obsłużeni w terminie rzadko wracają. Niska retencja dotyczy całej platformy.
- **Zalecane działanie:** nie ograniczać się do klientów po spóźnionej dostawie. Uruchomić program drugiego zakupu dla wszystkich nowych klientów i sprawdzić efekt testem A/B.
- **Szacowany efekt:** wzrost odsetka powrotów o 1 p.p. to ok. **77 tys. BRL dodatkowego GMV**. To ambitny cel wobec obecnych 1,98%, a zysk stanowi tylko 0,6% GMV, więc pierwszeństwo ma logistyka.

### 4. Spóźnienia kumulują się w kilku miesiącach

- **Problem:** logistyka nie utrzymuje równej jakości przez cały rok.
- **Wniosek z danych:** miesiące 2017-11, 2018-02, 2018-03 to 22% zamówień, ale 48% wszystkich spóźnień. Szczyt sprzedaży to 2017-11 (0,99 mln BRL), z rekordem 24.11.2017: 1 147 zamówień przy typowych 222. Miesiące 2018-02, 2018-03 nie były jednak szczytami popytu, więc sam wzrost sprzedaży nie tłumaczy problemu.
- **Zalecane działanie:** przed szczytami rezerwować moce przewoźników, a przez cały rok śledzić tygodniowy odsetek spóźnień i po przekroczeniu progu przekierowywać paczki oraz korygować obiecany termin.
- **Szacowany efekt:** sprowadzenie tych miesięcy do typowego poziomu (4,4%) to ok. **2 231 mniej spóźnionych zamówień**.

> Efekty to scenariusze oparte na korelacjach w danych historycznych, nie prognozy. Efekty 1 i 4 częściowo się pokrywają, więc nie należy ich sumować. Założenia są zapisane jako stałe w `src/report.py`.
<!-- IMPACT:END -->

## Dashboard

![Dostawy](docs/img/dostawy.png)
![Kategorie](docs/img/kategorie.png)
![Retencja](docs/img/retencja.png)
![Sezonowość](docs/img/sezonowosc.png)

Dane można filtrować po miesiącu, stanie i kategorii, a tabele pobrać jako CSV.

## Dane

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licencja CC BY-NC-SA 4.0. Używam 7 z 9 plików, bez geolokalizacji i płatności. W `data/processed` leży przetworzona wersja na tej samej licencji.

## Jak to działa

Python i pandas czyszczą dane, SQLite liczy wyniki, a Plotly i Streamlit je pokazują. W zapytaniach są CTE, funkcje okienkowe (`RANK`, `ROW_NUMBER`, `LAG`, `SUM() OVER`) i `CASE WHEN`. Testy porównują wyniki SQL z tym samym policzonym w pandas.

Kilka decyzji, które wpływają na wyniki:

- Retencję liczę po `customer_unique_id`, bo `customer_id` jest inne przy każdym zamówieniu. Biorę tylko klientów, których widać w danych przez pełne 180 dni.
- W zbiorze nie ma kosztu towaru, więc zamiast marży pokazuję udział frachtu w koszyku.
- Opóźnienie liczę w dniach. Obiecany termin ma w danych godzinę 00:00, więc porównanie co do godziny zawyżałoby odsetek spóźnień z 6,8% do 8,1%.

## Uruchomienie

Potrzebny jest Python 3.11 lub nowszy.

```bash
git clone https://github.com/HHFGVDGW/olist-delivery-retention.git
cd olist-delivery-retention
pip install -r requirements-dev.txt
streamlit run app.py
```

Żeby przeliczyć wszystko od zera, trzeba pobrać pliki CSV z Kaggle do `data/raw` i uruchomić:

```bash
python -m src.data
python -m src.report
pytest
```

## Ograniczenia

Wyniki pokazują korelacje, a nie przyczyny. Analizuję tylko dostarczone zamówienia, więc skala problemów z logistyką jest raczej zaniżona. Dane kończą się w 2018 roku.
