# -*- coding: utf-8 -*-
"""v8 扁平子弹库 seed —— 一条子弹 = 一句短做法/短论证 + 多标签。

口径（用户 2026-12-14 定稿）：
- 场景是子弹的标签（scene_tags 可多值），不是外层归属 —— "收集反馈复盘"同时挂宣传/组织/应急。
- 一条子弹只写一个做法点，不写整段答案。
- type=做法：怎么干；type=论证：怎么证明。论证库 14 条迁来（论证方法 4 条留教材层）。
- step：适用环节 before/during/after/what/why/how/steady/handle/close。取子弹时按 step 过滤防串台。
- cases：可为空，方法题不硬塞案例。
- source：真题解析/课程讲次，不编造。

用法（容器内）：
  python /app/scripts/seed_ib_bullets_flat.py            # 写入（按 id upsert）
  python /app/scripts/seed_ib_bullets_flat.py --export   # 同时导出 JSON 供预览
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
INTER = ["th_interpersonal"]
SCEN = ["th_scenario"]

# 场景标签统一取值：宣传 / 组织管理 / 应急应变 / 调研 / 综合分析 / 通用
S_XC, S_ZZ, S_YJ, S_DY, S_ZH, S_TY = "宣传", "组织管理", "应急应变", "调研", "综合分析", "通用"


def b(bid, text, typ, scenes, topics, acts, steps, source="广东面试真题解析+课程", prove="", cases=None, theory=None):
    return dict(id=bid, text=text, type=typ, scene_tags=scenes, topic_tags=topics,
                act_tags=acts, step=steps if isinstance(steps, list) else [steps],
                prove=prove, cases=cases or [], theory_ids=theory or ALL, source=source)


# ============================ 做法子弹 ============================
BULLETS: list[dict] = [
    # ---------- 事前/摸底/调研（通用，跨场景）----------
    b("fb-before-01", "先摸底再动手：问卷、走访、开座谈会，把对象是谁、需求是什么、顾虑在哪里摸清楚，不凭想象办事",
      "做法", [S_XC, S_ZZ, S_DY, S_ZH], ["基层治理"], ["摸底", "问题导向"], ["before", "what"], source="P17组织管理/真题解析"),
    b("fb-before-02", "区分不同人群需求分类施策：年轻人、老年人、商户各有各的诉求，分门别类才能对准下药",
      "做法", [S_XC, S_ZZ, S_DY, S_ZH], ["基层治理", "民生实事"], ["分类施策", "摸底"], ["before", "how"], source="2026闲置交换真题解析+用户复盘"),
    b("fb-before-03", "定清三件事——目的、对象、方式：目的决定做什么，对象决定找谁，方式决定怎么做，想清楚再下去",
      "做法", [S_ZZ, S_DY], ["基层治理"], ["组织协调", "摸底"], ["before"], source="P23调研组织"),
    b("fb-before-04", "开协调会统一思想，明确分工、时间节点和责任到人，避免各干各的",
      "做法", [S_ZZ], ["基层治理"], ["组织协调"], ["before"], source="P15组织管理"),
    b("fb-before-05", "预判风险和预案：把可能出现的突发情况列出来，备好备选方案，遇事不慌",
      "做法", [S_ZZ, S_YJ], ["公共安全"], ["应急处突", "组织协调"], ["before", "steady"], source="P29问题解决"),
    b("fb-before-06", "用小程序、线上问卷拓宽摸底渠道，数据后台交叉验证，别只听汇报、只看样板点",
      "做法", [S_DY, S_XC], ["数字政府"], ["数字赋能", "摸底", "问题导向"], ["before", "during"], source="P20数字赋能"),

    # ---------- 事中/宣传/造势/激励 ----------
    b("fb-during-01", "线上线下同步造势：居民群公众号推亮点，线下海报、摆摊、现场答疑，对老人上门讲，让信息到人",
      "做法", [S_XC, S_ZZ], ["基层治理"], ["宣传引导", "群众参与"], ["during", "how"], source="2026闲置交换真题解析+用户复盘"),
    b("fb-during-02", "讲清规则再开展：时间地点、参与方式、物品范围、交换规则说明白，诚信交易、不生纠纷",
      "做法", [S_XC, S_ZZ], ["基层治理"], ["宣传引导", "监督管理"], ["during"], source="2026闲置交换真题解析"),
    b("fb-during-03", "设激励调动积极性：绿色积分兑换、评『达人』、树立典型，让群众有动力参与、愿意坚持",
      "做法", [S_XC, S_ZZ], ["基层治理", "民生实事"], ["激励", "群众参与"], ["during"], source="2026闲置交换真题解析+用户复盘"),
    b("fb-during-04", "分类施策一把钥匙开一把锁：愿意的给便利、观望的上门讲清好处、有困难的主动帮，不搞一刀切",
      "做法", [S_ZZ, S_YJ, S_XC], ["基层治理", "民生实事"], ["分类施策", "服务群众"], ["during", "handle"], source="P18组织管理"),
    b("fb-during-05", "安排专人审核把关、维护现场秩序，发现问题当场处理，把纠纷化解在萌芽",
      "做法", [S_XC, S_ZZ, S_YJ], ["公共安全"], ["监督管理", "应急处突"], ["during", "handle"], source="2026闲置交换真题解析"),
    b("fb-during-06", "主体联动：对上请示争取支持，对下发动群众参与，横向联动社区、物业、志愿队，把八方力量拧成一股绳",
      "做法", [S_ZZ, S_YJ], ["基层治理"], ["组织协调", "群众参与"], ["during", "before"], source="P15组织管理"),
    b("fb-during-07", "抓主要矛盾和关键环节，领导带头亲自盯，把资源投到最影响成败的地方",
      "做法", [S_ZZ, S_YJ], ["基层治理"], ["组织协调"], ["during", "handle"], source="P16组织管理"),

    # ---------- 事后/长效/反馈（用户点名：跨场景复用）----------
    b("fb-after-01", "收集反馈、复盘参与人数和成效，回应群众诉求、补齐短板，用数据说话",
      "做法", [S_XC, S_ZZ, S_YJ, S_DY, S_ZH], ["基层治理"], ["反馈", "问题导向", "长效机制"], ["after", "close"], source="P28组织管理/真题解析"),
    b("fb-after-02", "固化长效机制：把交换群、志愿者队伍、活动制度固定下来，定期办、常态抓，防止一阵风",
      "做法", [S_XC, S_ZZ, S_YJ, S_ZH], ["基层治理"], ["长效机制", "群众参与"], ["after"], source="2026闲置交换真题解析+用户复盘"),
    b("fb-after-03", "把好做法写进制度、纳入考核，明确标准和责任人，让制度长牙、纪律带电",
      "做法", [S_ZZ, S_YJ, S_ZH], ["基层治理"], ["长效机制", "监督管理"], ["after", "how"], source="P28组织管理"),
    b("fb-after-04", "及时公开进展和结果，接受群众监督，回应关切，把工作做在明处",
      "做法", [S_ZZ, S_YJ, S_XC], ["政务服务"], ["反馈", "监督管理"], ["after", "handle"], source="P30问题解决"),
    b("fb-after-05", "『回头看』闭环管理：定期巡查、发现问题建台账、整改销号、结果公示，防止反弹",
      "做法", [S_ZZ, S_YJ], ["安全生产", "公共安全"], ["监督管理", "长效机制"], ["after", "handle"], source="P31问题解决"),
    b("fb-after-06", "总结上报：把经验做法、数据成效形成报告，既报喜也报忧，为下一步决策提供依据",
      "做法", [S_ZZ, S_DY], ["基层治理"], ["长效机制", "反馈"], ["after"], source="P22调研"),

    # ---------- 应急应变：稳场面/处置/长效 ----------
    b("fb-emer-01", "遇突发先稳住场面、保障安全，安抚情绪、控制局面，把人稳住再谈别的",
      "做法", [S_YJ], ["公共安全"], ["应急处突", "服务群众"], ["steady"], source="P29问题解决", theory=EMER),
    b("fb-emer-02", "边控场边核实：一路维持秩序、一路查清原因、一路沟通当事人，不慌不乱同步推进",
      "做法", [S_YJ], ["公共安全", "安全生产"], ["应急处突", "分类施策"], ["steady", "handle"], source="P29问题解决", theory=EMER),
    b("fb-emer-03", "分清轻重缓急分类处置：先救人止损、再查因追责、后完善制度，一把钥匙开一把锁",
      "做法", [S_YJ], ["公共安全"], ["分类施策", "应急处突"], ["handle"], source="P30问题解决", theory=EMER),
    b("fb-emer-04", "及时上报、请求支援，重大情况不瞒报不拖延，该请专业部门就请专业部门",
      "做法", [S_YJ], ["公共安全"], ["组织协调", "应急处突"], ["steady", "handle"], source="P29问题解决", theory=EMER),
    b("fb-emer-05", "公开信息回应关切，防止谣言扩散，用权威发布稳定人心",
      "做法", [S_YJ], ["政务服务", "公共安全"], ["宣传引导", "应急处突"], ["handle"], source="P30问题解决", theory=EMER),
    b("fb-emer-06", "举一反三堵漏洞：把一次处置变成一类问题的解法，完善预案、健全机制，防止再犯",
      "做法", [S_YJ], ["公共安全", "安全生产"], ["长效机制", "问题导向"], ["after"], source="P31问题解决", theory=EMER),

    # ---------- 综合分析：表态/原因/意义/问题/对策 ----------
    b("fb-comp-01", "表态定位先亮明态度：肯定价值或指出隐忧，辩证看待、不偏激，给整段定调",
      "做法", [S_ZH], [], ["表态", "问题导向"], ["what"], source="P6-P9综合分析", theory=COMP),
    b("fb-comp-02", "原因从政策背景切入：这一现象顺应了政策导向和时代趋势，体现治理理念转变",
      "做法", [S_ZH], ["百千万工程", "绿美广东"], ["原因"], ["why"], source="P10原因角度", theory=COMP),
    b("fb-comp-03", "原因从主体需要切入：回应了群众、企业、青年等主体的现实需要，这是根本动力",
      "做法", [S_ZH], ["民生实事"], ["原因"], ["why"], source="P10万能必用点", theory=COMP),
    b("fb-comp-04", "意义按个人—社会—国家分层展开，一层一个得分点，层层递进有说服力",
      "做法", [S_ZH], [], ["意义"], ["why"], source="P10意义五维度", theory=COMP),
    b("fb-comp-05", "问题从对策反推：要提某项对策，说明现实中存在对应短板，问题与对策一一对应",
      "做法", [S_ZH], [], ["问题导向", "对策"], ["why", "how"], source="P12问题技巧", theory=COMP),
    b("fb-comp-06", "对策用动宾结构提论点：强化制度约束、推动产业转型、丰富传播形式，考官一听就懂",
      "做法", [S_ZH], [], ["对策"], ["how"], source="P12对策十类", theory=COMP),
    b("fb-comp-07", "万能对策四件套——制度、人才、科技、宣传，但每条必须展开到具体做法，不能停在口号",
      "做法", [S_ZH], [], ["对策"], ["how"], source="P12万能对策库", theory=COMP),
    b("fb-comp-08", "递进论证串链条：通过做什么→进而怎样→使得什么→最终实现目标，把行为和效果连起来",
      "做法", [S_ZH], [], ["论证方法"], ["why", "how"], source="P11递进论证", theory=COMP),
    b("fb-comp-09", "这一现象符合当前政策方向——广东考过的题都契合政策导向，这是稳妥的必打点",
      "做法", [S_ZH], ["百千万工程", "绿美广东"], ["原因", "表态"], ["why", "what"], source="P3政策必打点", theory=COMP),

    # ---------- 人际沟通 / 情景模拟 ----------
    b("fb-inter-01", "先自省摆正心态：遇事先从自己身上找原因，不急着辩解、不推卸责任",
      "做法", [S_ZZ], [], ["服务群众"], ["what"], source="P人际沟通", theory=INTER),
    b("fb-inter-02", "主动沟通化解分歧：找个合适场合把话说开，多听对方想法，求同存异",
      "做法", [S_ZZ], [], ["服务群众", "宣传引导"], ["how"], source="P人际沟通", theory=INTER),
    b("fb-inter-03", "总结提升：事后反思、补齐短板，把矛盾变成改进工作的契机",
      "做法", [S_ZZ, S_ZH], [], ["长效机制"], ["after"], source="P人际沟通", theory=INTER),
    b("fb-scen-01", "入情入境进入角色：先称呼、亮身份、表态度，把听众带入情境",
      "做法", [S_XC], [], ["服务群众"], ["what"], source="P情景模拟", theory=SCEN),
    b("fb-scen-02", "讲清事实有理有据：把政策、情况、利弊说明白，动之以情晓之以理",
      "做法", [S_XC], [], ["宣传引导"], ["how"], source="P情景模拟", theory=SCEN),
    b("fb-scen-03", "软硬兼顾达成目的：既耐心劝导又守住底线，把问题解决、把工作推进",
      "做法", [S_XC, S_YJ], [], ["服务群众", "长效机制"], ["how", "after"], source="P情景模拟", theory=SCEN),

    # ---------- 主题做法：生态/文化/经济/基层/乡村/安全（场景多为组织/宣传，主题标签区分）----------
    b("fb-topic-eco-01", "从闲置置换、旧物改造这类低门槛活动切入，先让群众尝到甜头，再引导到低碳生活",
      "做法", [S_XC, S_ZZ], ["生态", "绿美广东"], ["群众参与", "宣传引导"], ["during", "how"], source="2026闲置交换真题解析"),
    b("fb-topic-eco-02", "把绿色行为纳入积分兑换、红黑榜，用『小积分』撬动『大环保』，让习惯留得住",
      "做法", [S_ZZ, S_XC], ["生态", "绿美广东", "生态文明"], ["激励", "长效机制"], ["after"], source="课程P3素材"),
    b("fb-topic-eco-03", "用小程序记录居民置换、减排行为，生成绿色『成绩单』，既便调度又作激励",
      "做法", [S_XC, S_ZZ], ["生态", "数字政府"], ["数字赋能", "激励"], ["during"], source="课程数字赋能"),
    b("fb-topic-cul-01", "用直播、数字展厅让文物技艺『活』起来，先被看见再被热爱，传播才有生命力",
      "做法", [S_XC, S_ZZ], ["文化", "文化建设", "非遗传承"], ["宣传引导", "数字赋能"], ["during", "how"], source="P3/P10素材"),
    b("fb-topic-cul-02", "推动『文化+旅游+科技』融合，打造沉浸式体验和研学线路，把文化资源变成看得见的收益",
      "做法", [S_ZZ], ["文化", "乡村振兴"], ["融合发展", "长效机制"], ["how"], source="P10文旅素材"),
    b("fb-topic-cul-03", "一手抓传播一手抓传承人扶持：定标准、给补贴、建梯队，让年轻人愿意学、能靠手艺吃饭",
      "做法", [S_ZZ], ["文化", "非遗传承", "民生实事"], ["长效机制", "分类施策"], ["after"], source="P10非遗素材"),
    b("fb-topic-eco-04", "围绕主导产业延链补链强链，用技改补贴、数字贷降低企业上云用数成本",
      "做法", [S_ZZ], ["经济", "制造业当家", "新质生产力"], ["分类施策"], ["how"], source="课程经济素材"),
    b("fb-topic-eco-05", "转岗培训跟着产业走：政府定单、企业接单、院校接单，培训开到园区门口，学完就能上岗",
      "做法", [S_ZZ], ["经济", "就业保障"], ["服务群众", "分类施策"], ["how", "after"], source="课程就业素材"),
    b("fb-topic-eco-06", "用大数据给企业『画像』，需求精准匹配政策，从『企业找政策』变成『政策找企业』",
      "做法", [S_ZZ], ["经济", "营商环境", "数字政府"], ["数字赋能", "服务群众"], ["how"], source="课程营商环境素材"),
    b("fb-topic-rural-01", "守住耕地红线、藏粮于地藏粮于技，用高标准农田和良种稳住产量，延伸产业链让种粮有钱赚",
      "做法", [S_ZZ, S_ZH], ["经济", "粮食安全", "乡村振兴"], ["长效机制"], ["how", "why"], source="课程粮食安全素材"),
    b("fb-topic-rural-02", "发展乡村特色产业，把农产品做成品牌、接上电商和文旅，让农民增收有门路",
      "做法", [S_ZZ], ["乡村振兴", "经济"], ["分类施策", "长效机制"], ["how"], source="2026金柚丝苗米真题解析"),
    b("fb-topic-safe-01", "安全生产请专家帮扶排查隐患，压实企业主体责任，把风险消灭在萌芽",
      "做法", [S_ZZ, S_YJ], ["安全生产", "公共安全"], ["监督管理", "问题导向"], ["during", "handle"], source="2025安全生产真题解析"),
    b("fb-topic-safe-02", "针对电动车充电、集中停放这类隐患，划设专门区域、配齐设施、加强巡查，堵住安全漏洞",
      "做法", [S_ZZ, S_YJ], ["安全生产", "公共安全"], ["监督管理", "应急处突"], ["during", "handle"], source="2024人民安全真题解析"),
    b("fb-topic-livelihood-01", "公共服务向特殊群体倾斜：对老人、行动不便的上门办、帮着办，把服务送到身边",
      "做法", [S_ZZ], ["民生实事", "基层治理"], ["服务群众", "分类施策"], ["during", "how"], source="P文化服务/民生素材"),

    # ============================ 论证子弹（从论证库迁入，14条）============================
    # 论证方法4条（递进/举例/对比/反面）是"工艺"，留在教材层方法论，不迁。
    b("arg-01", "之所以出现这一现象，根本上是因为顺应了政策导向与时代趋势，体现治理理念和发展方式转变",
      "论证", [S_ZH], ["百千万工程", "绿美广东"], ["原因"], ["why"], source="P10政策背景角度", prove="政策背景、治理理念转变"),
    b("arg-02", "这一发展离不开互联网、短视频、直播的普及和交通物流的便利，技术条件提供了支撑",
      "论证", [S_ZH], ["数字政府"], ["原因"], ["why"], source="P10技术发展角度", prove="技术发展、客观条件"),
    b("arg-03", "这一现象之所以出现，根本上是因为它回应了群众、企业、青年、老年等主体的现实需要",
      "论证", [S_ZH], ["民生实事"], ["原因"], ["why"], source="P10主体需要角度", prove="主体需要、现实需求"),
    b("arg-04", "原因分客观（政策背景、技术发展）和主观（主体需要）两层，一层一个得分点",
      "论证", [S_ZH], [], ["原因"], ["why"], source="P10主客观结合", prove="原因分析框架"),
    b("arg-05", "这一举措的意义可以从个人、社会、国家三个层面展开，层层递进",
      "论证", [S_ZH], [], ["意义"], ["why"], source="P10意义五维度", prove="个人—社会—国家分层"),
    b("arg-06", "意义回答的是『为什么好』——事情发生后带来的积极影响，与原因（为什么会）严格区分",
      "论证", [S_ZH], [], ["意义"], ["why"], source="P10意义=为什么好", prove="意义定位"),
    b("arg-07", "强化制度约束、推动产业转型、丰富传播形式——对策用动宾结构，说清谁来做、怎么做、达到什么效果",
      "论证", [S_ZH], [], ["对策"], ["how"], source="P12动宾提论点", prove="对策表达规范"),
    b("arg-08", "完善绿色生产标准、鼓励环保技改、加强社区校园科普——制度、产业、宣传三管齐下",
      "论证", [S_ZH, S_ZZ], ["生态", "绿美广东"], ["对策"], ["how"], source="P12绿色发展对策", prove="绿色发展对策示范"),
    b("arg-09", "丰富传播形式、拓展参与场景、培养专业人才——让传统文化既活得起来又传得下去",
      "论证", [S_ZH, S_ZZ], ["文化", "非遗传承"], ["对策"], ["how"], source="P12传统文化对策", prove="文化传播对策示范"),
    b("arg-10", "制度、人才、科技、宣传是万能对策，但每条都要展开——完善哪些法规、用什么方式监管、通过什么渠道宣传",
      "论证", [S_ZH], [], ["对策"], ["how"], source="P12万能对策库", prove="万能对策框架"),
    b("arg-11", "提不出问题时用对策反推：既然要提这项对策，说明现实中存在对应短板，问题与对策一一对应",
      "论证", [S_ZH], [], ["问题导向"], ["why"], source="P12问题技巧", prove="问题发现方法"),
    b("arg-12", "问题一笔带过还是浓墨重彩要看现象性质：积极现象轻点，消极现象重析，问题是对策前的桥梁",
      "论证", [S_ZH], [], ["问题导向"], ["why"], source="P12问题的作用", prove="问题详略判断"),
    b("arg-13", "我认为××是值得肯定、具有重要意义的，它对A对B具有基础性作用——直抒己见的表态起手式",
      "论证", [S_ZH], [], ["表态", "金句"], ["what"], source="P金句表态起手式", prove="表态表达模板"),
    b("arg-14", "当前××不断推进，群众对××的需求不断提升，在此背景下××成为重要抓手——背景引入式开头",
      "论证", [S_ZH], [], ["表态", "金句"], ["what"], source="P金句背景引入", prove="开头表达模板"),
]


def normalize(b: dict) -> dict:
    d = dict(b)
    d.setdefault("prove", "")
    d.setdefault("cases", [])
    d.setdefault("theory_ids", ALL)
    d.setdefault("source", "广东面试真题解析+课程")
    d["status"] = "active"
    d["created_at"] = GENERATED_AT
    # 兼容旧字段：bullet/bullet_text 都指向 text
    d["bullet"] = d["text"]
    d["subcategory"] = "/".join(d["act_tags"][:2])
    d["tags"] = d["scene_tags"] + d["topic_tags"] + d["act_tags"]
    d["steps"] = d["step"]
    d["case_themes"] = d["topic_tags"]
    return d


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true", help="导出 JSON 供预览")
    args = ap.parse_args()
    rows = [normalize(b) for b in BULLETS]

    with get_conn() as conn:
        # 归档旧结构子弹（v7 及之前的整段做法句），不物理删除；只处理本次未覆盖的 id。
        new_ids = tuple(d["id"] for d in rows)
        conn.execute(
            "UPDATE ib_bullet_library SET status='archived' WHERE status='active' AND id <> ALL(%s)",
            (list(new_ids),),
        )
        for d in rows:
            conn.execute(
                """INSERT INTO ib_bullet_library
                   (id, theme, subcategory, text, type, bullet, scene_tags, topic_tags, act_tags,
                    prove, cases, case_themes, tags, theory_ids, steps, source, is_verified, status, created_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     theme=EXCLUDED.theme, subcategory=EXCLUDED.subcategory, text=EXCLUDED.text,
                     type=EXCLUDED.type, bullet=EXCLUDED.bullet, scene_tags=EXCLUDED.scene_tags,
                     topic_tags=EXCLUDED.topic_tags, act_tags=EXCLUDED.act_tags, prove=EXCLUDED.prove,
                     cases=EXCLUDED.cases, case_themes=EXCLUDED.case_themes, tags=EXCLUDED.tags,
                     theory_ids=EXCLUDED.theory_ids, steps=EXCLUDED.steps, source=EXCLUDED.source,
                     is_verified=EXCLUDED.is_verified, status=EXCLUDED.status, created_at=EXCLUDED.created_at""",
                (d["id"], "/".join(d["scene_tags"][:1]), d["subcategory"], d["text"], d["type"],
                 d["bullet"], json.dumps(d["scene_tags"], ensure_ascii=False),
                 json.dumps(d["topic_tags"], ensure_ascii=False),
                 json.dumps(d["act_tags"], ensure_ascii=False), d["prove"],
                 json.dumps(d["cases"], ensure_ascii=False),
                 json.dumps(d["case_themes"], ensure_ascii=False),
                 json.dumps(d["tags"], ensure_ascii=False),
                 json.dumps(d["theory_ids"], ensure_ascii=False),
                 json.dumps(d["steps"], ensure_ascii=False), d["source"], 1, d["status"], d["created_at"]),
            )
        conn.commit()

    print(f"OK written={len(rows)} (做法={sum(1 for r in rows if r['type']=='做法')}, 论证={sum(1 for r in rows if r['type']=='论证')})")

    if args.export:
        out = ROOT / "data/interview/bullet_library_flat.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print("exported ->", out)


if __name__ == "__main__":
    main()
