"""Simulate 12 weeks of a 10-minute house-help operation in Bengaluru (Pronto-style).

All data is SIMULATED. Parameters are illustrative, chosen to resemble public descriptions of
instant home-services (hub per micro-market, shift-based workers, ~10-minute dispatch promise,
high repeat frequency). Nothing here is Pronto's real data.

Mechanics
---------
* 10 Bengaluru zones, each served from one hub. Operating hours 06:00-23:00.
* Customers sign up daily (growing); each has a personal booking frequency (heavy-tailed).
* Every booking is dispatched to the worker in that zone who can start soonest.
  arrival_minutes = queue wait + travel. A customer sees the ETA and cancels if it exceeds
  their patience. No worker before closing -> 'unfulfilled'.
* Late arrivals raise the chance that a customer churns (never books again).
* Ops staffs each zone weekly from last week's volume and uses a fixed two-shift roster
  (07-15 and 14-22, split 50/50) -- the "status quo" that the experiment later challenges.
Writes data/pronto_ops.db (SQLite) + data/replay_streams.pkl (for the roster experiment).
"""
from __future__ import annotations

import math
import pickle
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SEED = 7
WEEKS = 12
START = date(2026, 9, 7)           # Monday
OPEN_H, CLOSE_H = 6, 23
SLA_MIN = 10

# zone, lat, lon, evening_share (0=morning-heavy .. 1=evening-heavy), demand scale, avg travel (min)
ZONES = [
    ("HSR Layout",        12.9116, 77.6474, 0.70, 1.30, 4.5),
    ("Koramangala",       12.9352, 77.6245, 0.62, 1.25, 5.0),
    ("Bellandur",         12.9257, 77.6764, 0.74, 1.10, 5.5),
    ("Sarjapur Road",     12.9010, 77.6870, 0.68, 0.95, 6.5),
    ("Whitefield",        12.9698, 77.7500, 0.45, 1.15, 6.0),
    ("Marathahalli",      12.9569, 77.7011, 0.50, 0.90, 5.5),
    ("Indiranagar",       12.9784, 77.6408, 0.40, 1.05, 4.5),
    ("Electronic City",   12.8452, 77.6602, 0.30, 0.75, 7.0),
    ("JP Nagar",          12.9063, 77.5857, 0.55, 0.85, 5.0),
    ("Hebbal",            13.0358, 77.5970, 0.48, 0.70, 6.5),
]

SERVICES = [  # name, share, mean minutes, price per minute (Rs)
    ("Cleaning",       0.55, 60, 2.2),
    ("Utensils",       0.25, 45, 2.2),
    ("Laundry",        0.12, 45, 2.0),
    ("Cooking prep",   0.08, 60, 2.4),
]
CHANNELS = [("Referral", 0.30), ("Instagram", 0.25), ("Google", 0.20), ("Society WhatsApp", 0.15), ("Offline flyer", 0.10)]
DOW_FACTOR = [0.92, 0.90, 0.92, 0.95, 1.00, 1.20, 1.25]          # Mon..Sun
SHIFT_PAY = 750                                                   # Rs per 8-h shift (illustrative)


def hourly_profile(evening_share: float) -> np.ndarray:
    """Relative booking intensity per hour 0..23 (zero outside operating hours)."""
    h = np.arange(24) + 0.5
    morning = np.exp(-0.5 * ((h - 9.0) / 1.4) ** 2)
    evening = np.exp(-0.5 * ((h - 18.8) / 1.5) ** 2)
    midday = 0.25 * np.exp(-0.5 * ((h - 13.5) / 2.5) ** 2)
    p = (1 - evening_share) * morning + evening_share * evening + midday + 0.04
    p[: OPEN_H] = 0
    p[CLOSE_H - 1:] = 0          # last bookings accepted until 22:00
    return p / p.sum()


def baseline_roster(headcount: int) -> list[tuple[int, int]]:
    """Status quo: two fixed 8-h shifts, 07-15 and 14-22, split evenly."""
    a = headcount // 2 + headcount % 2
    return [(7, 15)] * a + [(14, 22)] * (headcount - a)


def dispatch_day(bookings, roster, rng_travel=None):
    """Simulate one zone-day. bookings: list of dicts with t (min from midnight), dur, travel,
    patience. roster: list of (start_h, end_h). Returns per-booking outcomes + per-worker busy min."""
    free_at = [s * 60 for s, _ in roster]
    end_at = [e * 60 for _, e in roster]
    busy = [0.0] * len(roster)
    out = []
    for b in bookings:
        t = b["t"]
        best, best_start = None, math.inf
        for w in range(len(roster)):
            start = max(t, free_at[w])
            if start + 15 > end_at[w]:           # cannot start a job in the last 15 min of shift
                continue
            if start < best_start:
                best, best_start = w, start
        if best is None:
            out.append({"status": "unfulfilled", "worker": None, "arrival": None})
            continue
        arrival = (best_start - t) + b["travel"]
        if arrival > b["patience"]:
            out.append({"status": "cancelled", "worker": None, "arrival": arrival})
            continue
        finish = best_start + b["travel"] + b["dur"]
        busy[best] += b["travel"] + b["dur"]
        free_at[best] = finish
        out.append({"status": "completed", "worker": best, "arrival": arrival})
    return out, busy


def main():
    rng = np.random.default_rng(SEED)
    DATA.mkdir(exist_ok=True)
    db = DATA / "pronto_ops.db"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    cur = con.cursor()
    cur.executescript(open(ROOT / "sim" / "schema.sql").read())

    for zid, (name, lat, lon, ev, scale, trav) in enumerate(ZONES, 1):
        cur.execute("INSERT INTO zones VALUES (?,?,?,?,?)", (zid, name, lat, lon, "Bengaluru"))

    profiles = {z: hourly_profile(ZONES[z - 1][3]) for z in range(1, 11)}
    svc_p = np.array([s[1] for s in SERVICES])
    ch_p = np.array([c[1] for c in CHANNELS])

    customers = {}          # id -> dict(zone, freq, active)
    next_cid = 1
    next_bid = 1
    next_wid = 1
    workers_by_zone = {z: [] for z in range(1, 11)}
    weekly_volume = {z: [] for z in range(1, 11)}
    replay = []             # bookings of weeks 9-12 (+ headcount) for the roster experiment
    days = WEEKS * 7

    for d in range(days):
        day = START + timedelta(days=d)
        week = d // 7 + 1
        dow = day.weekday()

        # ---- weekly staffing (Monday): size headcount from last week's work hours
        if dow == 0:
            for z in range(1, 11):
                if week == 1:
                    need = 6
                else:
                    last = weekly_volume[z][-1]          # (bookings, work_minutes) last week
                    work_per_day = last[1] / 7
                    need = max(4, math.ceil(work_per_day / (8 * 60 * 0.62)))   # target 62% utilisation
                while len(workers_by_zone[z]) < need:
                    cur.execute("INSERT INTO workers VALUES (?,?,?,?)",
                                (next_wid, z, day.isoformat(), round(float(rng.uniform(4.2, 4.9)), 1)))
                    workers_by_zone[z].append(next_wid)
                    next_wid += 1
                weekly_volume[z].append([0, 0.0])

        for z in range(1, 11):
            name, lat, lon, ev, scale, trav = ZONES[z - 1]
            # ---- new signups (growing ~6%/week, weekend bump)
            lam = 22 * scale * (1.06 ** (week - 1)) * (1.15 if dow >= 5 else 1.0)
            for _ in range(rng.poisson(lam)):
                freq = float(np.clip(rng.lognormal(math.log(0.09), 0.85), 0.01, 0.6))
                ch = CHANNELS[rng.choice(len(CHANNELS), p=ch_p)][0]
                customers[next_cid] = {"zone": z, "freq": freq, "active": True, "first": None}
                cur.execute("INSERT INTO customers VALUES (?,?,?,?)", (next_cid, z, day.isoformat(), ch))
                next_cid += 1

            # ---- who books today
            todays = []
            for cid, c in customers.items():
                if c["zone"] != z or not c["active"]:
                    continue
                p = c["freq"] * DOW_FACTOR[dow]
                if c["first"] is None:
                    p = max(p, 0.55)                        # most new signups book within days
                if rng.random() < p:
                    todays.append(cid)
            prof = profiles[z]
            bookings = []
            for cid in todays:
                hour = rng.choice(24, p=prof)
                s = rng.choice(len(SERVICES), p=svc_p)
                dur = max(20.0, float(rng.normal(SERVICES[s][2], 8)))
                bookings.append({
                    "cid": cid, "t": hour * 60 + float(rng.uniform(0, 60)), "svc": s, "dur": dur,
                    "travel": float(np.clip(rng.lognormal(math.log(trav), 0.35), 2, 20)),
                    "patience": float(np.clip(rng.lognormal(math.log(30), 0.5), 8, 120)),
                    "rated": rng.random(),
                })
            bookings.sort(key=lambda b: b["t"])
            roster = baseline_roster(len(workers_by_zone[z]))
            outs, busy = dispatch_day(bookings, roster)

            if week >= 9:
                replay.append({"zone": z, "date": day.isoformat(), "week": week,
                               "headcount": len(roster), "bookings": bookings})

            wv = weekly_volume[z][-1]
            for b, o in zip(bookings, outs):
                c = customers[b["cid"]]
                first = c["first"] is None
                if first:
                    c["first"] = day
                ts = day.isoformat() + " " + f"{int(b['t'] // 60):02d}:{int(b['t'] % 60):02d}"
                wid = workers_by_zone[z][o["worker"]] if o["worker"] is not None else None
                svc = SERVICES[b["svc"]]
                price = round(svc[3] * b["dur"]) if o["status"] == "completed" else 0
                arr = round(o["arrival"], 1) if o["arrival"] is not None else None
                rating = None
                if o["status"] == "completed" and b["rated"] < 0.45:
                    base = 4.8 - (0.9 if arr > 20 else 0.4 if arr > SLA_MIN else 0)
                    rating = int(np.clip(round(rng.normal(base, 0.5)), 1, 5))
                cur.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (next_bid, b["cid"], z, ts, int(b["t"] // 60), svc[0], o["status"], wid,
                             arr, round(b["dur"]), price, rating))
                next_bid += 1
                if o["status"] == "completed":
                    wv[0] += 1
                    wv[1] += b["dur"] + b["travel"]
                # ---- churn: higher after a bad experience, much higher on a first booking
                churn = 0.035
                if o["status"] != "completed":
                    churn += 0.22
                elif arr > 20:
                    churn += 0.14
                elif arr > SLA_MIN:
                    churn += 0.05
                if first:
                    churn *= 1.6
                if rng.random() < churn:
                    c["active"] = False

            for (s, e), wid, bm in zip(roster, workers_by_zone[z], busy):
                cur.execute("INSERT INTO shifts (worker_id, zone_id, shift_date, start_hour, end_hour, busy_minutes, pay_rs) VALUES (?,?,?,?,?,?,?)",
                            (wid, z, day.isoformat(), s, e, round(bm, 1), SHIFT_PAY))
        if d % 14 == 13:
            print(f"  simulated week {week}: {next_bid - 1:,} bookings, {len(customers):,} customers", file=sys.stderr)

    con.commit()
    con.close()
    with open(DATA / "replay_streams.pkl", "wb") as f:
        pickle.dump({"replay": replay, "zones": ZONES, "open_h": OPEN_H, "close_h": CLOSE_H}, f)
    print(f"done: {next_bid - 1:,} bookings, {next_cid - 1:,} customers, {next_wid - 1} workers")


if __name__ == "__main__":
    main()
