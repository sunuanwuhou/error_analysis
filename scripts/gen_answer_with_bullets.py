# -*- coding: utf-8 -*-
"""v2 示范答案演示：用多标签做法子弹替代旧版新闻案例硬塞。

给定题目，做三件事：
1. 从题干提炼语义标签（主题标签 + 场景标签）；
2. 用「题目标签 ∩ 子弹标签」打分，每题型每步骤命中最贴的做法子弹；
3. 拼出口述答案，与旧版对比。

只做演示输出，不覆盖线上数据。确认效果后再全量重生成。
用法（容器内）：
  python /app/scripts/gen_answer_with_bullets.py
  python /app/scripts/gen_answer_with_bullets.py --qid <题目ID>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, "/app/backend")
from database import get_conn

ROOT = Path("/app")

# 题干关键词 -> 语义标签（和子弹标签同一口径：主题 + 场景）
SCENE_RULES: list[tuple[str, list[str]]] = [
    (r"宣传|引导|倡导|推广|营造氛围", ["宣传引导"]),
    (r"调研|了解|摸底|掌握|问卷|走访", ["调研", "摸底"]),
    (r"长效|机制|常态|可持续|固化", ["长效机制"]),
    (r"监督|管理|检查|巡查|考核|通报", ["监督管理"]),
    (r"应急|突发|事故|隐患|安全|故障", ["应急处突", "安全生产"]),
    (r"服务|群众|便民|满意|诉求", ["服务群众", "民生实事"]),
    (r"平台|系统|小程序|数字|线上|数据", ["数字赋能"]),
    (r"参与|居民|村民|共建|自治", ["群众参与", "基层治理"]),
    (r"分类|因地制宜|一刀切|差异化", ["分类施策"]),
]
TOPIC_RULES: list[tuple[str, list[str]]] = [
    (r"闲置|交换|低碳|绿色|生态|环保|绿美|环保", ["生态", "绿美广东", "生态文明"]),
    (r"文化|非遗|博物馆|阅读|国潮|榜样", ["文化", "文化建设"]),
    (r"企业|产业|制造|就业|岗位|经济|营商环境|粮食", ["经济"]),
    (r"乡村|村|农田|庭院|百千万", ["乡村振兴", "基层治理"]),
]

# 题型 -> 步骤骨架（标题 + 该步骤偏好的场景标签）
STEP_FRAME = {
    "th_planning": [
        ("事前·明确重点", ["摸底", "宣传引导", "组织协调"]),
        ("事中·抓好落实", ["宣传引导", "群众参与", "分类施策", "监督管理"]),
        ("事后·巩固长效", ["长效机制", "监督管理", "服务群众"]),
    ],
    "th_comprehensive": [
        ("是什么·表态定位", ["宣传引导", "群众参与"]),
        ("为什么·分析利弊", ["服务群众", "长效机制", "数字赋能"]),
        ("怎么办·对策收尾", ["长效机制", "分类施策", "监督管理"]),
    ],
    "th_emergency": [
        ("稳住场面", ["应急处突", "服务群众"]),
        ("分类处置", ["分类施策", "应急处突", "监督管理"]),
        ("事后长效", ["长效机制", "监督管理"]),
    ],
    "th_interpersonal": [
        ("摆正心态", ["分类施策"]),
        ("主动沟通", ["服务群众", "宣传引导"]),
        ("总结提升", ["长效机制"]),
    ],
    "th_scenario": [
        ("进入角色", ["服务群众"]),
        ("讲清事实", ["宣传引导"]),
        ("达成目的", ["服务群众", "长效机制"]),
    ],
}


def derive_labels(title: str, db_tags: list[str]) -> list[str]:
    labels = list(db_tags)
    for pattern, hits in TOPIC_RULES + SCENE_RULES:
        if re.search(pattern, title):
            for h in hits:
                if h not in labels:
                    labels.append(h)
    # 主题标签映射到子弹主题名
    return labels


def score_bullet(b: dict, labels: set[str], step_labels: list[str], theory: str,
                 step_key: str = "") -> float:
    # 案例主题 + 场景标签都参与题干匹配，但语义分开存储/展示
    bt = set(b.get("case_themes", [])) | set(b["tags"])
    overlap = labels & bt
    score = float(len(overlap)) * 8
    # 步骤偏好标签加权（第一位权重最高）
    for i, sl in enumerate(step_labels):
        if sl in bt:
            score += max(0, 6 - i * 2)
    # 步骤 key 精确匹配：子弹声明适用该步骤时强加权（避免事前/事中/事后命中同一类做法）
    if step_key and step_key in b.get("steps", []):
        score += 12
    # 题型匹配
    if theory in b["theory_ids"]:
        score += 3
    return score


def pick(bullets: list[dict], labels: set[str], step_labels: list[str],
         theory: str, used: set[str], k: int = 1, step_key: str = "") -> list[dict]:
    cand = []
    for b in bullets:
        if b["id"] in used:
            continue
        s = score_bullet(b, labels, step_labels, theory, step_key)
        if s >= 10:  # 至少命中一个语义标签
            cand.append((s, b))
    cand.sort(key=lambda x: -x[0])
    out = []
    for s, b in cand:
        if s >= 15:
            out.append(b)
            used.add(b["id"])
        if len(out) >= k:
            break
    return out


# 校准映射：标杆题由真题解析 + 用户复盘确认的标准做法，按步锁定子弹 id。
# 推广方式：每道题都先沉淀「标准做法子弹」再入库；校准题直接按 id 取，保证口径。
CALIBRATED: dict[str, list[str]] = {
    "164247d2e559431ebdfbf941260c154d": [  # 闲置物品交换宣传
        "bullet-std-164247-1",  # 事前：调研分层
        "bullet-std-164247-2",  # 事中：办好活动 + 激励
        "bullet-std-164247-3",  # 事后：长效机制
    ],
}

# 步骤 key（用于子弹 steps 精确匹配加权）
STEP_KEYS_BY_THEORY = {
    "th_planning": ["before", "during", "after"],
    "th_comprehensive": ["what", "why", "how"],
    "th_emergency": ["steady", "handle", "after"],
    "th_interpersonal": ["before", "during", "after"],
    "th_scenario": ["before", "during", "after"],
}


def gen(title: str, theory: str, db_tags: list[str], bullets: list[dict],
        qid: str = "", locale: str = "广东") -> dict:
    labels = derive_labels(title, db_tags)
    labelset = set(labels)
    frame = STEP_FRAME[theory]
    by_id = {b["id"]: b for b in bullets}
    calibrated = CALIBRATED.get(qid, [])
    steps = []
    used: set[str] = set()
    for i, (step_title, step_labels) in enumerate(frame, start=1):
        matched = None
        # 优先用校准子弹
        if i <= len(calibrated):
            matched = by_id.get(calibrated[i - 1])
        if not matched:
            # 通用匹配：加 step_key 精确加权
            step_key = STEP_KEYS_BY_THEORY.get(theory, [])[i - 1] if i <= len(STEP_KEYS_BY_THEORY.get(theory, [])) else ""
            hits = pick(bullets, labelset, step_labels, theory, used, k=1, step_key=step_key)
            if not hits:
                hits = pick(bullets, labelset, step_labels, theory, set(), k=1, step_key=step_key)
            matched = hits[0] if hits else None
            if matched and step_key and step_key in matched.get("steps", []):
                pass  # pick 已按分数排序，step 命中在 score_bullet 里体现
        if matched:
            used.add(matched["id"])
        steps.append({
            "step_no": i,
            "step_title": step_title,
            "matched_bullet": matched["bullet"] if matched else "",
            "matched_scene": matched.get("theme", "") if matched else "",
            "matched_cases": matched.get("cases", []) if matched else [],
            "matched_tags": matched["tags"] if matched else [],
            "matched_id": matched["id"] if matched else "",
            "score": 99 if matched and matched["id"] in calibrated else (
                round(score_bullet(matched, labelset, step_labels, theory), 1) if matched else 0),
            "source": matched.get("source", "") if matched else "",
        })
    return {
        "qid": qid,
        "title": title,
        "theory_id": theory,
        "derived_labels": labels,
        "steps": steps,
    }


def load_bullets() -> list[dict]:
    with get_conn() as c:
        rows = c.execute("SELECT * FROM ib_bullet_library WHERE is_verified=1").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("tags", "theory_ids", "steps", "cases", "case_themes"):
            d[k] = json.loads(d[k] or "[]")
        out.append(d)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", default="164247d2e559431ebdfbf941260c154d")
    args = ap.parse_args()
    bullets = load_bullets()
    with get_conn() as c:
        q = c.execute("SELECT * FROM ib_questions WHERE id=%s", (args.qid,)).fetchone()
    if not q:
        print("question not found")
        return
    result = gen(q["title"], q["theory_id"], json.loads(q["tags"] or "[]"), bullets, qid=args.qid)
    out = ROOT / "data" / "interview" / "bullet_match_demo.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\n-> {out}")


if __name__ == "__main__":
    main()
