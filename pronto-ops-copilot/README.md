# ShiftSmart: Shift Planner for a Pronto-Style Home-Services App

**Why does a 10-minute house-help service miss its promise, and how do we fix it without hiring?**

An end-to-end ops analytics project on a simulated 10-minute house-help operation in Bengaluru: data → SQL metrics → root cause → a costed fix tested by replay → PRD → an AI copilot that lets ops managers ask questions in plain English.

> **All data is simulated** (`sim/simulate.py`, seed 7). It is built to resemble public descriptions of instant home services (hub per micro-market, shift-based workers, 10-minute dispatch, high repeat frequency). It is not Pronto's data.

## Key result
With the **same rupee budget**, replacing the fixed 07–15 / 14–22 roster with demand-aware **8-hour + 4-hour peak shifts**:

| Weeks 9–12, 49,020 requests | Today | 8-h + 4-h peak shifts |
|---|---|---|
| Worker at the door within 10 min | 60.6% | **73.7%** (+13.1 pts) |
| On-time at 7 PM | 27.8% | **78.9%** |
| Cancelled after seeing ETA | 11.3% | **5.4%** |
| Completed bookings | — | **+3,093** in 4 weeks |
| Revenue / worker cost | — | **+7.2% / −1.0%** |
| Contribution margin | −14.9% | **−6.2%** |

Trade-off: midday on-time drops from about 90% to about 70%. Full write-up: [`docs/PRD_smart_shift_rostering.md`](docs/PRD_smart_shift_rostering.md). Dashboard: [`dashboard/index.html`](dashboard/index.html).

## What's inside
| Step | File | What it does |
|---|---|---|
| 1. Simulate | `sim/simulate.py`, `sim/schema.sql` | 12 weeks, 10 zones, 93,562 requests, 26,822 customers, 335 workers. Queue-based dispatch: arrival = wait for a free worker + travel. Customers cancel if the ETA exceeds their patience and churn more after late visits. |
| 2. Analyse | `analysis/run_analysis.py` → `analysis/queries.sql` | Weekly KPIs, on-time by hour and zone, unit economics, first-visit cohort retention, repeat gap, top-decile frequency (CTEs, window functions) |
| 3. Experiment | `analysis/roster_experiment.py` | Forecast hourly workload → greedy roster optimiser → replay the identical weeks 9–12 bookings through 3 rosters. The replayed baseline is asserted to match the logged data exactly. |
| 4. Decide | `docs/PRD_smart_shift_rostering.md` | Problem, evidence, success metrics, guardrails, pilot design |
| 5. Copilot | `agent/sql_agent.py` | LangGraph text-to-SQL: schema with column comments + business definitions → SQL → guardrail (single read-only SELECT, read-only connection) → execute → self-repair on error (max 2) → plain-English answer |
| 6. Evaluate | `eval/build_eval_set.py`, `eval/run_eval.py` | 50 hand-written ops questions (16 easy / 19 medium / 15 hard) with verified gold SQL; execution-accuracy scoring; `--no-rules` ablation |
| 7. Show | `dashboard/build_dashboard.py` → `dashboard/index.html` | Self-contained dashboard, no libraries, works on GitHub Pages |

## Run it
```bash
python sim/simulate.py                 # ~5 s -> data/pronto_ops.db
python analysis/run_analysis.py
python analysis/roster_experiment.py
python dashboard/build_dashboard.py    # open dashboard/index.html

# copilot (needs an LLM key; Groq has a free tier)
pip install -r requirements.txt
export GROQ_API_KEY=...
python agent/sql_agent.py "Which zones missed the 10-minute promise most at 7 PM in November?"
python eval/run_eval.py                # execution accuracy on 50 questions
python eval/run_eval.py --no-rules     # ablation: without business definitions
python eval/run_eval.py --oracle       # sanity check of the grader (100%)
```
Steps 1–4 and 7 need only Python 3.10+ with NumPy.

## Assumptions
Hourly demand peaks at about 9 AM and 7 PM, with zone-specific mixes. Weekends run +20–25%. Signups grow ~6% a week. Service takes 45–60 min; travel 4.5–7 min median by zone. Customer patience has a 30-min median. Workers are paid ₹750 per 8-h shift; 4-h shifts cost 13% more per hour. Staffing targets 62% utilisation from last week's volume. Churn rises after late or unserved visits (a modelled behaviour, not a finding).
