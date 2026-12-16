# -*- coding: utf-8 -*-
"""真题动作子弹 seed —— 从 2026 广东省考真题解析抽取的动作点，每条带来源真题 id。

口径（用户 2026-12-14 定）：
- 只做组织管理/应急应变/宣传/调研四类（综合分析内核暂冻结）。
- 一条子弹 = 一个动作做法点，来自具体真题解析，不凭空编。
- source_qid = 来源真题 id（能点回原题）；source = 解析出处。
- id 前缀 ab-（action bullet），与通用框架 fb- 区分。
- scene_tags 可多值（场景是标签，一条子弹可跨场景复用）。
- steps 用 before/during/after（组织/宣传/调研）或 steady/handle/close（应急）。

用法（容器内）：
  python /app/scripts/seed_action_bullets.py           # 写入（按 id upsert）
  python /app/scripts/seed_action_bullets.py --export  # 导出 JSON 供预览
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "/app/backend")
from database import get_conn

GENERATED_AT = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
ROOT = Path("/app")

S_XC, S_ZZ, S_YJ, S_DY = "宣传", "组织管理", "应急应变", "调研"
PLAN, EMER = ["th_planning"], ["th_emergency"]

# 来源真题 id（完整前缀即可，脚本按前缀解析补全）
Q = {
    "shixian": "164247d2",      # 闲置物品交换宣传（用户骨架+真题解析）
    "zhanxiao": "e8e85982",     # 广货展销会前期准备
    "feiyi": "5cd16437",        # 非遗工坊调研（网易解析）
    "laojiu": "9422382c",       # 老旧厂区改造调研（起点解析）
    "chezhan": "4feb2c1c",      # 电动车充电点调研
    "wuzhang": "8fa0bbe3",      # 无障碍设施调研
    "laomo": "257067dc",        # 劳模调研
    "yebao": "91fbb53f",        # 新就业群体保障调研
    "lasong": "a96a25af",       # 马拉松服务调研
    "yuzhi": "06e9bd7a",        # 预制菜政策调研
    "gongfu": "d43f8d88",       # 共富工坊调研
    "huiqi": "165d485f",        # 惠企政策宣传（起点解析）
    "bangyang": "6c96ab1e",     # 榜样评选宣传（起点解析）
    "difan": "ae11e447",        # 低碳理念宣传
    "minfa": "bb239b12",        # 民法典直播宣传
    "lvse": "2f4f65cd",         # 绿色生活小程序故障
    "raomin": "c8672e0f",       # 展销会扰民
    "toupiao": "de06e947",      # 投票小程序故障
}

SRC = "2026广东省考真题解析"


def ab(bid, scene, step, act_tags, text, qid_key, theory=None, topics=None):
    return dict(id=bid, text=text, type="做法", scene_tags=scene,
                topic_tags=topics or [], act_tags=act_tags,
                steps=[step], source_qid_key=qid_key, source=SRC,
                theory_ids=theory or PLAN + EMER, subcategory="", status="active")


# ==================== 组织管理（事前/事中/事后）====================
BULLETS = [
    # --- 组织·事前 ---
    ab("ab-zz-before-01", [S_ZZ, S_XC, S_DY], "before", ["调研摸底"],
       "明确这次到底要解决什么：目标决定向谁问、问什么，先定目标再动手，不为了活动而活动", "zhanxiao"),
    ab("ab-zz-before-02", [S_ZZ, S_XC], "before", ["对接协调"],
       "精准对接双向需求：对上对接主管部门和场馆定时间场地，对下摸排群众消费偏好，针对性筛选内容", "zhanxiao"),
    ab("ab-zz-before-03", [S_ZZ, S_XC], "before", ["分组分工"],
       "组建专项小组、明确分工到人：布置、接待、后勤、应急各有负责人，避免现场各干各的", "zhanxiao"),
    ab("ab-zz-before-04", [S_ZZ, S_YJ], "before", ["风险预案"],
       "预判风险、备好预案：把可能出现的突发情况列出来，定好触发底线的熔断机制和备选方案", "zhanxiao"),
    ab("ab-zz-before-05", [S_ZZ], "before", ["方案设计"],
       "把内容做降维、能互动能带走：把专业内容翻译成群众尤其孩子能参与的游戏和体验，做出彩的胜负手", "bangyang"),
    ab("ab-zz-before-06", [S_ZZ], "before", ["场地动线"],
       "场地勘测与动线设计：用脚步丈量场地，划核心体验区、缓冲区、疏散通道，硬隔离防踩踏", "bangyang"),
    ab("ab-zz-before-07", [S_ZZ], "before", ["合规手续"],
       "办好备案检疫等合规手续，严守底线，别让流程问题卡住活动", "zhanxiao"),

    # --- 组织·事中 ---
    ab("ab-zz-during-01", [S_ZZ, S_XC], "during", ["宣传造势"],
       "提前宣传预热：联动两地媒体、短视频、博主发预告，进社区商圈贴海报，积攒人气防冷场", "zhanxiao"),
    ab("ab-zz-during-02", [S_ZZ, S_YJ], "during", ["现场秩序"],
       "专人审核、维护秩序、当场处理纠纷，让规则落地、问题不过夜", "shixian"),
    ab("ab-zz-during-03", [S_ZZ, S_XC], "during", ["分类施策"],
       "区分不同人群需求：年轻人、长者家庭、商户各有诉求，分类施策才能对准下药", "shixian"),

    # --- 组织·事后 ---
    ab("ab-zz-after-01", [S_ZZ, S_XC, S_YJ, S_DY], "after", ["长效机制", "反馈复盘"],
       "收集反馈、复盘参与人数和成效，回应诉求、补齐短板，用数据说话", "shixian"),
    ab("ab-zz-after-02", [S_ZZ, S_XC], "after", ["长效机制"],
       "搭建长效对接平台：梳理信息、对接采购商、策划签约，打通长期渠道，不局限短期售卖", "zhanxiao"),
    ab("ab-zz-after-03", [S_ZZ, S_XC, S_YJ], "after", ["长效机制"],
       "固化长效：把咨询台转成固定活动、建台账定期回访，防止一阵风", "shixian"),

    # ==================== 应急应变（稳场面/处置/长效）====================
    ab("ab-yj-steady-01", [S_YJ, S_XC], "steady", ["回应诉求"],
       "第一时间回应：公告、居民群致歉，说明已介入、承诺限期解决，先稳住情绪", "raomin"),
    ab("ab-yj-steady-02", [S_YJ, S_XC], "steady", ["成立小组"],
       "成立专项小组：分管领导牵头，技术、运维、业务科室分工到人，先控住局面", "lvse"),
    ab("ab-yj-steady-03", [S_YJ, S_XC], "steady", ["公开信息"],
       "当天发公告说明问题已收到、在逐项排查、何时答复，留人工通道让群众有账可查", "lvse"),

    ab("ab-yj-handle-01", [S_YJ], "handle", ["分类处置"],
       "几个问题分开查、一问题一解法：让责任方出书面结论，不混成一笔糊涂账", "lvse"),
    ab("ab-yj-handle-02", [S_YJ], "handle", ["快速处置"],
       "快速排查、明确故障类型和修复时间；短时修复优先修，复杂故障立即启动备用方案", "toupiao"),
    ab("ab-yj-handle-03", [S_YJ], "handle", ["现场联动"],
       "联合城管、网格员、主办方、安保成立临时小组，现场排查整改、打通居民通道", "raomin"),
    ab("ab-yj-handle-04", [S_YJ], "handle", ["群众利益"],
       "不让群众替系统买单：算错的逐户核对补记，已兑不了的补发或延期", "lvse"),
    ab("ab-yj-handle-05", [S_YJ], "handle", ["及时公示"],
       "处置进度、预计恢复时间、延长时间和渠道都公示清楚，避免误解、维护公信力", "toupiao"),

    ab("ab-yj-close-01", [S_YJ, S_XC], "close", ["长效机制"],
       "把坑变制度：新功能上线前请群众试用，反馈入口做到有回音、有期限、有公示", "lvse"),
    ab("ab-yj-close-02", [S_YJ], "close", ["压实责任"],
       "责任边界清楚：主管部门对接开发运维方，把整改任务、时限、验收压到具体单位，不越权自己改", "lvse"),
    ab("ab-yj-close-03", [S_YJ], "close", ["长效机制"],
       "把问题防控纳入今后筹备环节，提前规划、源头避免反复", "raomin"),

    # ==================== 宣传（事前/事中/事后）====================
    ab("ab-xc-before-01", [S_XC, S_DY], "before", ["调研摸底"],
       "精准摸排了解情况：摸清对象的数量、类型、规模和需求问题，研读政策，据此定宣传清单", "huiqi"),
    ab("ab-xc-before-02", [S_XC], "before", ["内容准备"],
       "明确宣传内容：既讲清活动核心信息（主题、标准、时间、渠道），也讲清意义，让人愿意参与", "bangyang"),
    ab("ab-xc-before-03", [S_XC], "before", ["材料筹备"],
       "备齐材料、统一口径：公告、海报、短视频、长图、通稿、宣讲稿适配不同渠道，口径一致", "bangyang"),
    ab("ab-xc-before-04", [S_XC], "before", ["队伍建设"],
       "保障宣传队伍专业：选熟悉政策、懂沟通的人，请相关部门解读，岗前培训、分工明确", "huiqi"),

    ab("ab-xc-during-01", [S_XC], "during", ["宣传造势"],
       "线上线下同频：线下社区商圈海报展板+小型宣讲，线上公众号视频号抖音推送，扩大覆盖", "bangyang"),
    ab("ab-xc-during-02", [S_XC], "during", ["分类施策"],
       "聚焦对象分类宣传：青少年讲成长故事、基层群众用接地气形式、企业讲政策红利，对症下药", "bangyang"),
    ab("ab-xc-during-03", [S_XC], "during", ["内容贴合"],
       "内容贴合需求：讲清适用条件、申请流程、办理时限，推广一站式帮代办，让人看得懂用得上", "huiqi"),
    ab("ab-xc-during-04", [S_XC], "during", ["互动检验"],
       "设知识小问答、留言点赞等互动，检验宣传效果、调动参与积极性", "huiqi"),

    ab("ab-xc-after-01", [S_XC, S_ZZ], "after", ["长效机制"],
       "构建沟通桥梁：宣传前通知、中实时答疑、后长效沟通，专人负责回应后续诉求", "huiqi"),
    ab("ab-xc-after-02", [S_XC], "after", ["反馈复盘"],
       "评估宣传效果：看参与人数、咨询量和反馈，及时调整内容和形式", "bangyang"),

    # ==================== 调研（事前/事中/事后）====================
    ab("ab-dy-before-01", [S_DY, S_ZZ], "before", ["调研摸底"],
       "明确调研目标：先定要摸清什么，目标决定问谁、问什么、看什么", "feiyi"),
    ab("ab-dy-before-02", [S_DY], "before", ["对象覆盖"],
       "确定调研对象要覆盖全面：不同群体、不同条件都要有，兼顾相关方，样本才不偏", "chezhan"),
    ab("ab-dy-before-03", [S_DY], "before", ["组队培训"],
       "组建专业团队：选熟悉政策、懂方言的同事，联动相关部门协同分工，岗前培训统一方法", "laojiu"),
    ab("ab-dy-before-04", [S_DY], "before", ["方案物资"],
       "定方案、备物资：明确时间、方式、分组，备好问卷和访谈提纲，先小范围试调研", "wuzhang"),

    ab("ab-dy-during-01", [S_DY], "during", ["方式多元"],
       "调研方式多元交叉：问卷、上门访谈、座谈、实地察看结合，不只听汇报、只看样板点", "feiyi"),
    ab("ab-dy-during-02", [S_DY], "during", ["下沉一线"],
       "深入田间地头、企业车间，既听干部介绍，也看群众真实感受，情况摸得清、问题找得准", "laojiu"),
    ab("ab-dy-during-03", [S_DY], "during", ["特殊群体"],
       "对独居、行动不便等群体上门访谈，耐心听、详细记，不让样本漏掉最需要被听见的人", "laomo"),
    ab("ab-dy-during-04", [S_DY], "during", ["数据核实"],
       "后台数据交叉验证、样本量保证有效，避免只凭感觉下结论", "yebao"),

    ab("ab-dy-after-01", [S_DY], "after", ["座谈研讨"],
       "开座谈会集思广益：请居民、企业、部门代表各抒己见，专人记录，收集破解难题的对策", "feiyi"),
    ab("ab-dy-after-02", [S_DY], "after", ["报告撰写"],
       "撰写精准报告：数据分类核实、附图片，写清概况、结果、问题、原因、建议，确保可用", "laojiu"),
    ab("ab-dy-after-03", [S_DY, S_ZZ], "after", ["成果转化"],
       "用好调研成果：职责内的及时解决，职责外的转交部门并跟踪反馈，为制定政策提供参考", "feiyi"),
]


def resolve_qid(conn, key):
    prefix = Q[key]
    r = conn.execute("SELECT id FROM ib_questions WHERE id LIKE %s LIMIT 1", (prefix + "%",)).fetchone()
    return r["id"] if r else ""


def normalize(d, conn):
    d = dict(d)
    d["source_qid"] = resolve_qid(conn, d.pop("source_qid_key"))
    d["bullet"] = d["text"]
    d["topic_tags"] = d.get("topic_tags", [])
    d["prove"] = ""
    d["cases"] = []
    d["created_at"] = GENERATED_AT
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args()

    with get_conn() as conn:
        # 解析 qid 后再 normalize
        rows = []
        for raw in BULLETS:
            rows.append(normalize(raw, conn))

        new_ids = tuple(d["id"] for d in rows)
        # 只归档自己前缀下、本次未覆盖的 ab- 子弹，不动 fb-/arg-
        conn.execute(
            "UPDATE ib_bullet_library SET status='archived' WHERE status='active' AND id LIKE %s AND id <> ALL(%s)",
            ("ab-%", list(new_ids)),
        )
        for d in rows:
            conn.execute(
                """INSERT INTO ib_bullet_library
                   (id, theme, subcategory, text, bullet, type, scene_tags, topic_tags, act_tags,
                    prove, cases, case_themes, tags, theory_ids, steps, source, source_qid,
                    is_verified, status, created_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     text=EXCLUDED.text, bullet=EXCLUDED.bullet, scene_tags=EXCLUDED.scene_tags,
                     topic_tags=EXCLUDED.topic_tags, act_tags=EXCLUDED.act_tags,
                     theory_ids=EXCLUDED.theory_ids, steps=EXCLUDED.steps,
                     source=EXCLUDED.source, source_qid=EXCLUDED.source_qid,
                     status=EXCLUDED.status, created_at=EXCLUDED.created_at""",
                (d["id"], d["scene_tags"][0], d["subcategory"], d["text"], d["bullet"],
                 d["type"], json.dumps(d["scene_tags"], ensure_ascii=False),
                 json.dumps(d["topic_tags"], ensure_ascii=False),
                 json.dumps(d["act_tags"], ensure_ascii=False), d["prove"],
                 json.dumps(d["cases"], ensure_ascii=False), "[]", "[]",
                 json.dumps(d["theory_ids"], ensure_ascii=False),
                 json.dumps(d["steps"], ensure_ascii=False), d["source"], d["source_qid"],
                 1, d["status"], d["created_at"]),
            )
        conn.commit()

    print(f"OK written={len(rows)}")
    # 统计
    with get_conn() as conn:
        from collections import Counter
        c = Counter()
        for d in rows:
            c[d["scene_tags"][0]] += 1
        print("按场景:", dict(c))
        miss = [d["id"] for d in rows if not d["source_qid"]]
        print("缺来源真题id:", miss)

    if args.export:
        out = ROOT / "data/interview/action_bullets_preview.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print("exported ->", out)


if __name__ == "__main__":
    main()
