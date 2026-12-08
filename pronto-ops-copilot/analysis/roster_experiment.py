"""Counterfactual roster experiment.

Question: with the SAME number of workers per zone per day, does a demand-aware shift plan
beat the fixed 07-15 / 14-22 roster?

Method
1. Forecast: hourly workload shape per zone from weeks 5-8 (booking counts x (service+travel) time,
   spread over the hours a job actually occupies).
2. Optimiser: greedy assignment of each worker to an 8-hour shift starting 06:00..15:00 so that
   coverage tracks the forecast workload (minimise squared shortfall), headcount unchanged.
3. Replay: run the identical booking streams of weeks 9-12 (same request times, service lengths,
   travel times and customer patience) through both rosters with the same dispatcher.
Writes results/roster_experiment.json and a table roster_experiment in the DB.
"""
from __future__ import annotations

import json
import pickle
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from simulate import SERVICES, SLA_MIN, SHIFT_PAY, baseline_roster, dispatch_day  # noqa: E402

STARTS = list(range(6, 16))     # 06:00 .. 15:00 starts, 8-hour shifts
SHIFT_H = 8
PEAK_STARTS = list(range(6, 20))  # 4-hour peak shifts may start 06:00 .. 19:00
PEAK_PREMIUM = 1.13               # 4-h shift costs 13% more per hour than a full shift


def shift_pay(s, e):
    return SHIFT_PAY if e - s == 8 else round(SHIFT_PAY / 2 * PEAK_PREMIUM)


def forecast_workload(con, zone_id: int) -> np.ndarray:
    """Average workload (worker-hours needed) per clock hour, weeks 5-8, shape only."""
    rows = con.execute(
        """SELECT hour_of_day, COUNT(*) FROM bookings
           WHERE zone_id=? AND created_at >= '2026-10-05' AND created_at < '2026-11-02'
           GROUP BY hour_of_day""", (zone_id,)).fetchall()
    demand = np.zeros(24)
    for h, n in rows:
        demand[h] = n
    # a job requested in hour h occupies ~ the rest of h and most of h+1 (avg ~62 min incl. travel)
    work = 0.55 * demand + 0.45 * np.roll(demand, 1)
    return work / work.sum()


def optimise_roster(shape: np.ndarray, headcount: int) -> list[tuple[int, int]]:
    target = shape * headcount * SHIFT_H          # worker-hours wanted in each clock hour
    cover = np.zeros(24)
    roster = []
    for _ in range(headcount):
        best, best_gain = None, -1e18
        for s in STARTS:
            new = cover.copy()
            new[s:s + SHIFT_H] += 1
            before = np.sum(np.clip(target - cover, 0, None) ** 2)
            after = np.sum(np.clip(target - new, 0, None) ** 2)
            gain = before - after
            if gain > best_gain:
                best, best_gain = s, gain
        cover[best:best + SHIFT_H] += 1
        roster.append((best, best + SHIFT_H))
    return sorted(roster)


def optimise_mixed(shape: np.ndarray, headcount: int) -> list[tuple[int, int]]:
    """Same paid-hour budget as `headcount` full shifts, spent on 8-h shifts and/or 4-h peak
    shifts (4-h shifts carry a pay premium, so the rupee budget is the binding constraint)."""
    budget = headcount * SHIFT_PAY
    target = shape * headcount * SHIFT_H
    cover = np.zeros(24)
    roster, spent = [], 0
    options = [(s, 8) for s in STARTS] + [(s, 4) for s in PEAK_STARTS]
    while True:
        best, best_gain = None, 0.0
        for s, L in options:
            pay = shift_pay(s, s + L)
            if spent + pay > budget:
                continue
            new = cover.copy()
            new[s:s + L] += 1
            gain = (np.sum(np.clip(target - cover, 0, None) ** 2) - np.sum(np.clip(target - new, 0, None) ** 2)) / pay
            if gain > best_gain:
                best, best_gain = (s, L), gain
        if best is None:
            break
        s, L = best
        cover[s:s + L] += 1
        roster.append((s, s + L))
        spent += shift_pay(s, s + L)
    return sorted(roster)


def run(replay, rosters_fn):
    agg = defaultdict(lambda: defaultdict(float))
    for day in replay:
        roster = rosters_fn(day)
        outs, busy = dispatch_day(day["bookings"], roster)
        z = day["zone"]
        for b, o in zip(day["bookings"], outs):
            for key in ("all", f"zone:{z}", f"hour:{int(b['t'] // 60)}"):
                a = agg[key]
                a["n"] += 1
                if o["status"] == "completed":
                    a["completed"] += 1
                    a["sla_ok"] += round(o["arrival"], 1) <= SLA_MIN
                    a["arrival_sum"] += o["arrival"]
                    a["revenue"] += round(SERVICES[b["svc"]][3] * b["dur"])
                elif o["status"] == "cancelled":
                    a["cancelled"] += 1
                else:
                    a["unfulfilled"] += 1
        for key in ("all", f"zone:{z}"):
            agg[key]["busy_min"] += sum(busy)
            agg[key]["shift_min"] += sum((e - st) * 60 for st, e in roster)
            agg[key]["cost"] += sum(shift_pay(st, e) for st, e in roster)
    return agg


def summarise(a):
    return {
        "bookings": int(a["n"]),
        "fill_rate_pct": round(100 * a["completed"] / a["n"], 1),
        "sla_10min_pct_of_completed": round(100 * a["sla_ok"] / max(1, a["completed"]), 1),
        "sla_10min_pct_of_requests": round(100 * a["sla_ok"] / a["n"], 1),
        "cancelled_pct": round(100 * a["cancelled"] / a["n"], 1),
        "unfulfilled_pct": round(100 * a["unfulfilled"] / a["n"], 1),
        "avg_arrival_min": round(a["arrival_sum"] / max(1, a["completed"]), 1),
        "utilisation_pct": round(100 * a["busy_min"] / a["shift_min"], 1) if a["shift_min"] else None,
        "revenue_rs": int(a["revenue"]),
        "worker_cost_rs": int(a["cost"]),
        "contribution_margin_pct": round(100 * (a["revenue"] - a["cost"]) / a["revenue"], 1) if a["revenue"] else None,
    }


def main():
    con = sqlite3.connect(ROOT / "data" / "pronto_ops.db")
    data = pickle.load(open(ROOT / "data" / "replay_streams.pkl", "rb"))
    replay = data["replay"]
    shapes = {z: forecast_workload(con, z) for z in range(1, 11)}
    cache = {}

    def optimised(day):
        k = (day["zone"], day["headcount"])
        if k not in cache:
            cache[k] = optimise_roster(shapes[day["zone"]], day["headcount"])
        return cache[k]

    cache2 = {}

    def mixed(day):
        k = (day["zone"], day["headcount"])
        if k not in cache2:
            cache2[k] = optimise_mixed(shapes[day["zone"]], day["headcount"])
        return cache2[k]

    base = run(replay, lambda d: baseline_roster(d["headcount"]))
    opt = run(replay, optimised)
    mix = run(replay, mixed)

    # sanity: replayed baseline must equal what the simulation logged for weeks 9-12
    logged = con.execute("""SELECT COUNT(*), SUM(status='completed'),
                                   SUM(status='completed' AND arrival_minutes<=10)
                            FROM bookings WHERE created_at >= '2026-11-02'""").fetchone()
    assert logged[0] == base["all"]["n"] and logged[1] == base["all"]["completed"], "replay mismatch"
    assert logged[2] == base["all"]["sla_ok"], "replay SLA mismatch"

    zones = dict(con.execute("SELECT zone_id, zone_name FROM zones").fetchall())
    res = {
        "period": "weeks 9-12 (2026-11-02 .. 2026-11-29)",
        "headcount_note": "identical worker count per zone per day in both arms",
        "baseline": summarise(base["all"]),
        "optimised": summarise(opt["all"]),
        "mixed_peak_shifts": summarise(mix["all"]),
        "by_zone": {zones[z]: {"baseline": summarise(base[f"zone:{z}"]), "optimised": summarise(opt[f"zone:{z}"]),
                               "mixed_peak_shifts": summarise(mix[f"zone:{z}"])} for z in range(1, 11)},
        "by_hour": {h: {"baseline": summarise(base[f"hour:{h}"]), "optimised": summarise(opt[f"hour:{h}"]),
                        "mixed_peak_shifts": summarise(mix[f"hour:{h}"])}
                    for h in range(6, 23) if base[f"hour:{h}"]["n"]},
        "example_roster": {zones[z]: optimise_roster(shapes[z], 20) for z in (1, 8)},
        "example_mixed_roster": {zones[z]: optimise_mixed(shapes[z], 20) for z in (1, 8)},
        "baseline_example_roster_20": baseline_roster(20),
    }
    b, o = res["baseline"], res["optimised"]
    m = res["mixed_peak_shifts"]
    res["delta_mixed"] = {
        "sla_requests_pp": round(m["sla_10min_pct_of_requests"] - b["sla_10min_pct_of_requests"], 1),
        "fill_rate_pp": round(m["fill_rate_pct"] - b["fill_rate_pct"], 1),
        "extra_completed_bookings": int(mix["all"]["completed"] - base["all"]["completed"]),
        "revenue_uplift_pct": round(100 * (m["revenue_rs"] - b["revenue_rs"]) / b["revenue_rs"], 1),
        "cost_change_pct": round(100 * (m["worker_cost_rs"] - b["worker_cost_rs"]) / b["worker_cost_rs"], 1),
        "margin_pp": round(m["contribution_margin_pct"] - b["contribution_margin_pct"], 1),
        "avg_arrival_change_min": round(m["avg_arrival_min"] - b["avg_arrival_min"], 1),
    }
    res["delta"] = {
        "sla_requests_pp": round(o["sla_10min_pct_of_requests"] - b["sla_10min_pct_of_requests"], 1),
        "fill_rate_pp": round(o["fill_rate_pct"] - b["fill_rate_pct"], 1),
        "extra_completed_bookings": int(opt["all"]["completed"] - base["all"]["completed"]),
        "revenue_uplift_pct": round(100 * (o["revenue_rs"] - b["revenue_rs"]) / b["revenue_rs"], 1),
        "utilisation_pp": round(o["utilisation_pct"] - b["utilisation_pct"], 1),
        "avg_arrival_change_min": round(o["avg_arrival_min"] - b["avg_arrival_min"], 1),
    }
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "roster_experiment.json").write_text(json.dumps(res, indent=2))

    con.execute("DROP TABLE IF EXISTS roster_experiment")
    con.execute("""CREATE TABLE roster_experiment (zone_name TEXT, arm TEXT, bookings INTEGER, fill_rate_pct REAL,
                   sla_10min_pct_of_requests REAL, cancelled_pct REAL, utilisation_pct REAL, revenue_rs INTEGER)""")
    for zn, v in res["by_zone"].items():
        for arm in ("baseline", "optimised", "mixed_peak_shifts"):
            s = v[arm]
            con.execute("INSERT INTO roster_experiment VALUES (?,?,?,?,?,?,?,?)",
                        (zn, arm, s["bookings"], s["fill_rate_pct"], s["sla_10min_pct_of_requests"],
                         s["cancelled_pct"], s["utilisation_pct"], s["revenue_rs"]))
    con.commit()
    print(json.dumps({"baseline": b, "optimised": o, "mixed": m, "delta": res["delta"],
                      "delta_mixed": res["delta_mixed"]}, indent=2))
    for h, v in res["by_hour"].items():
        print(h, v["baseline"]["sla_10min_pct_of_requests"], v["optimised"]["sla_10min_pct_of_requests"],
              v["mixed_peak_shifts"]["sla_10min_pct_of_requests"], "| lost", round(100 - v["baseline"]["fill_rate_pct"], 1),
              round(100 - v["mixed_peak_shifts"]["fill_rate_pct"], 1))
    print("mixed HSR:", res["example_mixed_roster"]["HSR Layout"])


if __name__ == "__main__":
    main()
