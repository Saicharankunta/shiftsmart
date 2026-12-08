"""Core ops metrics in plain SQL -> results/metrics.json (feeds the dashboard).
Each query is the kind an APM / program manager would run weekly."""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

QUERIES = {
    # North-star style: how many requests got a pro at the door within 10 minutes
    "weekly": """
        SELECT CAST((julianday(substr(created_at,1,10)) - julianday('2026-09-07')) / 7 AS INT) + 1 AS week,
               COUNT(*) AS requests,
               ROUND(100.0 * SUM(status='completed') / COUNT(*), 1) AS fill_rate_pct,
               ROUND(100.0 * SUM(status='completed' AND arrival_minutes <= 10) / COUNT(*), 1) AS on_time_pct,
               ROUND(100.0 * SUM(status='cancelled') / COUNT(*), 1) AS cancelled_pct,
               SUM(price_rs) AS revenue_rs,
               COUNT(DISTINCT customer_id) AS active_customers
        FROM bookings GROUP BY week ORDER BY week""",
    "by_hour": """
        SELECT hour_of_day AS hour, COUNT(*) AS requests,
               ROUND(100.0 * SUM(status='completed' AND arrival_minutes <= 10) / COUNT(*), 1) AS on_time_pct,
               ROUND(100.0 * SUM(status <> 'completed') / COUNT(*), 1) AS lost_pct
        FROM bookings GROUP BY hour_of_day ORDER BY hour_of_day""",
    "by_zone": """
        WITH b AS (
            SELECT zone_id, COUNT(*) AS requests,
                   ROUND(100.0 * SUM(status='completed' AND arrival_minutes <= 10) / COUNT(*), 1) AS on_time_pct,
                   ROUND(100.0 * SUM(status <> 'completed') / COUNT(*), 1) AS lost_pct,
                   SUM(price_rs) AS revenue_rs,
                   ROUND(AVG(CASE WHEN status='completed' THEN arrival_minutes END), 1) AS avg_arrival_min
            FROM bookings WHERE created_at >= '2026-11-02' GROUP BY zone_id),
        s AS (
            SELECT zone_id, SUM(pay_rs) AS worker_cost_rs,
                   ROUND(100.0 * SUM(busy_minutes) / SUM((end_hour - start_hour) * 60.0), 1) AS utilisation_pct
            FROM shifts WHERE shift_date >= '2026-11-02' GROUP BY zone_id)
        SELECT z.zone_name, b.requests, b.on_time_pct, b.lost_pct, b.avg_arrival_min, s.utilisation_pct,
               b.revenue_rs, s.worker_cost_rs,
               ROUND(100.0 * (b.revenue_rs - s.worker_cost_rs) / b.revenue_rs, 1) AS contribution_margin_pct
        FROM b JOIN s USING (zone_id) JOIN zones z USING (zone_id)
        ORDER BY b.on_time_pct""",
    # Does a late FIRST visit hurt retention? (cohort query)
    "first_visit_retention": """
        WITH firsts AS (
            SELECT customer_id, MIN(booking_id) AS first_id FROM bookings GROUP BY customer_id),
        f AS (
            SELECT b.customer_id, b.created_at,
                   CASE WHEN b.status <> 'completed' THEN '3 not served'
                        WHEN b.arrival_minutes <= 10 THEN '1 on time (<=10 min)'
                        ELSE '2 late (>10 min)' END AS first_experience
            FROM bookings b JOIN firsts ON b.booking_id = firsts.first_id
            WHERE b.created_at < '2026-11-01')
        SELECT f.first_experience, COUNT(*) AS customers,
               ROUND(100.0 * SUM(EXISTS (SELECT 1 FROM bookings n WHERE n.customer_id = f.customer_id
                        AND n.created_at > f.created_at
                        AND julianday(n.created_at) - julianday(f.created_at) <= 30)) / COUNT(*), 1)
                   AS rebooked_within_30d_pct
        FROM f GROUP BY f.first_experience ORDER BY f.first_experience""",
    "repeat_gap": """
        WITH ordered AS (
            SELECT customer_id, julianday(created_at) AS t,
                   ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY created_at) AS rn
            FROM bookings WHERE status = 'completed')
        SELECT ROUND(b.t - a.t, 1) AS days_first_to_second
        FROM ordered a JOIN ordered b ON a.customer_id = b.customer_id AND a.rn = 1 AND b.rn = 2""",
    "top_decile_monthly": """
        WITH m AS (
            SELECT customer_id, COUNT(*) AS n FROM bookings
            WHERE status='completed' AND created_at >= '2026-11-01' AND created_at < '2026-12-01'
            GROUP BY customer_id),
        r AS (SELECT n, NTILE(10) OVER (ORDER BY n DESC) AS decile FROM m)
        SELECT decile, MIN(n) AS min_orders, ROUND(AVG(n), 1) AS avg_orders, COUNT(*) AS customers
        FROM r WHERE decile IN (1, 5, 10) GROUP BY decile ORDER BY decile""",
    "service_mix": """
        SELECT service_type, COUNT(*) AS requests,
               ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM bookings), 1) AS share_pct,
               ROUND(AVG(rating), 2) AS avg_rating
        FROM bookings GROUP BY service_type ORDER BY requests DESC""",
    "rating_vs_arrival": """
        SELECT CASE WHEN arrival_minutes <= 10 THEN '<=10 min' WHEN arrival_minutes <= 20 THEN '10-20 min'
                    ELSE '>20 min' END AS arrival_bucket,
               COUNT(rating) AS rated, ROUND(AVG(rating), 2) AS avg_rating
        FROM bookings WHERE status='completed' GROUP BY arrival_bucket ORDER BY MIN(arrival_minutes)""",
}


def main():
    con = sqlite3.connect(ROOT / "data" / "pronto_ops.db")
    con.row_factory = sqlite3.Row
    out = {}
    for name, q in QUERIES.items():
        out[name] = [dict(r) for r in con.execute(q).fetchall()]
    gaps = sorted(r["days_first_to_second"] for r in out.pop("repeat_gap"))
    out["repeat_gap"] = {"customers_with_2plus": len(gaps), "median_days": gaps[len(gaps) // 2]}
    totals = con.execute("""SELECT COUNT(*) AS bookings, COUNT(DISTINCT customer_id) AS customers,
                                   (SELECT COUNT(*) FROM workers) AS workers, MIN(created_at) AS first, MAX(created_at) AS last
                            FROM bookings""").fetchone()
    out["totals"] = dict(totals)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "metrics.json").write_text(json.dumps(out, indent=2))
    (ROOT / "analysis" / "queries.sql").write_text(
        "\n\n".join(f"-- {k}\n{v.strip()};" for k, v in QUERIES.items()))
    for k in ("totals", "repeat_gap", "first_visit_retention", "top_decile_monthly", "by_zone", "rating_vs_arrival", "weekly"):
        print(k, json.dumps(out[k], indent=None)[:1500])


if __name__ == "__main__":
    main()
