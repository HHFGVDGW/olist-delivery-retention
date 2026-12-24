-- Zapytania analityczne (SQLite >= 3.28). Uruchamia je src/db.py.
-- Tabele:
--   orders: 1 wiersz = 1 dostarczone zamówienie
--   items : 1 wiersz = 1 pozycja zamówienia
-- in_scope = 1 oznacza rekord spełniający filtry dashboardu (w notebooku: wszystkie).


-- name: delay_by_state
-- Pytanie 1. Które stany odpowiadają za opóźnienia i kto je powoduje: sprzedawca czy przewoźnik?
WITH by_state AS (
    SELECT
        customer_state,
        COUNT(*)                                                      AS orders,
        SUM(is_late)                                                  AS late_orders,
        SUM(CASE WHEN is_late = 1 AND seller_missed_handover = 1
                 THEN 1 ELSE 0 END)                                   AS late_after_seller_delay,
        AVG(CASE WHEN is_late = 1 THEN review_score END)              AS score_late,
        AVG(CASE WHEN is_late = 0 THEN review_score END)              AS score_on_time
    FROM orders
    WHERE in_scope = 1
    GROUP BY customer_state
),
with_totals AS (
    SELECT
        *,
        100.0 * late_orders / orders                                  AS late_pct,
        100.0 * SUM(late_orders) OVER () / SUM(orders) OVER ()        AS avg_late_pct,
        100.0 * late_orders / NULLIF(SUM(late_orders) OVER (), 0)     AS share_of_late_pct
    FROM by_state
)
SELECT
    customer_state,
    orders,
    late_orders,
    ROUND(late_pct, 2)                                                AS late_pct,
    ROUND(avg_late_pct, 2)                                            AS avg_late_pct,
    ROUND(share_of_late_pct, 2)                                       AS share_of_late_pct,
    ROUND(100.0 * late_after_seller_delay / NULLIF(late_orders, 0), 1) AS seller_delay_pct,
    ROUND(score_on_time - score_late, 2)                              AS score_gap,
    RANK() OVER (ORDER BY late_pct DESC)                              AS late_pct_rank,
    CASE
        WHEN late_pct >  avg_late_pct AND share_of_late_pct >= 5 THEN 'priorytet'
        WHEN late_pct >  avg_late_pct                            THEN 'wysoki odsetek, mała skala'
        WHEN share_of_late_pct >= 5                              THEN 'niski odsetek, duża skala'
        ELSE 'monitoruj'
    END                                                               AS segment
FROM with_totals
WHERE orders >= :min_orders
ORDER BY late_orders DESC, customer_state;


-- name: category_pareto
-- Pytanie 2. Które kategorie budują GMV, a w których fracht zjada największą część koszyka?
WITH order_category AS (          -- deduplikacja: ocena zamówienia liczona raz na kategorię
    SELECT
        i.category,
        i.order_key,
        SUM(i.price)        AS gmv,
        SUM(i.freight)      AS freight,
        MAX(o.review_score) AS review_score
    FROM items AS i
    JOIN orders AS o USING (order_key)
    WHERE i.in_scope = 1 AND o.in_scope = 1
    GROUP BY i.category, i.order_key
),
by_category AS (
    SELECT
        category,
        COUNT(*)                                        AS orders,
        SUM(gmv)                                        AS gmv,
        SUM(freight)                                    AS freight,
        100.0 * SUM(freight) / SUM(gmv + freight)       AS freight_share_pct,
        AVG(review_score)                               AS avg_score
    FROM order_category
    GROUP BY category
),
ranked AS (
    SELECT
        *,
        RANK() OVER (ORDER BY gmv DESC)                 AS gmv_rank,
        100.0 * gmv / SUM(gmv) OVER ()                  AS gmv_share_pct,
        100.0 * SUM(gmv) OVER (ORDER BY gmv DESC, category
                               ROWS UNBOUNDED PRECEDING)
              / SUM(gmv) OVER ()                        AS cumulative_gmv_pct
    FROM by_category
)
SELECT
    gmv_rank,
    category,
    orders,
    ROUND(gmv, 2)                AS gmv,
    ROUND(freight, 2)            AS freight,
    ROUND(freight_share_pct, 2)  AS freight_share_pct,
    ROUND(avg_score, 2)          AS avg_score,
    ROUND(gmv_share_pct, 2)      AS gmv_share_pct,
    ROUND(cumulative_gmv_pct, 2) AS cumulative_gmv_pct,
    CASE
        WHEN cumulative_gmv_pct - gmv_share_pct < 80 THEN 'A'
        WHEN cumulative_gmv_pct - gmv_share_pct < 95 THEN 'B'
        ELSE 'C'
    END                          AS abc_class
FROM ranked
ORDER BY gmv_rank, category;


-- name: retention_by_cohort
-- Pytanie 3. Czy klient, którego pierwsza dostawa się spóźniła, rzadziej wraca w ciągu :horizon dni?
-- Pomijamy klientów, których nie dało się obserwować przez pełne okno (cenzurowanie prawostronne).
WITH numbered AS (                -- numeracja po WSZYSTKICH zamówieniach, filtry dopiero niżej
    SELECT
        customer_key,
        purchase_date,
        is_late,
        in_scope,
        ROW_NUMBER() OVER (PARTITION BY customer_key
                           ORDER BY purchase_ts, order_key) AS order_no
    FROM orders
),
first_orders AS (
    SELECT customer_key, purchase_date, is_late
    FROM numbered
    WHERE order_no = 1
      AND in_scope = 1
      AND purchase_date <= DATE(:last_date, '-' || :horizon || ' days')
),
customer_outcome AS (
    SELECT
        f.customer_key,
        STRFTIME('%Y-%m', f.purchase_date)                 AS cohort_month,
        CASE WHEN f.is_late = 1 THEN 'po terminie'
             ELSE 'w terminie' END                         AS first_delivery,
        MAX(CASE WHEN n.customer_key IS NOT NULL
                 THEN 1 ELSE 0 END)                        AS returned
    FROM first_orders AS f
    LEFT JOIN orders AS n
           ON n.customer_key  = f.customer_key
          AND n.purchase_date > f.purchase_date
          AND n.purchase_date <= DATE(f.purchase_date, '+' || :horizon || ' days')
    GROUP BY f.customer_key, cohort_month, first_delivery
)
SELECT
    cohort_month,
    first_delivery,
    COUNT(*)                                               AS customers,
    SUM(returned)                                          AS returned,
    ROUND(100.0 * AVG(returned), 2)                        AS return_pct,
    ROUND(100.0 * SUM(SUM(returned)) OVER (PARTITION BY cohort_month)
                / SUM(COUNT(*))      OVER (PARTITION BY cohort_month), 2) AS cohort_return_pct
FROM customer_outcome
GROUP BY cohort_month, first_delivery
ORDER BY cohort_month, first_delivery;


-- name: monthly_trend
-- Pytanie 4. Jak zmienia się sprzedaż miesiąc do miesiąca i czy szczyty pogarszają terminowość?
WITH order_value AS (
    SELECT order_key, SUM(price) AS gmv
    FROM items
    WHERE in_scope = 1
    GROUP BY order_key
),
monthly AS (
    SELECT
        STRFTIME('%Y-%m', o.purchase_date) AS month,
        COUNT(*)                           AS orders,
        SUM(v.gmv)                         AS gmv,
        SUM(o.is_late)                     AS late_orders,
        100.0 * AVG(o.is_late)             AS late_pct
    FROM orders AS o
    JOIN order_value AS v USING (order_key)
    WHERE o.in_scope = 1
      AND STRFTIME('%Y-%m', o.purchase_date) BETWEEN :first_month AND :last_month
    GROUP BY month
),
trend AS (
    SELECT
        *,
        LAG(gmv) OVER (ORDER BY month)                                    AS prev_gmv,
        AVG(gmv) OVER (ORDER BY month ROWS BETWEEN 3 PRECEDING
                                           AND 1 PRECEDING)               AS prev_3m_avg_gmv,
        SUM(gmv) OVER (PARTITION BY SUBSTR(month, 1, 4) ORDER BY month)   AS gmv_ytd,
        RANK()   OVER (ORDER BY late_pct DESC)                            AS late_pct_rank
    FROM monthly
)
SELECT
    month,
    orders,
    ROUND(gmv, 2)                                                         AS gmv,
    ROUND(100.0 * (gmv - prev_gmv) / prev_gmv, 1)                         AS mom_pct,
    ROUND(gmv_ytd, 2)                                                     AS gmv_ytd,
    late_orders,
    ROUND(late_pct, 2)                                                    AS late_pct,
    late_pct_rank,
    CASE
        WHEN prev_3m_avg_gmv IS NULL     THEN 'brak historii'
        WHEN gmv >= 1.2 * prev_3m_avg_gmv THEN 'szczyt'
        WHEN gmv <= 0.8 * prev_3m_avg_gmv THEN 'spadek'
        ELSE 'norma'
    END                                                                   AS demand_flag
FROM trend
ORDER BY month;
