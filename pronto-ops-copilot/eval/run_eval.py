"""Execution-accuracy eval for the Ops Copilot.

A prediction is correct when its result matches the gold result: same number of rows, and every
gold column's values (rounded to 1 decimal, order-insensitive) appear as one of the predicted
columns. Extra label columns in the prediction are allowed.

    python eval/run_eval.py               # runs the LLM agent on all 50 questions
    python eval/run_eval.py --oracle      # sanity check: feeds gold SQL back in (must be 100%)
    python eval/run_eval.py --no-rules    # ablation: agent without the business-rules block
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agent"))


def norm(v):
    if isinstance(v, float):
        return round(v, 1)
    if isinstance(v, (int, bool)):
        return round(float(v), 1)
    return str(v).strip().lower() if v is not None else None


def column_bags(rows):
    if not rows:
        return []
    return [sorted((norm(r[i]) for r in rows), key=lambda x: (x is None, str(x))) for i in range(len(rows[0]))]


def matches(gold_rows, pred_rows) -> bool:
    if len(gold_rows) != len(pred_rows):
        return False
    pred_cols = column_bags(pred_rows)
    return all(any(g == p for p in pred_cols) for g in column_bags(gold_rows))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--oracle", action="store_true")
    ap.add_argument("--no-rules", action="store_true")
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()

    items = json.loads((ROOT / "eval" / "questions.json").read_text())[: args.limit]
    con = sqlite3.connect(ROOT / "data" / "pronto_ops.db")

    graph = None
    if not args.oracle:
        import sql_agent
        if args.no_rules:
            sql_agent.SYSTEM = sql_agent.SYSTEM.replace(sql_agent.BUSINESS_RULES, "")
        graph = sql_agent.build_graph(with_answer=False)

    results, by_diff, retries_used = [], Counter(), 0
    t0 = time.time()
    for it in items:
        gold = con.execute(it["gold_sql"]).fetchall()
        if args.oracle:
            sql, err, attempts = it["gold_sql"], "", 0
        else:
            for wait in (0, 20, 40, 60):           # free-tier rate limits: wait and retry
                try:
                    time.sleep(wait)
                    out = sql_agent.ask(it["question"], graph)
                    break
                except Exception as e:  # noqa: BLE001
                    out = {"sql": "", "error": f"{type(e).__name__}: {str(e)[:120]}"}
                    print(f"      retrying Q{it['id']} after error: {type(e).__name__}")
            sql, err, attempts = out.get("sql", ""), out.get("error", ""), out.get("attempts", 0)
            time.sleep(1.5)
            retries_used += attempts > 0
        try:
            pred = con.execute(sql).fetchall() if sql and not err else []
            ok = matches(gold, pred)
        except Exception as e:  # noqa: BLE001
            ok, err = False, str(e)
        by_diff[(it["difficulty"], ok)] += 1
        results.append({**it, "pred_sql": sql, "correct": ok, "error": err, "retries": attempts})
        print(f"[{'OK ' if ok else 'BAD'}] Q{it['id']:>2} ({it['difficulty']}) {it['question'][:70]}")

    n = len(results)
    acc = sum(r["correct"] for r in results) / n
    summary = {
        "mode": "oracle" if args.oracle else ("agent_no_rules" if args.no_rules else "agent"),
        "questions": n, "execution_accuracy_pct": round(100 * acc, 1),
        "by_difficulty": {d: f"{by_diff[(d, True)]}/{by_diff[(d, True)] + by_diff[(d, False)]}"
                          for d in ("easy", "medium", "hard")},
        "questions_needing_repair_retry": retries_used,
        "seconds": round(time.time() - t0, 1),
    }
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / f"eval_{summary['mode']}.json").write_text(json.dumps({"summary": summary, "results": results}, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
