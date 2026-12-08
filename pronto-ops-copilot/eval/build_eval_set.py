"""50 ops-manager questions with gold SQL, written by hand and verified against the DB.
Difficulty: easy (single table), medium (joins / group-by / ratios), hard (CTEs, windows, cohorts)."""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OT = "status='completed' AND arrival_minutes <= 10"

Q = [
    # ---------------- easy
    ("easy", "How many booking requests are in the data?", "SELECT COUNT(*) FROM bookings"),
    ("easy", "How many customers have signed up?", "SELECT COUNT(*) FROM customers"),
    ("easy", "How many workers are there in total?", "SELECT COUNT(*) FROM workers"),
    ("easy", "How many zones do we operate?", "SELECT COUNT(*) FROM zones"),
    ("easy", "How many bookings were cancelled by customers?", "SELECT COUNT(*) FROM bookings WHERE status='cancelled'"),
    ("easy", "How many requests went unfulfilled because no worker was available?", "SELECT COUNT(*) FROM bookings WHERE status='unfulfilled'"),
    ("easy", "What is the total revenue in rupees?", "SELECT SUM(price_rs) FROM bookings"),
    ("easy", "What is the average customer rating across all rated bookings?", "SELECT ROUND(AVG(rating),2) FROM bookings WHERE rating IS NOT NULL"),
    ("easy", "What is the overall fill rate (percent of requests completed)?", "SELECT ROUND(100.0*SUM(status='completed')/COUNT(*),1) FROM bookings"),
    ("easy", "What is the overall on-time rate, i.e. percent of all requests where a worker arrived within 10 minutes?", f"SELECT ROUND(100.0*SUM({OT})/COUNT(*),1) FROM bookings"),
    ("easy", "What is the average arrival time in minutes for completed bookings?", "SELECT ROUND(AVG(arrival_minutes),1) FROM bookings WHERE status='completed'"),
    ("easy", "How many bookings were made for each service type?", "SELECT service_type, COUNT(*) FROM bookings GROUP BY service_type"),
    ("easy", "How many customers came from each acquisition channel?", "SELECT acquisition_channel, COUNT(*) FROM customers GROUP BY acquisition_channel"),
    ("easy", "What was the total worker cost (shift pay) in rupees?", "SELECT SUM(pay_rs) FROM shifts"),
    ("easy", "What is the longest arrival time ever recorded for a completed booking?", "SELECT MAX(arrival_minutes) FROM bookings WHERE status='completed'"),
    ("easy", "How many booking requests were made in November 2026?", "SELECT COUNT(*) FROM bookings WHERE substr(created_at,1,7)='2026-11'"),
    # ---------------- medium
    ("medium", "What is the on-time rate for each zone? Show zone name and percentage.",
     f"SELECT z.zone_name, ROUND(100.0*SUM({OT})/COUNT(*),1) FROM bookings b JOIN zones z USING(zone_id) GROUP BY z.zone_name"),
    ("medium", "Which zone had the lowest on-time rate in November 2026?",
     f"SELECT z.zone_name FROM bookings b JOIN zones z USING(zone_id) WHERE substr(created_at,1,7)='2026-11' GROUP BY z.zone_name ORDER BY 1.0*SUM({OT})/COUNT(*) ASC LIMIT 1"),
    ("medium", "Show the number of requests and on-time rate for each hour of the day.",
     f"SELECT hour_of_day, COUNT(*), ROUND(100.0*SUM({OT})/COUNT(*),1) FROM bookings GROUP BY hour_of_day"),
    ("medium", "Which hour of the day has the most booking requests?",
     "SELECT hour_of_day FROM bookings GROUP BY hour_of_day ORDER BY COUNT(*) DESC LIMIT 1"),
    ("medium", "Which hour of the day has the worst on-time rate (hours with at least 1000 requests)?",
     f"SELECT hour_of_day FROM bookings GROUP BY hour_of_day HAVING COUNT(*)>=1000 ORDER BY 1.0*SUM({OT})/COUNT(*) ASC LIMIT 1"),
    ("medium", "What is the cancellation rate during the evening peak (hours 17 to 20)?",
     "SELECT ROUND(100.0*SUM(status='cancelled')/COUNT(*),1) FROM bookings WHERE hour_of_day BETWEEN 17 AND 20"),
    ("medium", "What is the total revenue by zone, highest first?",
     "SELECT z.zone_name, SUM(price_rs) AS rev FROM bookings b JOIN zones z USING(zone_id) GROUP BY z.zone_name ORDER BY rev DESC"),
    ("medium", "How many workers does each zone have?",
     "SELECT z.zone_name, COUNT(*) FROM workers w JOIN zones z USING(zone_id) GROUP BY z.zone_name"),
    ("medium", "What is worker utilisation (busy minutes as a percent of shift minutes) for each zone?",
     "SELECT z.zone_name, ROUND(100.0*SUM(busy_minutes)/SUM((end_hour-start_hour)*60.0),1) FROM shifts s JOIN zones z USING(zone_id) GROUP BY z.zone_name"),
    ("medium", "What is the average rating for each service type?",
     "SELECT service_type, ROUND(AVG(rating),2) FROM bookings GROUP BY service_type"),
    ("medium", "What is the average rating for completed bookings that arrived within 10 minutes versus later than 10 minutes?",
     "SELECT arrival_minutes<=10 AS on_time, ROUND(AVG(rating),2) FROM bookings WHERE status='completed' GROUP BY on_time"),
    ("medium", "How many requests did each zone receive on weekends (Saturday and Sunday)?",
     "SELECT z.zone_name, COUNT(*) FROM bookings b JOIN zones z USING(zone_id) WHERE strftime('%w', substr(created_at,1,10)) IN ('0','6') GROUP BY z.zone_name"),
    ("medium", "What is the fill rate for each service type?",
     "SELECT service_type, ROUND(100.0*SUM(status='completed')/COUNT(*),1) FROM bookings GROUP BY service_type"),
    ("medium", "How many new customers signed up each month?",
     "SELECT substr(signup_date,1,7), COUNT(*) FROM customers GROUP BY substr(signup_date,1,7)"),
    ("medium", "What is the monthly revenue?",
     "SELECT substr(created_at,1,7), SUM(price_rs) FROM bookings GROUP BY substr(created_at,1,7)"),
    ("medium", "Which 5 workers completed the most bookings? Show worker id and count.",
     "SELECT worker_id, COUNT(*) AS n FROM bookings WHERE status='completed' GROUP BY worker_id ORDER BY n DESC, worker_id LIMIT 5"),
    ("medium", "What is the average arrival time in minutes for completed bookings in each zone?",
     "SELECT z.zone_name, ROUND(AVG(arrival_minutes),1) FROM bookings b JOIN zones z USING(zone_id) WHERE status='completed' GROUP BY z.zone_name"),
    ("medium", "How many bookings were completed between 6 AM and 7 AM (hour 6) and how many were lost?",
     "SELECT SUM(status='completed'), SUM(status<>'completed') FROM bookings WHERE hour_of_day=6"),
    ("medium", "What percent of completed bookings took more than 20 minutes to arrive?",
     "SELECT ROUND(100.0*SUM(arrival_minutes>20)/COUNT(*),1) FROM bookings WHERE status='completed'"),
    # ---------------- hard
    ("hard", "What is the contribution margin percent (revenue minus worker cost, over revenue) for each zone in November 2026?",
     """WITH r AS (SELECT zone_id, SUM(price_rs) rev FROM bookings WHERE substr(created_at,1,7)='2026-11' GROUP BY zone_id),
        c AS (SELECT zone_id, SUM(pay_rs) cost FROM shifts WHERE substr(shift_date,1,7)='2026-11' GROUP BY zone_id)
        SELECT z.zone_name, ROUND(100.0*(rev-cost)/rev,1) FROM r JOIN c USING(zone_id) JOIN zones z USING(zone_id)"""),
    ("hard", "Show the weekly trend of on-time rate, where week 1 starts on 2026-09-07.",
     f"""SELECT CAST((julianday(substr(created_at,1,10))-julianday('2026-09-07'))/7 AS INT)+1 AS week,
        ROUND(100.0*SUM({OT})/COUNT(*),1) FROM bookings GROUP BY week"""),
    ("hard", "For each zone, which hour of the day has the worst on-time rate?",
     f"""WITH h AS (SELECT zone_id, hour_of_day, 1.0*SUM({OT})/COUNT(*) r FROM bookings GROUP BY zone_id, hour_of_day),
        k AS (SELECT zone_id, hour_of_day, ROW_NUMBER() OVER (PARTITION BY zone_id ORDER BY r ASC, hour_of_day) rn FROM h)
        SELECT z.zone_name, hour_of_day FROM k JOIN zones z USING(zone_id) WHERE rn=1"""),
    ("hard", "What percent of customers who signed up made at least one more booking after their first one?",
     """WITH c AS (SELECT customer_id, COUNT(*) n FROM bookings GROUP BY customer_id)
        SELECT ROUND(100.0*SUM(n>=2)/(SELECT COUNT(*) FROM customers),1) FROM c"""),
    ("hard", "Among customers whose first booking was on time versus late (completed but over 10 minutes), what share booked again within 30 days? Only first bookings before 2026-11-01.",
     """WITH f AS (SELECT b.* FROM bookings b JOIN (SELECT customer_id, MIN(booking_id) fid FROM bookings GROUP BY customer_id) x ON b.booking_id=x.fid
                  WHERE b.status='completed' AND b.created_at<'2026-11-01')
        SELECT f.arrival_minutes<=10 AS first_on_time,
               ROUND(100.0*SUM(EXISTS(SELECT 1 FROM bookings n WHERE n.customer_id=f.customer_id AND n.created_at>f.created_at
                     AND julianday(n.created_at)-julianday(f.created_at)<=30))/COUNT(*),1)
        FROM f GROUP BY first_on_time"""),
    ("hard", "What is the median number of days between a customer's first and second completed booking?",
     """WITH o AS (SELECT customer_id, julianday(created_at) t, ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY created_at) rn
                  FROM bookings WHERE status='completed'),
        g AS (SELECT b.t-a.t d FROM o a JOIN o b ON a.customer_id=b.customer_id AND a.rn=1 AND b.rn=2),
        s AS (SELECT d, ROW_NUMBER() OVER (ORDER BY d) rn, COUNT(*) OVER () c FROM g)
        SELECT ROUND(d,1) FROM s WHERE rn=(c+1)/2"""),
    ("hard", "How many completed bookings did the top 10% of customers by November 2026 order count make on average?",
     """WITH m AS (SELECT customer_id, COUNT(*) n FROM bookings WHERE status='completed' AND substr(created_at,1,7)='2026-11' GROUP BY customer_id),
        r AS (SELECT n, NTILE(10) OVER (ORDER BY n DESC) d FROM m)
        SELECT ROUND(AVG(n),1) FROM r WHERE d=1"""),
    ("hard", "Which acquisition channel's customers have the highest average number of bookings per customer?",
     """SELECT c.acquisition_channel FROM customers c LEFT JOIN bookings b USING(customer_id)
        GROUP BY c.acquisition_channel ORDER BY 1.0*COUNT(b.booking_id)/COUNT(DISTINCT c.customer_id) DESC LIMIT 1"""),
    ("hard", "Week over week, how much did total requests grow in percent? Show week and growth.",
     """WITH w AS (SELECT CAST((julianday(substr(created_at,1,10))-julianday('2026-09-07'))/7 AS INT)+1 wk, COUNT(*) n FROM bookings GROUP BY wk)
        SELECT wk, ROUND(100.0*(n-LAG(n) OVER (ORDER BY wk))/LAG(n) OVER (ORDER BY wk),1) FROM w"""),
    ("hard", "In each zone, what share of November 2026 lost requests (cancelled or unfulfilled) happened in the evening peak hours 17-20?",
     """SELECT z.zone_name, ROUND(100.0*SUM(hour_of_day BETWEEN 17 AND 20)/COUNT(*),1)
        FROM bookings b JOIN zones z USING(zone_id) WHERE status IN ('cancelled','unfulfilled') AND substr(created_at,1,7)='2026-11'
        GROUP BY z.zone_name"""),
    ("hard", "What is revenue per worker-hour for each zone?",
     """WITH r AS (SELECT zone_id, SUM(price_rs) rev FROM bookings GROUP BY zone_id),
        h AS (SELECT zone_id, SUM(end_hour-start_hour) hrs FROM shifts GROUP BY zone_id)
        SELECT z.zone_name, ROUND(1.0*rev/hrs,1) FROM r JOIN h USING(zone_id) JOIN zones z USING(zone_id)"""),
    ("hard", "Which workers had average utilisation above 80% in November 2026? Return worker ids.",
     """SELECT worker_id FROM shifts WHERE substr(shift_date,1,7)='2026-11' GROUP BY worker_id
        HAVING SUM(busy_minutes)/SUM((end_hour-start_hour)*60.0) > 0.8"""),
    ("hard", "Compare the on-time rate of the morning peak (hours 8-10) and the evening peak (hours 17-20) for each zone.",
     f"""SELECT z.zone_name,
        ROUND(100.0*SUM(CASE WHEN hour_of_day BETWEEN 8 AND 10 THEN {OT} END)/SUM(hour_of_day BETWEEN 8 AND 10),1),
        ROUND(100.0*SUM(CASE WHEN hour_of_day BETWEEN 17 AND 20 THEN {OT} END)/SUM(hour_of_day BETWEEN 17 AND 20),1)
        FROM bookings b JOIN zones z USING(zone_id) GROUP BY z.zone_name"""),
    ("hard", "How many customers placed 5 or more completed bookings in November 2026?",
     """SELECT COUNT(*) FROM (SELECT customer_id FROM bookings WHERE status='completed' AND substr(created_at,1,7)='2026-11'
        GROUP BY customer_id HAVING COUNT(*)>=5)"""),
    ("hard", "Which zone improved its on-time rate the most from September 2026 to November 2026, in percentage points?",
     f"""WITH m AS (SELECT zone_id, substr(created_at,1,7) mo, 100.0*SUM({OT})/COUNT(*) r FROM bookings GROUP BY zone_id, mo)
        SELECT z.zone_name FROM m a JOIN m b ON a.zone_id=b.zone_id AND a.mo='2026-09' AND b.mo='2026-11'
        JOIN zones z ON z.zone_id=a.zone_id ORDER BY b.r-a.r DESC LIMIT 1"""),
]

assert len(Q) == 50, len(Q)


def main():
    con = sqlite3.connect(ROOT / "data" / "pronto_ops.db")
    items = []
    for i, (diff, q, sql) in enumerate(Q, 1):
        rows = con.execute(sql).fetchall()
        assert rows and rows[0][0] is not None, f"empty gold for Q{i}: {q}"
        items.append({"id": i, "difficulty": diff, "question": q, "gold_sql": " ".join(sql.split())})
    (ROOT / "eval" / "questions.json").write_text(json.dumps(items, indent=2))
    from collections import Counter
    print("verified", len(items), "questions", Counter(d for d, *_ in Q))


if __name__ == "__main__":
    main()
