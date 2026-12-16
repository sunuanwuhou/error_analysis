#!/usr/bin/env python3
"""把 WorkBuddy 离线生成的「内容诊断」写回 ib_coaching_records.ai_report。

- 只按 record_id 更新已有训练记录，不新建记录；
- 默认只填空诊断，--force 才覆盖；
- 网页运行时不调用 AI，只读取展示 ai_report。

输入 JSONL 每行：
  {"record_id": "...", "diagnosis": "诊断正文"}

用法（容器内）：
  python /app/scripts/seed_coaching_diagnoses.py --input data/interview/coaching_diagnoses_v1.jsonl
  python /app/scripts/seed_coaching_diagnoses.py --force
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
DEFAULT_IN = ROOT / "data" / "interview" / "coaching_diagnoses_v1.jsonl"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=DEFAULT_IN)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    rows = [json.loads(line) for line in args.input.read_text(encoding="utf-8").splitlines() if line.strip()]
    summary = {"rows_in_file": len(rows), "updated": 0, "skipped_no_record": 0, "skipped_existing": 0, "empty_text": 0}

    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            for r in rows:
                rid = str(r.get("record_id") or "").strip()
                text = str(r.get("diagnosis") or r.get("ai_report") or "").strip()
                if not rid or not text:
                    summary["empty_text"] += 1
                    continue
                cur.execute(
                    "SELECT id, status, ai_report FROM ib_coaching_records WHERE id=%s",
                    (rid,),
                )
                old = cur.fetchone()
                if not old or str(old["status"] or "") != "finished":
                    summary["skipped_no_record"] += 1
                    continue
                if str(old["ai_report"] or "").strip() and not args.force:
                    summary["skipped_existing"] += 1
                    continue
                cur.execute(
                    "UPDATE ib_coaching_records SET ai_report=%s WHERE id=%s",
                    (text, rid),
                )
                summary["updated"] += 1
        conn.commit()

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
