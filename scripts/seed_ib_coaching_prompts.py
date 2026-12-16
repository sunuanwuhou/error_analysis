#!/usr/bin/env python3
"""把 WorkBuddy 批量生成的专属引导提示词入库。

- 提示词：按 (question_id, step_no, version) 幂等 upsert
- 题目标签：只补当前为空的题，不覆盖已有标签
- 专题弹药：新卡片只在不存在时插入，--force 才覆盖
- 自带 DDL，可在未重建镜像时先跑（表已存在则无副作用）

用法（在容器内）：
  python /app/scripts/seed_ib_coaching_prompts.py
  python /app/scripts/seed_ib_coaching_prompts.py --force --version v2
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROMPTS = ROOT / "data" / "interview" / "coaching_prompts_v1.jsonl"
DEFAULT_CARDS = ROOT / "data" / "interview" / "coaching_new_cards_v1.json"

DDL_PROMPTS = """
CREATE TABLE IF NOT EXISTS ib_coaching_prompts (
  id TEXT PRIMARY KEY,
  question_id TEXT NOT NULL REFERENCES ib_questions(id) ON DELETE CASCADE,
  step_no INTEGER NOT NULL,
  topic_tags TEXT NOT NULL DEFAULT '[]',
  guide_question TEXT NOT NULL DEFAULT '',
  hint TEXT NOT NULL DEFAULT '',
  reference TEXT NOT NULL DEFAULT '',
  example_ids TEXT NOT NULL DEFAULT '[]',
  source TEXT NOT NULL DEFAULT 'workbuddy_batch',
  version TEXT NOT NULL DEFAULT 'v1',
  is_active INTEGER NOT NULL DEFAULT 1,
  generated_at TEXT NOT NULL DEFAULT '',
  UNIQUE(question_id, step_no, version)
)
"""
DDL_INDEX = "CREATE INDEX IF NOT EXISTS idx_ib_coaching_prompts_q ON ib_coaching_prompts(question_id, step_no)"
DDL_REF = "ALTER TABLE ib_coaching_steps ADD COLUMN IF NOT EXISTS reference TEXT NOT NULL DEFAULT ''"


def _jdump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompts", type=Path, default=DEFAULT_PROMPTS)
    ap.add_argument("--cards", type=Path, default=DEFAULT_CARDS)
    ap.add_argument("--version", default="v1")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    records = [json.loads(line) for line in args.prompts.read_text(encoding="utf-8").splitlines() if line.strip()]
    cards = json.loads(args.cards.read_text(encoding="utf-8")) if args.cards.exists() else []
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    summary: dict[str, object] = {
        "version": args.version,
        "prompt_rows_in_file": len(records),
        "cards_in_file": len(cards),
        "cards_inserted": 0,
        "cards_skipped": 0,
        "prompts_inserted": 0,
        "prompts_updated": 0,
        "tags_filled": 0,
        "tags_skipped": 0,
    }

    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(DDL_PROMPTS)
            cur.execute(DDL_INDEX)
            cur.execute(DDL_REF)

            # 1. 新专题弹药卡片
            for c in cards:
                cur.execute("SELECT id FROM ib_corpus WHERE id=%s", (c["id"],))
                exists = cur.fetchone() is not None
                if exists and not args.force:
                    summary["cards_skipped"] += 1
                    continue
                cur.execute(
                    """INSERT INTO ib_corpus
                       (id, category, short_code, memory_hint, content, tags, usage_count, is_verified, created_at)
                       VALUES (%s, %s, %s, %s, %s, %s, 0, 1, %s)
                       ON CONFLICT (id) DO UPDATE SET
                         short_code=EXCLUDED.short_code,
                         memory_hint=EXCLUDED.memory_hint,
                         content=EXCLUDED.content,
                         tags=EXCLUDED.tags,
                         is_verified=1""",
                    (c["id"], "gd_case", c["short_code"], c["short_code"], c["content"], _jdump(c["tags"]), now),
                )
                summary["cards_inserted"] += 1

            # 2. 题目标签：只填空
            tags_by_q: dict[str, set[str]] = {}
            for r in records:
                tags_by_q.setdefault(r["question_id"], set()).update(r.get("topic_tags") or [])
            for qid, tags in tags_by_q.items():
                cur.execute("SELECT tags FROM ib_questions WHERE id=%s", (qid,))
                row = cur.fetchone()
                if not row:
                    continue
                current = row["tags"] or "[]"
                if current not in ("", "[]"):
                    summary["tags_skipped"] += 1
                    continue
                merged = sorted(tags)
                cur.execute("UPDATE ib_questions SET tags=%s WHERE id=%s", (_jdump(merged), qid))
                summary["tags_filled"] += 1

            # 3. 提示词 upsert
            for r in records:
                vals = (
                    r["id"], r["question_id"], r["step_no"], _jdump(r.get("topic_tags") or []),
                    r["guide_question"], r["hint"], r["reference"], _jdump(r.get("example_ids") or []),
                    r.get("source", "workbuddy_batch"), args.version, int(r.get("is_active", 1)),
                    r.get("generated_at") or now,
                )
                cur.execute("SELECT id FROM ib_coaching_prompts WHERE question_id=%s AND step_no=%s AND version=%s",
                            (r["question_id"], r["step_no"], args.version))
                exists = cur.fetchone() is not None
                if exists and not args.force:
                    continue
                cur.execute(
                    """INSERT INTO ib_coaching_prompts
                       (id, question_id, step_no, topic_tags, guide_question, hint, reference,
                        example_ids, source, version, is_active, generated_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (question_id, step_no, version) DO UPDATE SET
                         id=EXCLUDED.id,
                         topic_tags=EXCLUDED.topic_tags,
                         guide_question=EXCLUDED.guide_question,
                         hint=EXCLUDED.hint,
                         reference=EXCLUDED.reference,
                         example_ids=EXCLUDED.example_ids,
                         source=EXCLUDED.source,
                         is_active=EXCLUDED.is_active,
                         generated_at=EXCLUDED.generated_at""",
                    vals,
                )
                if exists:
                    summary["prompts_updated"] += 1
                else:
                    summary["prompts_inserted"] += 1

            # 4. 校验
            cur.execute("SELECT count(*) AS n, count(DISTINCT question_id) AS q FROM ib_coaching_prompts WHERE version=%s AND is_active=1", (args.version,))
            v = cur.fetchone()
            summary["active_rows"] = v["n"]
            summary["covered_questions"] = v["q"]
            cur.execute("SELECT count(*) AS n FROM ib_coaching_prompts WHERE version=%s AND is_active=1 AND guide_question=''", (args.version,))
            summary["empty_guides"] = cur.fetchone()["n"]
            cur.execute("SELECT example_ids FROM ib_coaching_prompts WHERE version=%s AND is_active=1", (args.version,))
            used_ids: set[str] = set()
            for row in cur.fetchall():
                used_ids.update(json.loads(row["example_ids"] or "[]"))
            if used_ids:
                cur.execute("SELECT id FROM ib_corpus WHERE id = ANY(%s)", (list(used_ids),))
                found = {r["id"] for r in cur.fetchall()}
                summary["missing_example_refs"] = sorted(used_ids - found)
            else:
                summary["missing_example_refs"] = []
        conn.commit()

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
