# -*- coding: utf-8 -*-
"""做法子弹库 seed —— 带多标签的可复用做法句。

和旧版 ib_corpus（新闻案例卡）的区别：
- 旧版：一条案例讲「广东某地做了什么」，按标签交集硬塞进答案 → 闲置物品交换题串到绿美广东新闻；
- 新版：一条子弹讲「这类事该怎么做」，是可直接口述的做法句，挂多个标签（主题标签 + 场景标签），
  按题干标签 + 场景标签双重命中，跨题复用。

一条子弹挂多个标签，例如：
  「搭建线上+线下宣传矩阵……让绿色生活可感可及」
  tags = ["生态", "绿美广东", "基层治理", "宣传引导", "群众参与"]
  既能命中「闲置物品交换宣传」题，也能命中「低碳生活推广」题。

用法（容器内）：
  python /app/scripts/seed_ib_bullet_library.py
  python /app/scripts/seed_ib_bullet_library.py --export   # 同时导出 JSON 供预览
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

ALL = ["th_comprehensive", "th_planning", "th_emergency", "th_interpersonal", "th_scenario"]
COMP = ["th_comprehensive"]
PLAN = ["th_planning"]
EMER = ["th_emergency"]

# (theme, subcategory, bullet, tags, theory_ids, steps, source)
# tags 用语义标签：主题标签（生态/文化/经济/基层治理…）+ 场景标签（宣传引导/长效机制/调研摸底…）
BULLETS: list[dict] = [
    # ============ 生态做法 ============
    dict(theme="生态", subcategory="宣传引导",
         bullet="线上用短视频、社群把低碳理念讲清楚，线下在社区设置换点、体验角，让居民看得见、摸得着、愿意试，把『要我绿色』变成『我要绿色』。",
         tags=["生态", "绿美广东", "生态文明", "基层治理", "宣传引导", "群众参与"],
         theory_ids=PLAN + COMP, steps=["before", "how", "why"]),
    dict(theme="生态", subcategory="长效机制",
         bullet="把绿色行为写进村规民约、纳入积分兑换，用『小积分』撬动『大环保』，再配红黑榜定期通报，让环保习惯留得下、不反弹。",
         tags=["生态", "绿美广东", "乡村振兴", "基层治理", "长效机制", "群众参与"],
         theory_ids=ALL, steps=["after", "how"]),
    dict(theme="生态", subcategory="监督管理",
         bullet="建立『户分类、村收集、镇转运』的闭环，配督导员定点指导、定期『回头看』，发现问题当场提醒、限期整改，防止一阵风。",
         tags=["生态", "生态文明", "基层治理", "监督管理", "长效机制"],
         theory_ids=PLAN + EMER, steps=["during", "after", "handle"]),
    dict(theme="生态", subcategory="群众参与",
         bullet="从群众身边小事切入，用闲置置换、旧物改造这些低门槛活动先让大家尝到甜头，再逐步引导到垃圾分类、绿色出行，参与感上来了，观念自然跟着变。",
         tags=["生态", "绿美广东", "民生实事", "基层治理", "群众参与", "宣传引导"],
         theory_ids=COMP + PLAN, steps=["what", "how", "why"]),
    dict(theme="生态", subcategory="分类施策",
         bullet="不搞一刀切：对愿意参与的提供便利和激励，对有顾虑的上门讲清好处、算清账，对行动不便的送服务上门，一把钥匙开一把锁。",
         tags=["生态", "基层治理", "民生实事", "分类施策", "服务群众"],
         theory_ids=ALL, steps=["during", "handle", "how"]),
    dict(theme="生态", subcategory="数字赋能",
         bullet="用小程序记录居民置换、减排行为，数据一目了然，既方便调度资源，也让群众看到自己的绿色『成绩单』，形成正向激励。",
         tags=["生态", "绿美广东", "数字政府", "数字赋能", "群众参与"],
         theory_ids=PLAN + COMP, steps=["during", "how"]),

    # ============ 文化做法 ============
    dict(theme="文化", subcategory="守正创新",
         bullet="坚持守正不守旧、尊古不泥古：用直播、数字展厅让文物和技艺『活』起来，同时守住手艺的根和魂，别让流量冲淡了文化味。",
         tags=["文化", "非遗传承", "文化建设", "数字赋能", "守正创新"],
         theory_ids=COMP + PLAN, steps=["what", "why", "how"]),
    dict(theme="文化", subcategory="融合发展",
         bullet="推动『文化+旅游+科技』融合，打造沉浸式体验和研学线路，让群众可参与、可触及、可带走，把文化资源变成看得见的收益。",
         tags=["文化", "非遗传承", "乡村振兴", "文化建设", "融合发展", "长效机制"],
         theory_ids=COMP + PLAN, steps=["how", "why"]),
    dict(theme="文化", subcategory="宣传引导",
         bullet="把文化讲成群众听得懂的故事，用短视频、场景化体验吸引年轻人，先让它『被看见』，再谈『被热爱』，传播才有生命力。",
         tags=["文化", "文化建设", "非遗传承", "宣传引导", "群众参与"],
         theory_ids=COMP + PLAN, steps=["how", "why"]),
    dict(theme="文化", subcategory="长效机制",
         bullet="一手抓传播、一手抓传承人扶持，定标准、给补贴、建梯队，让年轻人愿意学、学得会、能靠手艺吃饭，技艺才不会断代。",
         tags=["文化", "非遗传承", "民生实事", "长效机制", "分类施策"],
         theory_ids=ALL, steps=["after", "how"]),
    dict(theme="文化", subcategory="监督管理",
         bullet="对过度商业化、同质化保持警惕，划清底线、加强审核，守住非遗本真，避免只剩直播的『壳』、丢了技艺的『核』。",
         tags=["文化", "非遗传承", "监督管理", "守正创新"],
         theory_ids=COMP + EMER, steps=["why", "handle"]),
    dict(theme="文化", subcategory="服务群众",
         bullet="把公共文化服务送到群众身边，用流动书屋、社区展演、点单式配送，让文化供给对着需求走，群众在家门口就能享受文化。",
         tags=["文化", "文化建设", "民生实事", "服务群众", "基层治理"],
         theory_ids=PLAN + COMP, steps=["before", "how"]),

    # ============ 经济做法 ============
    dict(theme="经济", subcategory="产业升级",
         bullet="围绕主导产业延链补链强链，用技改补贴、数字贷降低企业上云用数成本，以技改带就业升级，让产业升级和岗位扩容一起走。",
         tags=["经济", "制造业当家", "新质生产力", "就业保障", "数字赋能"],
         theory_ids=COMP + PLAN, steps=["why", "how"]),
    dict(theme="经济", subcategory="分类施策",
         bullet="对不同企业分类施策：给成长型的企业搭平台、给转型难的企业送服务、给困难企业兜底线，不搞『一刀切』式的扶持。",
         tags=["经济", "制造业当家", "营商环境", "分类施策", "服务群众"],
         theory_ids=ALL, steps=["during", "handle", "how"]),
    dict(theme="经济", subcategory="就业保障",
         bullet="转岗培训跟着产业走，政府定单、企业接单、院校接单，把培训开到园区门口，让劳动者学完就能上岗，化解技能错配。",
         tags=["经济", "就业保障", "新质生产力", "民生实事", "服务群众"],
         theory_ids=COMP + PLAN, steps=["how", "after"]),
    dict(theme="经济", subcategory="长效机制",
         bullet="既算眼前账，也算长远账，把一次性补贴转成能力提升，把短期岗位变成稳定就业，用社保兜底托住转型阵痛，让技术红利惠及更多人。",
         tags=["经济", "就业保障", "民生实事", "长效机制"],
         theory_ids=COMP, steps=["after", "how"]),
    dict(theme="经济", subcategory="粮食安全",
         bullet="守住耕地红线、藏粮于地藏粮于技，用高标准农田和良种推广稳住产量，同时延伸产业链让种粮有钱赚，调动农民积极性。",
         tags=["经济", "粮食安全", "乡村振兴", "长效机制"],
         theory_ids=COMP + PLAN, steps=["why", "how"]),
    dict(theme="经济", subcategory="数字赋能",
         bullet="用大数据给企业『画像』，需求精准匹配政策、服务主动找上门，从『企业找政策』变成『政策找企业』，把营商环境做实。",
         tags=["经济", "营商环境", "政务服务", "数字政府", "数字赋能"],
         theory_ids=PLAN + COMP, steps=["how", "why"]),

    # ============ 调研做法 ============
    dict(theme="调研", subcategory="调研摸底",
         bullet="分层抽样，按对象类型、区域分布拉开样本，别只调研几家『明星点』、只听『好话』，让样本能代表真实全貌。",
         tags=["调研", "基层治理", "摸底", "分类施策"],
         theory_ids=PLAN, steps=["before", "during"]),
    dict(theme="调研", subcategory="数字赋能",
         bullet="线下走访和线上数据交叉验证，既看现场实况，也查平台后台，用两把尺子量同一件事，把真实情况摸上来。",
         tags=["调研", "基层治理", "数字赋能", "监督管理"],
         theory_ids=PLAN, steps=["during", "why"]),
    dict(theme="调研", subcategory="问题导向",
         bullet="带着问题清单去、带着数据回来，把群众最关心的痛点、最急的诉求问清楚，记录一手情况，必要时回头再核一遍。",
         tags=["调研", "基层治理", "民生实事", "问题导向"],
         theory_ids=PLAN, steps=["during", "before"]),
    dict(theme="调研", subcategory="长效机制",
         bullet="调研不能一报了之：汇总共性问题形成有数据、有案例、有对策的报告，及时向群众反馈，把成果转化成具体举措，让调研真正落地。",
         tags=["调研", "基层治理", "长效机制", "群众参与"],
         theory_ids=PLAN, steps=["after"]),
    dict(theme="调研", subcategory="组织协调",
         bullet="先定清三件事——调研目的、调研对象、调研方式，目的决定问什么、对象决定找谁、方式决定怎么问，想清楚再下去。",
         tags=["调研", "基层治理", "组织协调", "摸底"],
         theory_ids=PLAN, steps=["before"]),

    # ============ 基层治理做法 ============
    dict(theme="基层治理", subcategory="宣传引导",
         bullet="宣传不是简单贴通知：线上把规则讲清、把好处说明，线下用社区能人、楼栋长面对面答疑，让群众听得进、愿意配合。",
         tags=["基层治理", "民生实事", "政务服务", "宣传引导", "群众参与"],
         theory_ids=PLAN + COMP, steps=["before", "during", "how"]),
    dict(theme="基层治理", subcategory="分类施策",
         bullet="先摸清谁配合、谁观望、谁有实际困难，能解决的当场办、有难度的说清路径、需要协调的及时上报，一把钥匙开一把锁。",
         tags=["基层治理", "民生实事", "分类施策", "服务群众"],
         theory_ids=ALL, steps=["during", "handle", "how"]),
    dict(theme="基层治理", subcategory="组织协调",
         bullet="坚持主体思维：对上请示汇报争取支持，对下发动群众共同参与，横向联动社区、物业、志愿队，把八方力量拧成一股绳。",
         tags=["基层治理", "乡村振兴", "政务服务", "组织协调"],
         theory_ids=PLAN + COMP, steps=["before", "during"]),
    dict(theme="基层治理", subcategory="应急处突",
         bullet="遇到突发情况先稳住场面、保障安全，再一路查因、一路沟通、一路处置，边控场边核实，把工作做在明处，让群众放心。",
         tags=["基层治理", "安全生产", "公共安全", "应急处突", "群众参与"],
         theory_ids=EMER, steps=["steady", "handle", "before"]),
    dict(theme="基层治理", subcategory="长效机制",
         bullet="事后做好三件事：及时反馈回应关切、复盘上报写清经验、健全机制补上漏洞，把一次处置变成一类问题的解法。",
         tags=["基层治理", "民生实事", "安全生产", "长效机制"],
         theory_ids=ALL, steps=["after"]),
    dict(theme="基层治理", subcategory="监督管理",
         bullet="用『回头看』闭环管理：定期巡查、发现问题建台账、整改销号、结果公示，让制度长牙、纪律带电，防止问题反弹。",
         tags=["基层治理", "安全生产", "公共安全", "监督管理", "长效机制"],
         theory_ids=PLAN + EMER, steps=["after", "handle"]),

    # ============ 标杆题标准做法（来自 2026 广东省考真题解析 + 用户复盘记录）============
    # 题：闲置物品交换宣传（qid 164247...），用户三步骨架：事前调研分层 / 事中办好活动+奖励 / 事后长效机制
    dict(id="bullet-std-164247-1", theme="宣传", subcategory="调研分层",
         bullet="先摸底再宣传：通过问卷、走访、小程序了解居民闲置物品的种类数量、参与意愿和顾虑诉求，再按人群分层——年轻人看重时尚二手、断舍离，长者和家庭主妇看重省钱实用、物尽其用，商户看重清仓降本，把不同人群的不同需求分别归类，宣传才能有的放矢。",
         tags=["宣传引导", "群众参与", "摸底", "分类施策"],
         cases=[],
         source="2026广东省考真题解析+用户复盘", theory_ids=PLAN, steps=["before"]),
    dict(id="bullet-std-164247-2", theme="宣传", subcategory="激励活动",
         bullet="事中一边造势一边激励：讲清活动的时间地点、参与方式、交换买卖规则和物品范围，把节约资源、低碳环保、省钱便民、增进邻里互动的价值说明白；线上用居民群、公众号、小程序推送亮点，线下张贴海报、摆摊宣讲、现场答疑，对老人等特殊群体上门讲；同时设置绿色积分兑换、评选『循环达人』等激励，让居民有动力参与，并安排专人审核物品、维护秩序、当场处理纠纷。",
         tags=["宣传引导", "群众参与", "激励", "分类施策"],
         cases=[],
         source="2026广东省考真题解析+用户复盘", theory_ids=PLAN, steps=["during"]),
    dict(id="bullet-std-164247-3", theme="宣传", subcategory="长效机制",
         bullet="事后把成效固化下来，防止一阵风：一是持续更新活动动态、推送精彩瞬间，收集群众反馈、及时回应诉求；二是复盘统计参与人数和成交量，补齐宣传短板；三是把闲置交换群和志愿者队伍固定下来，定期办『绿色换物节』，把积分兑换和绿色行为绑定，让闲置交换从一次活动变成社区常态。",
         tags=["宣传引导", "群众参与", "长效机制"],
         cases=[],
         source="2026广东省考真题解析+用户复盘", theory_ids=PLAN, steps=["after"]),
]


# 口径统一（三层，不再混叫「标签」）：
#   场景 theme   = 这道题考什么任务，如 宣传 / 调研 / 生态 / 文化 / 经济 / 基层治理
#   标签 tags    = 匹配用的通用话题 + 适用环节，如 绿美广东 / 宣传引导 / 长效机制
#   案例 cases   = 子弹可引用的具体案例素材，如 绿美广东 / 万里碧道 / 佛山数字贷
# 一条子弹的展示形式：场景：生态 —— 子弹(做法句) ［案例：绿美广东、万里碧道］

# 题库话题词（用于题干匹配；不算「案例」，也不是「场景」）
TOPIC_WORDS = {
    "绿美广东", "生态文明", "文化建设", "非遗传承", "制造业当家", "新质生产力",
    "就业保障", "粮食安全", "乡村振兴", "百千万工程", "民生实事", "政务服务",
    "数字政府", "营商环境", "基层治理", "安全生产", "公共安全", "科技创新",
}

# 场景 -> 可引用的广东案例素材（答题时举例用）
SCENE_CASES: dict[str, list[str]] = {
    "生态": ["绿美广东", "万里碧道", "说明：以具体案例支撑，答题时挑1个即可"],
    "文化": ["非遗+文旅", "醒狮彩扎", "博物馆打卡"],
    "经济": ["佛山数字贷", "东莞散裂中子源", "广货行天下"],
    "调研": ["分层抽样", "线上线下交叉验证"],
    "基层治理": ["百千万工程", "党群服务中心", "社区网格员"],
}


def normalize(b: dict, idx: int) -> dict:
    b = dict(b)
    b["id"] = b.get("id") or f"bullet-{b['theme']}-{idx:03d}"
    all_tags = b.get("tags", [])
    # 标签 = 通用话题词 + 适用环节词（宣传引导/长效机制等）；场景名不进标签
    topic_tags = [t for t in all_tags if t in TOPIC_WORDS]
    scene_tags = [t for t in all_tags if t not in TOPIC_WORDS and t != b["theme"]]
    b["tags"] = b.get("tags_override", topic_tags + scene_tags)
    # 案例：显式指定（含空列表=本题不需要案例）优先，否则按场景映射挂标准案例
    if "cases" in b:
        b["cases"] = b["cases"]
    else:
        b["cases"] = [c for c in SCENE_CASES.get(b["theme"], []) if not c.startswith("说明")]
    b["case_themes"] = b.get("case_themes", topic_tags)  # 兼容旧字段，仅存题库话题词
    b["theory_ids"] = b.get("theory_ids", [])
    b["steps"] = b.get("steps", [])
    b["source"] = b.get("source", "广东面试真题高分做法提炼")
    b["is_verified"] = b.get("is_verified", 1)
    b["created_at"] = GENERATED_AT
    return b


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true", help="导出 JSON 供预览")
    args = ap.parse_args()
    rows = [normalize(b, i) for i, b in enumerate(BULLETS, start=1)]

    with get_conn() as conn:
        for b in rows:
            conn.execute(
                """INSERT INTO ib_bullet_library
                   (id, theme, subcategory, bullet, case_themes, tags, cases, theory_ids, steps, source, is_verified, created_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     theme=EXCLUDED.theme, subcategory=EXCLUDED.subcategory, bullet=EXCLUDED.bullet,
                     case_themes=EXCLUDED.case_themes, tags=EXCLUDED.tags, cases=EXCLUDED.cases,
                     theory_ids=EXCLUDED.theory_ids, steps=EXCLUDED.steps,
                     source=EXCLUDED.source, is_verified=EXCLUDED.is_verified, created_at=EXCLUDED.created_at""",
                (b["id"], b["theme"], b["subcategory"], b["bullet"],
                 json.dumps(b["case_themes"], ensure_ascii=False),
                 json.dumps(b["tags"], ensure_ascii=False),
                 json.dumps(b["cases"], ensure_ascii=False),
                 json.dumps(b["theory_ids"], ensure_ascii=False),
                 json.dumps(b["steps"], ensure_ascii=False),
                 b["source"], b["is_verified"], b["created_at"]),
            )
        conn.commit()
        total = conn.execute("SELECT COUNT(*)::int n FROM ib_bullet_library").fetchone()["n"]

    print(f"OK written={len(rows)} total={total}")
    if args.export:
        out = ROOT / "data" / "interview" / "bullet_library_preview.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"exported -> {out}")


if __name__ == "__main__":
    main()
