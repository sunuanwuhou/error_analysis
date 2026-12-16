#!/usr/bin/env python3
"""把 WorkBuddy 批量生成的示范答案写入 ib_coaching_prompts.model_answer。

- 按 (question_id, step_no, version) 更新已有提示词行的 model_answer 字段；
- 不新建行、不覆盖引导/提示/参考要点/素材；
- --force 才覆盖已有非空示范答案；
- 顺带回填历史训练步骤 ib_coaching_steps.model_answer（只填空不覆盖）；
- 自带 DDL，可在未重建镜像时先跑。

用法（在容器内）：
  python /app/scripts/seed_ib_coaching_model_answers.py
  python /app/scripts/seed_ib_coaching_model_answers.py --force --version v2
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
DEFAULT_ANSWERS = ROOT / "data" / "interview" / "coaching_model_answers_v1.jsonl"
DDL = "ALTER TABLE ib_coaching_prompts ADD COLUMN IF NOT EXISTS model_answer TEXT NOT NULL DEFAULT ''"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", type=Path, default=DEFAULT_ANSWERS)
    ap.add_argument("--version", default="v1")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    records = [json.loads(line) for line in args.answers.read_text(encoding="utf-8").splitlines() if line.strip()]
    summary: dict[str, object] = {
        "version": args.version,
        "rows_in_file": len(records),
        "updated": 0,
        "skipped_no_prompt": 0,
        "skipped_existing": 0,
    }

    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(DDL)
            for r in records:
                text = (r.get("model_answer") or "").strip()
                if not text:
                    continue
                cur.execute(
                    """SELECT id, model_answer FROM ib_coaching_prompts
                       WHERE question_id=%s AND step_no=%s AND version=%s""",
                    (r["question_id"], r["step_no"], args.version),
                )
                row = cur.fetchone()
                if not row:
                    summary["skipped_no_prompt"] += 1
                    continue
                if (row["model_answer"] or "").strip() and not args.force:
                    summary["skipped_existing"] += 1
                    continue
                cur.execute(
                    "UPDATE ib_coaching_prompts SET model_answer=%s, source=%s WHERE id=%s",
                    (text, r.get("source", "workbuddy_batch"), row["id"]),
                )
                summary["updated"] += 1

            cur.execute(
                """SELECT count(*) AS n,
                          count(*) FILTER (WHERE model_answer<>'') AS filled
                   FROM ib_coaching_prompts WHERE version=%s AND is_active=1""",
                (args.version,),
            )
            v = cur.fetchone()
            summary["active_rows"] = v["n"]
            summary["filled_answer_rows"] = v["filled"]
            summary["empty_answer_rows"] = v["n"] - v["filled"]

            # 回填历史训练步骤：旧记录创建时还没有示范答案，步骤里 model_answer 为空。
            # 按 (question_id, step_no) 从提示词表补，只填空、不覆盖用户已有内容。
            cur.execute(
                """UPDATE ib_coaching_steps s
                   SET model_answer = p.model_answer
                   FROM ib_coaching_prompts p, ib_coaching_records r
                   WHERE s.record_id = r.id
                     AND r.question_id = p.question_id
                     AND s.step_no = p.step_no
                     AND p.version = %s AND p.is_active = 1
                     AND COALESCE(s.model_answer,'') = ''""",
                (args.version,),
            )
            summary["backfilled_steps"] = cur.rowcount
        conn.commit()

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
