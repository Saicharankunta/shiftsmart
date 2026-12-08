# ShiftSmart: Shift Planner for a Pronto-Style Home-Services App

Why does a 10-minute home-services app miss its promise at rush hour, and how do we fix it without hiring?

**Simulated data** (93K bookings, 10 Bengaluru zones, 12 weeks). Not Pronto's data.

| Result (same budget) | Before | After |
|---|---|---|
| Worker at the door within 10 min | 61% | **74%** |
| On-time at 7 PM | 28% | **79%** |
| Cancellations | 11.3% | **5.4%** |
| Revenue | — | **+7.2%** |

- Root cause: fixed shift timings, not headcount
- Fix: demand-based roster with 4-hour peak shifts (greedy optimiser, tested by replaying 49K bookings)
- SQL copilot (LangGraph): **88% accuracy** on a 50-question test

Full project, code and PRD: [pronto-ops-copilot/](pronto-ops-copilot/) · Dashboard: `pronto-ops-copilot/dashboard/index.html`
