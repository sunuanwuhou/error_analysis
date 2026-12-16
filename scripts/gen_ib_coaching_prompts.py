#!/usr/bin/env python3
"""生成每题每步专属引导提示词。

设计目标：
- 由 WorkBuddy 批处理生成，但生成规则写在这里，后续可改规则重跑；
- 保留三题型固定骨架，不调用运行时 AI，不依赖 WorkBuddy；
- 题目关键词来自题干，例子只从已有/新增弹药里选，不编造硬数据。

用法：
  python scripts/gen_ib_coaching_prompts.py
  python scripts/gen_ib_coaching_prompts.py --limit 10 --out data/interview/coaching_preview.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
Q_TSV = ROOT / "data" / "interview" / "questions_for_prompts.tsv"
C_TSV = ROOT / "data" / "interview" / "corpus_for_prompts.tsv"
NEW_CARDS = ROOT / "data" / "interview" / "coaching_new_cards_v1.json"
DEFAULT_OUT = ROOT / "data" / "interview" / "coaching_prompts_v1.jsonl"

STEP_KEYS: dict[str, list[str]] = {
    "th_comprehensive": ["what", "why", "how"],
    "th_planning": ["before", "during", "after"],
    "th_emergency": ["steady", "handle", "after"],
}
STEP_TITLES = {
    "what": "第一步 · 是什么",
    "why": "第二步 · 为什么",
    "how": "第三步 · 怎么做",
    "before": "第一步 · 事前",
    "during": "第二步 · 事中",
    "after": "第三步 · 事后",
    "steady": "第一步 · 定性质稳场面",
    "handle": "第二步 · 分类处置",
}

# 标签 -> 话题说法（写进引导里，避免空泛）
TAG_TOPIC = {
    "基层治理": "基层治理现代化",
    "文化建设": "文化建设与文化自信",
    "非遗传承": "非遗传承与创新",
    "粮食安全": "粮食安全",
    "安全生产": "安全生产",
    "公共安全": "公共安全",
    "就业保障": "就业保障与新就业群体",
    "民生实事": "民生服务",
    "政务服务": "政务服务提质",
    "数字政府": "数字政府与政务提效",
    "乡村振兴": "乡村振兴",
    "绿美广东": "绿美广东与生态文明",
    "生态文明": "生态文明建设",
    "制造业当家": "制造业当家与广货行天下",
    "百千万工程": "百千万工程",
    "科技创新": "科技创新与新质生产力",
    "新质生产力": "新质生产力",
    "法治政府": "法治政府建设",
    "营商环境": "营商环境优化",
}

# 题干关键词 -> 话题标签（只做宽口径归类，不追求穷尽）
TOPIC_RULES: list[tuple[str, list[str]]] = [
    (r"人工智能|大模型|机器人|无人机|科技|技术|算法|数字|数据|平台", ["科技创新", "新质生产力"]),
    (r"就业|岗位|失业|劳动者|骑手|新业态|社保|欠薪|招聘", ["就业保障"]),
    (r"非遗|国风|国潮|传统文化|博物馆|阅读|思政|文化|榜样|雷锋|劳模", ["文化建设"]),
    (r"粮食|饭碗|耕地|种粮|食物|食品|丝苗米", ["粮食安全"]),
    (r"安全|应急|充电|交通|公路|隐患|事故|国家安全|防汛|施工", ["安全生产", "公共安全"]),
    (r"政务|办事|服务大厅|自助|审批|营商环境|广货|企业|投诉", ["政务服务"]),
    (r"乡村|村镇|农户|庭院|农田|农村|百千万", ["乡村振兴", "百千万工程"]),
    (r"绿色|低碳|生态|自然教育|环保|绿美", ["绿美广东", "生态文明"]),
    (r"无障碍|残障|老人|群众需求|民生|马拉松|赛事|医疗|养老", ["民生实事"]),
    (r"社区|街道|基层|自治|共建|共享|调研|治理", ["基层治理"]),
]

STAGE_BONUS = {
    "what": {"科技创新": 2, "新质生产力": 2, "就业保障": 2},
    "why": {"民生实事": 2, "乡村振兴": 2, "生态文明": 2, "科技创新": 1},
    "how": {"政务服务": 2, "数字政府": 2, "基层治理": 2, "就业保障": 1},
}

# 重点题手工覆盖：题库里这几题用通用模板会偏，先写实，后面可继续加。
OVERRIDES: dict[str, list[dict[str, Any]]] = {
    "3bba383703ea49c0bc8f34120b2b3bdf": [
        {
            "guide_question": "这是「技术进步 × 就业」的关系题，别只夸科技。先分别点出技术进步带来的新岗位、新业态，以及它对部分岗位的结构性冲击；再定性为「辩证看待、以人为主」。",
            "hint": "抓两个关键词：技术进步（新质生产力）、就业（民生之本）。一句话定性：技术不是就业的敌人，关键在怎么引导转型、兜住底线。",
            "reference": "表态定性：技术进步创造新动能、新职业，也会带来岗位替代和技能错配；态度是既拥抱技术，又把人的就业放在心上，统筹推进。",
            "topic_tags": ["科技创新", "新质生产力", "就业保障"],
            "example_ids": ["f15ed08f103648b5b48f10a6abbef89d", "card-tech-dji", "7c31e491e8af456fb7823df97e6a6289"],
        },
        {
            "guide_question": "分两路说：技术进步带来什么机遇，就业面临什么风险，各给一条具体理由，再补一句广东落点。",
            "hint": "机遇可写产业升级、新职业涌现、效率提升；风险可写岗位替代、技能错配、数字鸿沟。用惠州人工智能产业或大疆做广东落点。",
            "reference": "双向拆解：①促产业升级、催生新职业；②部分岗位被替代、技能错配；③广东有制造业基础和 AI 产业布局，要靠培训和服务把人带上。",
            "topic_tags": ["科技创新", "新质生产力", "就业保障"],
            "example_ids": ["f15ed08f103648b5b48f10a6abbef89d", "card-tech-neutron", "card-job-chef"],
        },
        {
            "guide_question": "提出统筹技术进步与就业的对策，按政府、企业、个人三个主体写，结尾回扣「技术向善、就业为本」。",
            "hint": "政府抓技能再培训和就业服务，企业抓岗位转型和技术向善，个人抓终身学习；最后别忘社保兜底。",
            "reference": "对策收尾：政府完善转岗培训与就业服务；企业扩大新岗位并履行社会责任；个人主动提升数字技能；以社会保障兜底，结尾回扣技术向善、就业为本。",
            "topic_tags": ["科技创新", "就业保障", "民生实事"],
            "example_ids": ["card-job-wage", "card-job-space", "card-tech-digitalloan"],
        },
    ],
    "42d95cd7d3db49debf89ae911757dfdf": [
        {
            "guide_question": "这是「citywalk 热」的现象题，别急着站队。先说清它是什么，再点出表面是打卡散步，背后是年轻人追求松弛感、深度体验城市。",
            "hint": "题干里有两种声音：松弛感 vs 消费降级。不要二选一，先承认两种解读都有道理，再说你的判断。",
            "reference": "表态定性：citywalk 反映年轻人从走马观花转向深度体验，也体现理性消费；应包容引导，而非简单贴标签。",
            "topic_tags": ["民生实事", "文化建设"],
            "example_ids": ["f364995308234351906d3a165a9b5de4", "04a757c00ffc4962b913eb3e9ae90fb8"],
        },
        {
            "guide_question": "从年轻人需求、城市供给、消费观念三个角度分析这一现象为什么火、带来什么影响。",
            "hint": "个人角度讲松弛感和获得感，城市角度讲老街巷、公共空间被看见，消费角度讲从炫耀型转向体验型。",
            "reference": "多维拆解：年轻人释放压力、城市文化空间被激活、理性消费兴起；同时提醒避免流量化、同质化。",
            "topic_tags": ["民生实事", "文化建设"],
            "example_ids": ["f364995308234351906d3a165a9b5de4", "77e0a45e7278463c9d2ff4efaec1b3e7"],
        },
        {
            "guide_question": "提出既保护年轻人体验、又提升城市供给的对策，结尾回扣「让城市更可漫步、更有温度」。",
            "hint": "政府完善步行环境和公共空间，商家做特色不做噱头，平台理性引导，结尾回扣城市温度。",
            "reference": "对策收尾：改善慢行系统与公共服务、引导特色业态、包容多元生活方式，让城市从打卡地变成宜居地。",
            "topic_tags": ["民生实事", "基层治理"],
            "example_ids": ["04a757c00ffc4962b913eb3e9ae90fb8", "6a7444f9d5d64aeaa5bb08f28aa6e813"],
        },
    ],
    "c0ca66a3711a4aa7b4b51291f0f3fc21": [
        {
            "guide_question": "这是「非遗直播」的辩证题：先肯定直播让非遗被看见，再点出过度商业化会稀释文化味，最后定性为「守正创新、适度开发」。",
            "hint": "题干两种声音是传承创新 vs 过度商业化。别只夸流量，也别一棍子打死，关键是边界和规范。",
            "reference": "表态定性：直播拓宽传播、带动就业，但过度商业化会损耗非遗本真；态度是支持创新、守住底线。",
            "topic_tags": ["非遗传承", "文化建设"],
            "example_ids": ["f805f01f32bb41b98a9a21ae2aa17954", "2123173e74134840a6cffabe15ad530e"],
        },
        {
            "guide_question": "分别说直播给非遗带来什么、过度商业化会带来什么问题，再举一个广东例子落地。",
            "hint": "好处：传播广、年轻人爱看、产品卖得出去；风险：同质化、空心化、重流量轻技艺。可引非遗+文旅、醒狮彩扎案例。",
            "reference": "双向拆解：传播与就业价值 + 本真性流失风险；用遂溪庭院、醒狮彩扎等广东案例说明活态传承。",
            "topic_tags": ["非遗传承", "乡村振兴"],
            "example_ids": ["e669d832af144496aa791858da4b0edc", "f805f01f32bb41b98a9a21ae2aa17954"],
        },
        {
            "guide_question": "提出「线上引流、线下守艺」的对策，写清政府、传承人、平台各做什么，结尾回扣守正创新。",
            "hint": "政府定标准给扶持，传承人守技艺核心，平台规范流量与分发；别让非遗只剩直播壳。",
            "reference": "对策收尾：规范直播营销、扶持传承人、开发体验场景，结尾回扣守正创新、活态传承。",
            "topic_tags": ["非遗传承", "文化建设"],
            "example_ids": ["f805f01f32bb41b98a9a21ae2aa17954", "2123173e74134840a6cffabe15ad530e"],
        },
    ],
}


def load_tsv(path: Path, parts: int) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        cells = line.split("|", parts - 1)
        if len(cells) == parts:
            rows.append(cells)
    return rows


def parse_tags(raw: str) -> list[str]:
    try:
        v = json.loads(raw or "[]")
        return [str(x) for x in v] if isinstance(v, list) else []
    except Exception:
        return []


def derive_tags(title: str, existing: list[str]) -> list[str]:
    tags = list(existing)
    for pattern, hit in TOPIC_RULES:
        if re.search(pattern, title):
            for t in hit:
                if t not in tags:
                    tags.append(t)
    return tags


def short_subject(title: str) -> str:
    s = title.strip().strip("“”\"「」")
    s = re.sub(r"^(请结合实际[，,]?|请你谈谈|请谈谈|谈谈你对|对此[，,]?|如果由你负责[，,]?)", "", s)
    s = re.sub(r"(请谈谈你的看法|谈谈你的理解|你怎么看|你认为怎么做|请谈谈你的认识)[？?。]*$", "", s)
    return s[:22] or title[:22]


def topic_phrase(tags: list[str], title: str) -> str:
    for t in tags:
        if t in TAG_TOPIC:
            return TAG_TOPIC[t]
    return short_subject(title)


def subclass(theory: str, title: str, tags: list[str]) -> str:
    if theory == "th_comprehensive":
        if re.search(r"与|关系|既要|也要|辩证|守正.*创新|底色", title):
            return "relation"
        if re.search(r"你怎么看|对此.*看法|现象|近年来|如今|越来越多|热衷|兴起", title):
            return "phenomenon"
        return "quote"
    if theory == "th_planning":
        if re.search(r"调研|了解|掌握|摸底|重点有哪些|重点关注", title):
            return "research"
        if re.search(r"解决|怎么办|不配合|不多|故障|不足|问题", title):
            return "coordination"
        if re.search(r"服务点|空间|站点|系统|建档|档案", title):
            return "service"
        return "activity"
    if re.search(r"情绪激动|摔倒|投诉|反映|争执|受伤|身体不适", title):
        return "public"
    if re.search(r"故障|无法|错误|系统|小程序|设备", title):
        return "system"
    if re.search(r"隐患|开裂|沉降|充电|安全|施工|震感", title):
        return "safety"
    return "dispute"


def pick_examples(tags: list[str], step_key: str, corpus: dict[str, dict[str, Any]], count: int = 3) -> list[str]:
    tagset = set(tags)
    scored: list[tuple[int, str]] = []
    for cid, card in corpus.items():
        ctags = set(card["tags"])
        overlap = len(tagset & ctags)
        if overlap <= 0:
            continue
        bonus = sum(1 for t in STAGE_BONUS.get(step_key, {}) if t in ctags)
        scored.append((overlap * 10 + bonus, cid))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [cid for _, cid in scored[:count]]


def build_prompt(q: dict[str, str], corpus: dict[str, dict[str, Any]], version: str, generated_at: str) -> list[dict[str, Any]]:
    qid = q["id"]
    theory = q["theory_id"]
    title = q["title"]
    tags = derive_tags(title, parse_tags(q["tags"]))
    topic = topic_phrase(tags, title)
    subject = short_subject(title)
    sub = subclass(theory, title, tags)
    out: list[dict[str, Any]] = []

    if qid in OVERRIDES:
        custom = OVERRIDES[qid]
        for i, step_key in enumerate(STEP_KEYS[theory], start=1):
            c = custom[i - 1]
            out.append({
                "id": f"{qid}::{i}::{version}",
                "question_id": qid,
                "step_no": i,
                "step_key": step_key,
                "step_title": STEP_TITLES[step_key],
                "topic_tags": c.get("topic_tags", tags),
                "guide_question": c["guide_question"],
                "hint": c["hint"],
                "reference": c["reference"],
                "example_ids": c.get("example_ids", []),
                "source": "workbuddy_manual",
                "version": version,
                "generated_at": generated_at,
            })
        return out

    for i, step_key in enumerate(STEP_KEYS[theory], start=1):
        if theory == "th_comprehensive":
            if sub == "relation":
                texts = {
                    "what": (
                        f"这是「{topic}」的关系题。先分别解释两边，再点出二者辩证统一，不要只站一边。",
                        f"把题干拆成两个关键词：{subject}。一句话定性：二者不是对立，而是相互促进、需要统筹。",
                        "表态定性：先解释 A、B 各是什么，再点出辩证统一，最后亮明态度——既要……又要……，不可偏废。",
                    ),
                    "why": (
                        "分别从两个角度说意义或风险，至少各给一条具体理由，再落到广东实际。",
                        f"一边讲「{topic}」带来的机遇，一边讲失衡的风险，最后用广东案例落点。",
                        "双向拆解：A 的意义 + B 的意义 + 失衡风险，每层一句；可到论证库「意义论证素材」找弹药。",
                    ),
                    "how": (
                        "提出统筹两边关系的对策，按主体分层写，结尾回扣二者关系。",
                        "按政府、企业、个人分层：政府建制度与服务，企业履责转型，个人提升能力。",
                        "对策收尾：每条写清主体+动作+载体，结尾回扣「既不……也不……，统筹推进」。",
                    ),
                }
            elif sub == "phenomenon":
                texts = {
                    "what": (
                        f"这是关于「{topic}」的社会现象题。先用一句话概括现象，再定性：是积极趋势、需要引导，还是喜忧并存。",
                        f"抓题干反复出现的词：{subject}。别只描述热闹，要说清背后反映的需求或问题。",
                        "表态定性：概括现象→点出本质（需求/治理/观念变化）→亮明态度。",
                    ),
                    "why": (
                        "从群众、治理、产业或文化三个角度，说这一现象为什么出现、带来什么影响。",
                        "个人层面讲获得感，社会层面讲公平或协同，行业层面讲新变化，补一句广东落点。",
                        "多维拆解：主体+意义+原因，至少三层；可用论证库「意义论证素材」与广东案例。",
                    ),
                    "how": (
                        "提出引导或规范这一现象的对策，再想一句升华收尾。",
                        "对策按「主体+动作+载体」写：政府搭平台、行业定标准、群众参与。",
                        "对策收尾：扬长避短、趋利避害，结尾回扣现象本质与价值导向。",
                    ),
                }
            else:
                texts = {
                    "what": (
                        f"这句话讲的是「{topic}」，核心不是复述原句，而是说清它为什么重要。",
                        f"把原句翻译成大白话：{subject}。再问自己，它针对什么问题、倡导什么做法？",
                        "表态定性：解释含义→点出政策或价值导向→亮明态度。",
                    ),
                    "why": (
                        "从个人、社会、国家或广东三个层面，说这句话的意义。",
                        "个人讲获得感，社会讲公平协同，国家讲政策方向，补一句广东落点。",
                        "分层论证：个人—社会—国家，或经济—政治—文化—生态，每层一句。",
                    ),
                    "how": (
                        "把这句话落到行动上，提出 2-3 条可执行做法并收尾。",
                        "写清主体+动作+载体，别停在「加强重视」；结尾回扣原句关键词。",
                        "对策收尾：每条可落地，结尾回扣原句，升华到广东实践或群众获得感。",
                    ),
                }
        elif theory == "th_planning":
            common = {
                "before": (
                    f"这件事开始前，先明确目标：围绕「{topic}」要达成什么效果，再列人、物、地点、方式和标准。",
                    f"别急着写流程。先问：为什么做、谁来做、做到什么程度算好？{subject} 是核心。",
                    "明确目的先行：先说清目标和效果，再列筹备重点（调研、方案、人员、物资、宣传）。",
                ),
                "during": (
                    f"执行中抓 2-3 个关键环节，别流水账。围绕「{topic}」说清每个环节怎么做。",
                    "挑最影响效果的环节展开，每个写清主体、动作、方式，体现条理和重点。",
                    "重点环节展开：关键节点+主体+动作+方式，做到有重点、有细节。",
                ),
                "after": (
                    f"结束后做复盘、反馈和长效，回到「{topic}」的目标是否达成。",
                    "收尾三件事：结果反馈、资料归档、形成机制；再想一句应急兜底。",
                    "收尾与长效：及时总结、公开反馈、完善制度，防止活动一阵风。",
                ),
            }
            if sub == "research":
                texts = dict(common)
                texts["before"] = (
                    f"这次调研围绕「{topic}」，先定清调研对象、指标和方式，别上来就发问卷。",
                    f"想清楚：向谁调研、问什么、怎么保证样本真实？{subject} 是主线。",
                    "调研准备：明确目的、对象、指标、方式、样本与分工，确保结果可用。",
                )
                texts["during"] = (
                    "调研中抓真实性：分层取样、线下走访与线上数据结合，防止只听好话。",
                    "按对象分层访谈，设计关键问题，记录一手情况，必要时交叉验证。",
                    "调研实施：分层分类、问卷访谈、数据比对、现场核实，保证材料真实充分。",
                )
            elif sub == "coordination":
                texts = dict(common)
                texts["during"] = (
                    f"面对「{topic}」的推进阻力，先听原因再分类处理，别简单命令。",
                    "分清是不了解、不配合还是客观困难，分别用解释、协调、帮扶去解。",
                    "分类协调：先沟通摸因，再针对性解决，全程留痕并及时上报。",
                )
            elif sub == "service":
                texts = dict(common)
                texts["before"] = (
                    f"建设「{topic}」前，先摸清服务对象的真实需求，再定点、定标准、定流程。",
                    "问自己：谁用、在哪用、怎么用、谁维护？别先建后想。",
                    "服务类筹备：需求摸底、点位布局、流程标准、人员物资、宣传告知。",
                )
            else:
                texts = common
        else:
            texts = {
                "steady": (
                    f"这是「{topic}」的突发情况，第一目标不是追责，而是稳住场面、保障安全。",
                    "先控现场、稳情绪、保安全，人是第一位的；别急着下结论。",
                    "先稳场面：第一时间到场、安抚情绪、疏散导流、保障安全，防止事态扩大。",
                ),
                "handle": (
                    f"核实后分几路处理：一路救急、一路查因、一路沟通，围绕「{topic}」给措施。",
                    "先核实再分类，分清轻重缓急；处置要有依据、有记录、有反馈。",
                    "核实分类处置：先了解真实情况，再按轻重缓急分类处理，同步沟通解释。",
                ),
                "after": (
                    f"善后三件事：反馈群众、复盘上报、建长效机制；围绕「{topic}」补齐制度漏洞，防止同类问题再发生。",
                    "回复当事人、总结上报、完善制度；必要时公开说明，避免次生舆情。",
                    "善后与防范：及时反馈结果、复盘根源、完善制度流程，防止再次发生。",
                ),
            }

        guide, hint, ref = texts[step_key]
        out.append({
            "id": f"{qid}::{i}::{version}",
            "question_id": qid,
            "step_no": i,
            "step_key": step_key,
            "step_title": STEP_TITLES[step_key],
            "topic_tags": tags,
            "guide_question": guide,
            "hint": hint,
            "reference": ref,
            "example_ids": pick_examples(tags, step_key, corpus),
            "source": f"workbuddy_batch:{sub}",
            "version": version,
            "generated_at": generated_at,
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", type=Path, default=Q_TSV)
    ap.add_argument("--corpus", type=Path, default=C_TSV)
    ap.add_argument("--new-cards", type=Path, default=NEW_CARDS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--version", default="v1")
    ap.add_argument("--limit", type=int, default=0, help="只生成前 N 题，用于验货")
    args = ap.parse_args()

    corpus: dict[str, dict[str, Any]] = {}
    for row in load_tsv(args.corpus, 4):
        cid, code, tags, content = row
        corpus[cid] = {"short_code": code, "tags": parse_tags(tags), "content": content}
    if args.new_cards.exists():
        for card in json.loads(args.new_cards.read_text(encoding="utf-8")):
            corpus[card["id"]] = {
                "short_code": card["short_code"],
                "tags": card["tags"],
                "content": card["content"],
            }

    questions = load_tsv(args.questions, 5)
    if args.limit:
        questions = questions[: args.limit]
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    records: list[dict[str, Any]] = []
    for row in questions:
        qid, theory, source, tags, title = row
        records.extend(build_prompt(
            {"id": qid, "theory_id": theory, "source": source, "tags": tags, "title": title},
            corpus,
            args.version,
            generated_at,
        ))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(records)} prompts for {len(questions)} questions -> {args.out}")


if __name__ == "__main__":
    main()
