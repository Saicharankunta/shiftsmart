# PRD: Smart Shift Rostering

**Author:** Kunta Sai Charan · **Status:** Proposal · **Data:** simulated (see README)

## 1. Problem
The 10-minute promise breaks at the two daily peaks, not because there are too few workers.

- Over weeks 9–12, only **60.6%** of requests got a worker within 10 minutes. At **7 PM** it was **27.8%**, and at **6 AM** it was **7.3%**, because no shift starts before 7.
- **11.3%** of requests were cancelled after the customer saw the ETA.
- Meanwhile, at **2 PM**, 94.6% of requests were on time and workers were idle. The fixed 07–15 / 14–22 roster puts capacity where demand isn't.
- Late visits hurt the business. Average rating falls from **4.72** (≤10 min) to **3.90** (>20 min). In the model, customers with a late first visit rebook less within 30 days: **67%** vs **82%** for on-time.

## 2. Users
| User | Need |
|---|---|
| Zone ops manager | A weekly roster per hub that hits the 10-minute target within the budget |
| Worker (pro) | Predictable shifts; the option to take shorter peak shifts |
| Customer | A worker in 10 minutes at 8–10 AM and 6–8 PM, when they actually book |

## 3. Proposal
A weekly roster generator inside the ops tool:
1. **Forecast** hourly workload per zone from the last 4 weeks (bookings × service + travel time).
2. **Optimise** a roster of 8-hour shifts (start 06:00–15:00) plus **4-hour peak shifts** (start 06:00–19:00) under the zone's weekly rupee budget. 4-hour shifts cost 13% more per hour.
3. **Publish** the roster to the worker app; workers opt into peak slots.
4. **Monitor** the hourly on-time rate per zone; alert the zone manager when any hour drops below 60% for 3 days.

## 4. Evidence (replay experiment)
Weeks 9–12 bookings (49,020 requests) were replayed through three rosters with the same per-zone budget:

| Metric | Today | Demand-aware 8-h | 8-h + 4-h peak |
|---|---|---|---|
| On-time within 10 min (% of requests) | 60.6% | 64.3% | **73.7%** |
| Fill rate | 88.1% | 91.4% | **94.4%** |
| Cancelled after ETA | 11.3% | 8.6% | **5.4%** |
| Worker utilisation | 68.4% | 70.9% | **79.3%** |
| Revenue (₹ lakh) | 51.8 | 53.7 | **55.5** (+7.2%) |
| Worker cost (₹ lakh) | 59.5 | 59.5 | **58.9** (−1.0%) |
| Contribution margin | −14.9% | −10.8% | **−6.2%** |

Demand-aware 8-hour shifts alone are not enough: the morning (9 AM) and evening (7 PM) peaks are about 10 hours apart, so no 8-hour shift covers both.

## 5. Success metrics
- **Primary:** hourly on-time rate ≥ 70% in every hour, 07:00–21:00, per zone.
- **Secondary:** cancellations after ETA < 6%; contribution margin up ≥ 5 points; utilisation 75–82%.
- **Guardrails:** worker weekly earnings not lower than today; peak-shift fill (workers opting in) ≥ 90%; midday on-time not below 65%.

## 6. Rollout
1. **Pilot (2 weeks):** Electronic City and Bellandur, the two worst zones (46% and 52% on-time). Control: Sarjapur Road.
2. **Read-out:** compare hourly on-time, cancellations and worker earnings against the control zone.
3. **Scale:** all Bengaluru zones, then other cities, re-running the forecast weekly.

## 7. Risks and open questions
- **Worker supply for 4-hour shifts.** Will enough pros take short peak shifts? Test with an opt-in survey and a peak-hour bonus.
- **Midday dip.** On-time falls from about 90% to about 70% at 12–16 h. Is a flat 70%+ better than great middays and broken peaks? The customer and margin data say yes.
- **Forecast drift** (festivals, rain). Add day-of-week and weather features; keep a 10% float pool.
- **Model limits.** Replay keeps demand fixed; better service would also raise demand, so gains are likely understated.
