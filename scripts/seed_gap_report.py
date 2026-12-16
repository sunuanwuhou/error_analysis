#!/usr/bin/env python3
"""把 WorkBuddy 离线生成的「缺口报告」写入 ib_gap_reports。

输入 JSON（单对象，非 JSONL）：
{
  "user_id": "",
  "period_start": "2026-12-13",
  "period_end": "2026-12-13",
  "report_slot": "morning",   // morning=早报 / evening=晚报
  "report_text": "报告正文（纯文本，适合微信阅读，含学习情况+建议改进两段）",
  "stats_json": {}   // 可选
}

去重键 = 用户 + 日期 + 时段：早晚各一份、互不覆盖，历史逐日留痕。
--force 时更新同一天同一时段的已有行。
网页运行时不调用 AI。

用法（容器内）：
  python //app/scripts/seed_gap_report.py --input //app/data/interview/gap_report_v1.json
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IN = ROOT / "data" / "interview" / "gap_report_v1.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=DEFAULT_IN)
    ap.add_argument("--force", action="store_true", help="同一 period 已有报告时覆盖")
    args = ap.parse_args()

    data = json.loads(args.input.read_text(encoding="utf-8"))
    uid = str(data.get("user_id") or "").strip()
    period_start = str(data.get("period_start") or "").strip()
    period_end = str(data.get("period_end") or "").strip()
    slot = str(data.get("report_slot") or "").strip()
    if slot not in ("morning", "evening"):
        print(json.dumps({"error": "invalid report_slot", "hint": "morning 或 evening"}, ensure_ascii=False))
        return
    report_text = str(data.get("report_text") or "").strip()
    stats_json = data.get("stats_json") or {}
    if not report_text:
        print(json.dumps({"error": "empty report_text"}, ensure_ascii=False))
        return

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id FROM ib_gap_reports
                   WHERE user_id=%s AND period_start=%s AND report_slot=%s
                   ORDER BY created_at DESC LIMIT 1""",
                (uid, period_start, slot),
            )
            old = cur.fetchone()
            if old and args.force:
                cur.execute(
                    """UPDATE ib_gap_reports SET report_text=%s, stats_json=%s, period_end=%s,
                       pushed=0, pushed_at='' WHERE id=%s""",
                    (report_text, json.dumps(stats_json, ensure_ascii=False), period_end, old["id"]),
                )
                action = "updated"
                rid = str(old["id"])
            elif old:
                action = "skipped_existing"
                rid = str(old["id"])
            else:
                rid = uuid.uuid4().hex
                cur.execute(
                    """INSERT INTO ib_gap_reports
                       (id, user_id, period_start, period_end, report_slot, report_text,
                        stats_json, pushed, pushed_at, created_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,0,'',%s)""",
                    (rid, uid, period_start, period_end, slot, report_text,
                     json.dumps(stats_json, ensure_ascii=False), now),
                )
                action = "inserted"
        conn.commit()

    print(json.dumps({"action": action, "id": rid, "slot": slot, "chars": len(report_text)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
