#!/usr/bin/env python3
"""幂等播种面试「模拟题 / 外省真题」练习题目，用于引导训练试手感。

- 来源分三类：gd_real 广东真题（由 seed_interview_boost.py 播种，这里不动）
  / other_real 外省真题 / mock 模拟题
- 按题干去重，重复执行只会补缺失题，不覆盖已有数据。
- 连接串取自 DATABASE_URL。
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402


def _uid() -> str:
    return uuid.uuid4().hex


def _theory_id(type_name: str) -> str:
    return "th_" + {
        "综合分析": "comprehensive",
        "计划组织": "planning",
        "应急应变": "emergency",
    }[type_name]


# (来源, 题目标签用套卷名, 题型, 题干)
# 来源: mock 模拟题 / other_real 外省真题
MOCK_QUESTIONS = [
    # ---------- 综合分析 4 ----------
    ("mock", "模拟题·综合分析专项", "综合分析",
     "现在很多年轻人热衷「citywalk」，用脚步丈量城市、打卡老街小巷。有人说这是年轻人追求松弛感，也有人说这是消费降级下的将就。对此，你怎么看？"),
    ("mock", "模拟题·综合分析专项", "综合分析",
     "某地推出「政务服务午间不打烊」，方便上班族办事。有人认为这是服务升级，也有人担心增加基层负担。请谈谈你的看法。"),
    ("mock", "模拟题·综合分析专项", "综合分析",
     "人工智能大模型快速发展，有人担心它会取代部分岗位。请结合实际，谈谈你对「技术进步与就业」关系的理解。"),
    ("mock", "模拟题·综合分析专项", "综合分析",
     "一些地方把非遗技艺搬进直播间，传统手艺人变身「主播」。有人说这是传承创新，有人说这是过度商业化。对此你怎么看？"),
    # ---------- 计划组织 4 ----------
    ("mock", "模拟题·组织管理专项", "计划组织",
     "你单位准备面向新入职公务员开展一次「群众工作能力」专题培训，领导交由你负责。你认为前期筹备的重点有哪些？"),
    ("mock", "模拟题·组织管理专项", "计划组织",
     "为提升村民防诈意识，镇里计划开展一轮反诈宣传进乡村活动。如果由你组织，你会怎么开展？"),
    ("mock", "模拟题·组织管理专项", "计划组织",
     "市里要组织一次青少年暑期托管服务的调研，了解双职工家庭的需求。领导让你负责，你认为调研的重点是什么？"),
    ("mock", "模拟题·组织管理专项", "计划组织",
     "你单位计划在社区建设一批「便民服务微站点」，把政务服务送到群众家门口。作为负责人，前期你需要做好哪些工作？"),
    # ---------- 应急应变 4 ----------
    ("mock", "模拟题·应急应变专项", "应急应变",
     "你在政务大厅值班，一位群众因为材料不全办不了业务，情绪激动、大声争执，引来多人围观。你怎么办？"),
    ("mock", "模拟题·应急应变专项", "应急应变",
     "你所在的景区节假日游客爆满，入口处出现拥挤，有游客摔倒。作为现场工作人员，你怎么处理？"),
    ("mock", "模拟题·应急应变专项", "应急应变",
     "单位公众号发布的一条政策解读有误，被网友指出并迅速转发。领导让你处理，你怎么办？"),
    ("mock", "模拟题·应急应变专项", "应急应变",
     "你负责的一场招聘面试当天，突然有一名考生声称忘带身份证、无法入场，情绪十分焦急。你怎么处理？"),
    # ---------- 外省真题（示例 2 道，框架演示用） ----------
    ("other_real", "外省真题·江苏省考", "综合分析",
     "「基层减负」提出多年，但一些地方仍然存在形式主义问题。请结合实际谈谈你的看法。"),
    ("other_real", "外省真题·浙江省考", "计划组织",
     "为推进共同富裕，某县计划开展「共富工坊」建设情况调研。如果由你负责，你会重点关注哪些方面？"),
]


def seed(conn) -> dict[str, int]:
    counts = {"questions": 0, "skipped": 0}
    now = datetime.now().isoformat(timespec="seconds")
    for source, paper, qtype, title in MOCK_QUESTIONS:
        exists = conn.execute(
            "SELECT id FROM ib_questions WHERE title = %s LIMIT 1", (title,)
        ).fetchone()
        if exists:
            counts["skipped"] += 1
            continue
        conn.execute(
            """INSERT INTO ib_questions
               (id, title, region_year, theory_id, tags, reference_outline, sample_answer, is_benchmark, source, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                _uid(), title, paper, _theory_id(qtype),
                json.dumps([], ensure_ascii=False), "", "", 0, source, now,
            ),
        )
        counts["questions"] += 1
    return counts


def main() -> None:
    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        result = seed(conn)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
