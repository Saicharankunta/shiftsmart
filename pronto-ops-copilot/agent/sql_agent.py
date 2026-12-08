"""Ops Copilot: plain-English questions -> safe SQL -> answer, as a LangGraph state machine.

    schema_context -> generate_sql -> guardrail -> execute --ok--> answer
                          ^                          |
                          +------- repair <---- error (max 2 retries)

Run:   export GROQ_API_KEY=...        (or OPENAI_API_KEY / ANTHROPIC_API_KEY, see make_llm)
       python agent/sql_agent.py "Which zones missed the 10-minute promise most at 7 PM in November?"
pip:   langgraph langchain-core langchain-groq   (or langchain-openai / langchain-anthropic)
"""
from __future__ import annotations

import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "pronto_ops.db"
SCHEMA = (ROOT / "sim" / "schema.sql").read_text()
MAX_RETRIES = 2
ROW_LIMIT = 200

BUSINESS_RULES = """Business definitions (always apply):
- "on time" / "within SLA" / "10-minute promise met" = status='completed' AND arrival_minutes <= 10.
- On-time rate = on-time bookings / ALL booking requests (not just completed), unless asked "of completed".
- Fill rate = completed / all requests. "Lost" = status IN ('cancelled','unfulfilled').
- Utilisation = SUM(busy_minutes) / SUM((end_hour-start_hour)*60) from shifts.
- Revenue = SUM(price_rs). Worker cost = SUM(pay_rs). Contribution margin = (revenue - cost) / revenue.
- Dates are text: use created_at >= 'YYYY-MM-DD' AND created_at < 'YYYY-MM-DD'; months by substr(created_at,1,7).
- Data covers 2026-09-07 to 2026-11-29. Express percentages as 0-100 rounded to 1 decimal.
- Peak hours: morning 8-10, evening 17-20 (hour_of_day)."""

SYSTEM = f"""You are an analytics copilot for a 10-minute house-help operations team.
Write ONE SQLite SELECT query that answers the question. Use only tables/columns in the schema.
Return only the SQL, no explanation, no markdown fences.

SCHEMA (with column comments):
{SCHEMA}

{BUSINESS_RULES}"""


class State(TypedDict, total=False):
    question: str
    sql: str
    error: str
    rows: list
    columns: list
    attempts: int
    answer: str


# ---------------------------------------------------------------- guardrails
FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum|reindex)\b", re.I)


def check_sql(sql: str) -> str | None:
    """Return an error message if the SQL is not a single read-only SELECT/WITH."""
    s = sql.strip().rstrip(";").strip()
    if ";" in s:
        return "Only one statement is allowed."
    if not re.match(r"^(select|with)\b", s, re.I):
        return "Only SELECT queries are allowed."
    if FORBIDDEN.search(s):
        return "Query contains a forbidden keyword (write/DDL/PRAGMA)."
    return None


def clean_sql(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)       # reasoning models
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    return (m.group(1) if m else text).strip().rstrip(";")


def run_sql(sql: str):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)                 # read-only connection
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return cols, cur.fetchmany(ROW_LIMIT)
    finally:
        con.close()


# ---------------------------------------------------------------- LLM
def make_llm():
    if os.getenv("GROQ_API_KEY"):
        from langchain_groq import ChatGroq
        return ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), temperature=0, max_retries=8)
    if os.getenv("ANTHROPIC_API_KEY"):
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5"), temperature=0)
    if os.getenv("OPENAI_API_KEY"):
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
    sys.exit("Set GROQ_API_KEY, ANTHROPIC_API_KEY or OPENAI_API_KEY.")


def build_graph(llm=None, with_answer=True):
    from langchain_core.messages import HumanMessage, SystemMessage
    from langgraph.graph import END, StateGraph

    llm = llm or make_llm()

    def generate_sql(state: State) -> State:
        msg = llm.invoke([SystemMessage(SYSTEM), HumanMessage(state["question"])])
        return {"sql": clean_sql(msg.content), "attempts": state.get("attempts", 0), "error": ""}

    def guardrail(state: State) -> State:
        err = check_sql(state["sql"])
        return {"error": err or ""}

    def execute(state: State) -> State:
        try:
            cols, rows = run_sql(state["sql"])
            return {"columns": cols, "rows": rows, "error": ""}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}

    def repair(state: State) -> State:
        prompt = (f"Question: {state['question']}\n\nYour previous SQL:\n{state['sql']}\n\n"
                  f"It failed with: {state['error']}\n\nReturn a corrected single SELECT query only.")
        msg = llm.invoke([SystemMessage(SYSTEM), HumanMessage(prompt)])
        return {"sql": clean_sql(msg.content), "attempts": state.get("attempts", 0) + 1, "error": ""}

    def answer(state: State) -> State:
        if not with_answer:                       # eval mode: grading needs only the SQL
            return {"answer": ""}
        if state.get("error"):
            return {"answer": f"Could not answer safely: {state['error']}"}
        preview = "\n".join(str(r) for r in state["rows"][:30])
        prompt = (f"Question: {state['question']}\nSQL: {state['sql']}\nColumns: {state['columns']}\n"
                  f"Rows:\n{preview}\n\nAnswer in 1-3 sentences for an ops manager, with the key numbers.")
        msg = llm.invoke([HumanMessage(prompt)])
        return {"answer": clean_sql(msg.content) if "<think>" in msg.content else msg.content}

    def after_check(state: State) -> str:
        if not state.get("error"):
            return "ok"
        return "retry" if state.get("attempts", 0) < MAX_RETRIES else "give_up"

    g = StateGraph(State)
    for name, fn in [("generate_sql", generate_sql), ("guardrail", guardrail), ("execute", execute),
                     ("repair", repair), ("answer", answer)]:
        g.add_node(name, fn)
    g.set_entry_point("generate_sql")
    g.add_edge("generate_sql", "guardrail")
    g.add_conditional_edges("guardrail", after_check, {"ok": "execute", "retry": "repair", "give_up": "answer"})
    g.add_conditional_edges("execute", after_check, {"ok": "answer", "retry": "repair", "give_up": "answer"})
    g.add_edge("repair", "guardrail")
    g.add_edge("answer", END)
    return g.compile()


def ask(question: str, graph=None) -> State:
    graph = graph or build_graph()
    return graph.invoke({"question": question, "attempts": 0})


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "What was the on-time rate by zone in November?"
    out = ask(q)
    print("SQL:\n", out.get("sql"), "\n\nANSWER:\n", out.get("answer"))
