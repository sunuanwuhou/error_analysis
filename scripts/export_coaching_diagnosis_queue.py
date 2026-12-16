#!/usr/bin/env python3
"""导出「已完成但还没有内容诊断」的引导训练记录，供 WorkBuddy 离线批量写诊断。

网页运行时不接 AI：训练完成后记录落库，本脚本把作答原文导出成 JSONL，
WorkBuddy 读它生成诊断报告，再由 seed_coaching_diagnoses.py 写回 ai_report。

用法（容器内）：
  python /app/scripts/export_coaching_diagnosis_queue.py
  python /app/scripts/export_coaching_diagnosis_queue.py --limit 20 --out data/interview/diagnosis_queue_v1.jsonl
  python /app/scripts/export_coaching_diagnosis_queue.py --include-diagnosed  # 重跑诊断
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "interview" / "diagnosis_queue_v1.jsonl"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--limit", type=int, default=0, help="0 表示不限")
    ap.add_argument("--include-diagnosed", action="store_true", help="连已有诊断的记录也导出（供重跑）")
    args = ap.parse_args()

    where = "WHERE r.status='finished'"
    if not args.include_diagnosed:
        where += " AND COALESCE(r.ai_report,'')=''"
    sql = f"""
        SELECT r.id, r.question_id, r.question_title, r.theory_id, r.source,
               r.created_at, r.finished_at, r.time_spent_sec, r.ai_report
        FROM ib_coaching_records r
        {where}
        ORDER BY r.created_at DESC
    """
    params: tuple[object, ...] = ()
    if args.limit > 0:
        sql += " LIMIT %s"
        params = (args.limit,)

    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            out = []
            for r in rows:
                cur.execute(
                    """SELECT step_no, step_key, step_title, guide_question, my_answer,
                              time_spent_sec, reference, model_answer, example_ids
                       FROM ib_coaching_steps
                       WHERE record_id=%s ORDER BY step_no""",
                    (r["id"],),
                )
                steps = []
                for s in cur.fetchall():
                    steps.append({
                        "step_no": int(s["step_no"]),
                        "step_key": str(s["step_key"] or ""),
                        "step_title": str(s["step_title"] or ""),
                        "guide_question": str(s["guide_question"] or ""),
                        "my_answer": str(s["my_answer"] or ""),
                        "time_spent_sec": int(s["time_spent_sec"] or 0),
                        "reference": str(s["reference"] or ""),
                        "model_answer": str(s["model_answer"] or ""),
                        "example_ids": json.loads(s["example_ids"] or "[]"),
                    })
                out.append({
                    "record_id": str(r["id"]),
                    "question_id": str(r["question_id"] or ""),
                    "question_title": str(r["question_title"] or ""),
                    "theory_id": str(r["theory_id"] or ""),
                    "source": str(r["source"] or ""),
                    "created_at": str(r["created_at"] or ""),
                    "finished_at": str(r["finished_at"] or ""),
                    "total_time_sec": int(r["time_spent_sec"] or 0),
                    "steps": steps,
                })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in out) + ("\n" if out else ""),
        encoding="utf-8",
    )
    print(json.dumps({
        "out": str(args.out),
        "records": len(out),
        "steps": sum(len(x["steps"]) for x in out),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
