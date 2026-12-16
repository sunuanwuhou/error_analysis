# -*- coding: utf-8 -*-
"""题库 P3：归档模拟题 + 给真题标场景标签。

- 归档：source='mock' 的 12 题标记 status='archived'（不删除，抽题接口过滤）。
- 场景标签：按 theory_id + 题干关键词判断，写 scene_tags（JSON 数组，可多值）。
  场景取值：宣传 / 组织管理 / 应急应变 / 调研 / 综合分析 / 通用
  注意：场景 = 题目考什么任务；主题（生态/文化/经济）仍在 tags，两者分开。
用法：python /app/scripts/tag_questions_scene.py [--dry]
"""
from __future__ import annotations

import argparse
import json
import re
import sys

sys.path.insert(0, "/app/backend")
from database import get_conn

# 题型 -> 基础场景
TYPE_SCENE = {
    "th_planning": "组织管理",
    "th_emergency": "应急应变",
    "th_comprehensive": "综合分析",
    "th_interpersonal": "通用",
    "th_scenario": "通用",
}

# 题干关键词 -> 追加场景
KEY_SCENE = [
    (r"宣传|推广|倡导|讲解|报道|直播|代言|短视频|公众号", "宣传"),
    (r"调研|摸底|调查|问卷|走访|了解情况", "调研"),
    (r"突发事件|应急|事故|隐患|安全事故|火灾|群体|投诉|纠纷|舆情", "应急应变"),
    (r"组织|开展|举办|筹划|方案|活动|培训|评选|接待", "组织管理"),
]


def derive(title: str, theory: str) -> list[str]:
    scenes = [TYPE_SCENE.get(theory, "通用")]
    for pat, sc in KEY_SCENE:
        if re.search(pat, title) and sc not in scenes:
            scenes.append(sc)
    # 综合分析题若明显是宣传设问（在宣传工作中应重点考虑哪些方面），补宣传场景
    if theory == "th_comprehensive" and re.search(r"宣传工作|如何宣传|宣传重点", title):
        if "宣传" not in scenes:
            scenes.insert(0, "宣传")
    return scenes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    with get_conn() as conn:
        rows = conn.execute("SELECT id, title, theory_id, source, status FROM ib_questions").fetchall()
        archived = 0
        tagged = 0
        for r in rows:
            if r["source"] == "mock":
                if not args.dry:
                    conn.execute("UPDATE ib_questions SET status='archived' WHERE id=%s", (r["id"],))
                archived += 1
            scenes = derive(r["title"] or "", r["theory_id"] or "")
            if not args.dry:
                conn.execute(
                    "UPDATE ib_questions SET scene_tags=%s WHERE id=%s",
                    (json.dumps(scenes, ensure_ascii=False), r["id"]),
                )
            tagged += 1
        if not args.dry:
            conn.commit()
    print(f"{'[DRY] ' if args.dry else ''}归档模拟题={archived}, 标场景={tagged}")

    if not args.dry:
        with get_conn() as conn:
            print("=== 场景分布（active）===")
            for row in conn.execute("SELECT scene_tags FROM ib_questions WHERE status='active'").fetchall():
                pass
            from collections import Counter
            cnt = Counter()
            for row in conn.execute("SELECT scene_tags FROM ib_questions WHERE status='active'").fetchall():
                for s in json.loads(row["scene_tags"] or "[]"):
                    cnt[s] += 1
            for s, n in cnt.most_common():
                print(" ", s, n)


if __name__ == "__main__":
    main()
