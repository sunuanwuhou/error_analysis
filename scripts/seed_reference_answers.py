# -*- coding: utf-8 -*-
"""网搜参考答案入库 —— 每题 2 个参考答案，带来源出处。

数据文件 scripts/ref_answers_data.json 结构：
{
  "题目id前缀": [
    {"label":"参考答案一","source":"华图教育·2026广东省考","text":"..."},
    {"label":"参考答案二","source":"中公教育·2026广东省考","text":"..."}
  ],
  ...
}
按题目 id 前缀 upsert 到 ib_questions.reference_answers (JSON 数组)。
用法：python scripts/seed_reference_answers.py [--stats]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, "/app/backend")
from database import get_conn

ROOT = Path("/app")
DATA_FILE = ROOT / "scripts/ref_answers_data.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    with get_conn() as conn:
        resolved = 0
        updated = 0
        for prefix, answers in data.items():
            q = conn.execute(
                "SELECT id FROM ib_questions WHERE id LIKE %s LIMIT 1", (prefix + "%",)
            ).fetchone()
            if not q:
                print("MISS question:", prefix)
                continue
            resolved += 1
            payload = json.dumps(answers, ensure_ascii=False)
            conn.execute(
                "UPDATE ib_questions SET reference_answers=%s WHERE id=%s",
                (payload, q["id"]),
            )
            updated += 1
        conn.commit()
    print(f"OK resolved={resolved} updated={updated}")

    if args.stats:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT reference_answers FROM ib_questions WHERE status='active'"
            ).fetchall()
            n_with = sum(1 for r in rows if r["reference_answers"] and r["reference_answers"] != "[]")
            print(f"active题有参考答案: {n_with}/{len(rows)}")
            dist = {}
            for r in rows:
                try:
                    arr = json.loads(r["reference_answers"] or "[]")
                except Exception:
                    arr = []
                dist[len(arr)] = dist.get(len(arr), 0) + 1
            print("答案数分布:", dict(sorted(dist.items())))


if __name__ == "__main__":
    main()
