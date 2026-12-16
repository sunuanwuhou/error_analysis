#!/usr/bin/env python3
"""生成每题每步的「示范答案」——可与引导逐字对照的完整口述稿。

设计目标：
- 由 WorkBuddy 批处理生成，生成规则写在这里，后续可改规则重跑（支持版本）；
- 复用 gen_ib_coaching_prompts 的话题词典/子类识别/素材配对，保证引导与答案同一口径；
- 示范答案第一人称、可直接在考场口述，每步对应引导，每段引用真实论证素材；
- 不调用运行时 AI，不编造硬数据，所有例子来自 ib_corpus 已入库卡片。

用法：
  python scripts/gen_ib_coaching_model_answers.py
  python scripts/gen_ib_coaching_model_answers.py --version v2 --out data/interview/coaching_model_answers_v2.jsonl
  python scripts/gen_ib_coaching_model_answers.py --limit 3 --out data/interview/model_preview.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from gen_ib_coaching_prompts import (
    load_tsv, parse_tags, derive_tags, topic_phrase, short_subject,
    subclass, pick_examples, STEP_KEYS, STEP_TITLES, Q_TSV, C_TSV,
    NEW_CARDS,
)

ROOT = Path(__file__).resolve().parents[1]
SPEAK = ROOT / "data" / "interview" / "corpus_speak_v1.json"
DEFAULT_OUT = ROOT / "data" / "interview" / "coaching_model_answers_v1.jsonl"

# 三道样板题：手写示范答案，全量生成时优先采用
MANUAL: dict[str, list[str]] = {
    "3bba383703ea49c0bc8f34120b2b3bdf": [
        "各位考官，我认为技术进步和就业不是非此即彼的对立，而是辩证统一、可以统筹兼顾的。一方面，技术进步会催生新产业新职业，比如惠州举全市之力打造人工智能与机器人产业，规上企业已超270家，带来大量新就业空间；另一方面，重复性、标准化的岗位确实受到冲击，部分劳动者面临技能错配。所以我的态度很明确：技术要拥抱，但就业这个民生之本更要放在心上，关键是把转型引导好、把底线兜住。",
        "具体来看，机遇这边，技术进步推动产业升级、催生新职业，像东莞散裂中子源这样的重大平台，带动专利申请量增长20%，说明技术能撬动整条产业链。风险这边，主要是岗位替代和技能错配——规律性强的岗位被自动化取代，新岗位又要求新技能，中间有一道坎。广东的应对是有基础的：我们有完整制造业门类，也在布局人工智能产业，佛山「数字贷」已扶持上千家制造企业上云用数，就是用技术升级带动就业升级，把人一起带上。",
        "怎么统筹？我想从三个主体说。政府做好转岗培训和就业服务，深圳根治欠薪预警系统去年为农民工追回工资超5亿元，就是用数字手段守住权益底线；企业扩大新岗位、履行社会责任，为受影响员工提供转岗通道；个人树立终身学习意识，主动提升数字技能。同时用社会保障兜底，比如为新就业群体建骑手休息站，解决充电、休息这些急难愁盼。说到底，技术向善、就业为本，让红利惠及更多人，才是我们追求的结果。",
    ],
    "5cd16437571a490088ac4ba077310638": [
        "这次调研目的是摸清全市非遗工坊的家底和痛点，为后续扶持政策提供依据。我会重点明确三件事：一是调研对象，既覆盖工坊经营者、传承人，也包括游客、从业者等不同视角；二是调研指标，围绕经营状况、传承困境、市场销路、政策需求来设计；三是调研方式，综合实地走访、问卷和座谈。只有对象全、指标准、方式活，调研结果才用得上。",
        "调研最怕「只听好话、只看门面」，实施中要抓真实性。第一，分层取样，按工坊规模和品类分层，避免只调研几家明星工坊；第二，线下走访和线上数据结合，既实地看生产销售，也收集电商平台真实经营数据，交叉验证；第三，设计关键问题，比如传承人年龄结构、订单来源、成本压力，记录一手情况。像「非遗加文旅、非遗加科技」这样的活化做法，也要重点了解它可参与、可体验的成效到底如何。",
        "调研结束后我重点做三件事：一是汇总分析，把工坊的共性难题和个性诉求梳理清楚，形成有数据有案例的报告；二是及时反馈，向工坊和相关部门通报结论，让情况透明；三是建立长效，把调研成果转化为扶持举措，推动「非遗加文旅、非遗加科技」落地，让非遗可参与、可触及、可体验、可带走，真正把调研价值落到传承与创新上。",
    ],
    "014f535deead4fbba969b02773489c71": [
        "遇到这个情况，我的第一反应不是急着追责或下命令，而是先稳住场面。我会第一时间到村里，和村民面对面沟通，安抚情绪，把撤植物的真实想法听清楚——是位置问题、空间问题还是管护问题。同时说明美丽庭院建设的初衷是改善人居环境、给村民带来实惠，不是做给上面看的形象工程，争取理解配合，避免矛盾激化。",
        "核实情况后，我会分类施策。对反映「不在村口没人看」的，说明引导和展示不到位，可结合乡村旅游线路优化布局，让庭院真正有客流；对「庭院太小影响生活」的，尊重实际，调整植物品种和摆放，因地制宜不搞一刀切；对「没时间打理」的，组织管护互助队，或选用易养护的本地绿植。整个过程中倾听群众意见，把「要我美」变成「我要美」，这才是乡村振兴该有的样子。",
        "事后做好三件事：一是反馈，把处理结果向村民公开，感谢意见、接受监督；二是复盘上报，把来龙去脉和处置经验形成材料，也给自己提个醒；三是建长效，美丽庭院不能一阵风，要建立后续管护和群众参与机制，定期走访、动态优化。就像绿美广东建设强调的，这是补齐生态短板、提升民生福祉的长远之策，只有让群众真正受益、愿意参与，庭院才能一直美下去。",
    ],
}

# 子类口吻：每步的开头句（按子类区分，避免千篇一律）
OPENERS: dict[str, list[str]] = {
    "relation": [
        "各位考官，我认为这件事不能只看一面，得辩证地看。就「{t}」来说，",
        "那两面各是什么？我拆开来讲。",
        "关键是怎么统筹。我想从几个主体说。",
    ],
    "phenomenon": [
        "各位考官，看到「{t}」这个现象，我的态度是既看到积极面，也看到需要引导的地方。",
        "为什么会出现这个现象？我从几个角度分析。",
        "怎么让它长得更好？我想提几条建议。",
    ],
    "quote": [
        "各位考官，这句话讲的是「{t}」。我的理解是，它强调的是{subject}，我认同这个判断。",
        "为什么说它重要？我从几个层面谈。",
        "落到行动上，我认为要做好几件事。",
    ],
    "activity": [
        "各位考官，如果由我来负责，我会把重点放在几个关键环节，先说事前。",
        "事中执行是最见功夫的，我会抓好几件事。",
        "活动结束不等于工作结束，收尾我要做扎实。",
    ],
    "research": [
        "这次调研我想先把目的和口径定清楚，围绕「{t}」展开。",
        "调研最怕走马观花，实施中我会重点抓真实性。",
        "调研结束后，我会把成果用起来，而不是一报了之。",
    ],
    "coordination": [
        "各位考官，面对「{t}」这个任务，我会先讲清目标、摸清情况再动手。",
        "推进中遇到阻力是常态，我会分类去解，不简单下命令。",
        "事情办完之后，我会做好反馈和机制建设。",
    ],
    "service": [
        "各位考官，服务类工作，我先想清楚谁用、在哪用、怎么用，围绕「{t}」定方案。",
        "落地阶段，我会抓住几个直接影响群众体验的环节。",
        "建起来更要管长远，收尾我会做三件事。",
    ],
    "public": [
        "各位考官，遇到这种情况，第一目标不是追责，而是稳住场面、保障安全。我会第一时间到场，围绕「{t}」先控场。",
        "场面稳住后，我会先核实再分类处置，围绕「{t}」给出办法。",
        "事情平息后，我会做好反馈、复盘和长效，防止同类问题再发生。",
    ],
    "system": [
        "各位考官，系统出问题，群众最急。我会先安抚、给替代办法，再围绕「{t}」查原因。",
        "技术故障要和技术手段结合解决，我会分几路推进。",
        "修好之后，我会补上监测和预案，避免再出岔子。",
    ],
    "safety": [
        "各位考官，安全隐患人命关天，我会先把人撤到安全地带、设好警戒，围绕「{t}」先控风险。",
        "控住现场后，我会请专业力量介入，分类把隐患查清、处置到位。",
        "险情排除后，我会复盘根源、上报情况、健全巡查机制。",
    ],
    "dispute": [
        "各位考官，群众有分歧，先听比先说重要。我会围绕「{t}」把各方想法摸清楚。",
        "摸清情况后，我会分类施策，能解决的当场解决，有难度的说明路径。",
        "矛盾化解后，我会做好公开反馈和长效，把群众意见变成改进动力。",
    ],
}

# 各子类第二步骨架（纯分析，不嵌素材；素材另以独立举例句附上）
MIDDLE: dict[str, str] = {
    "relation": "一方面它能带来新动能、新空间，另一方面也会伴随失衡的风险，比如资源集中、群体分化，所以不能只报喜不报忧。",
    "phenomenon": "它反映的是群众真实需求的变化，供给在跟着需求走；但也容易伴随同质化、一阵风的风险，需要理性引导。",
    "quote": "对个人来说，这关乎获得感；对社会来说，关系到公平协同；对国家尤其是广东，更是明确的发展方向。",
    "activity": "第一，方案要细，把流程、分工、应急预案定到位，别临场抓瞎；第二，安全要紧，人流疏导、设施检查一个不能少；第三，体验要实，让群众真正参与进来，同时安排专人盯现场、及时补位。",
    "research": "第一，分层取样，按对象类型、区域分布拉开样本，避免只听好话；第二，方式结合，线下走访和线上数据相互印证；第三，问题要实，把关键指标问清楚，记录一手情况，必要时回头核。",
    "coordination": "第一，先沟通摸因，把「不了解、不配合、有困难」分开看；第二，分类解决，能办的马上办，有难度的说清路径；第三，全程留痕、及时上报，必要时请相关部门协同。",
    "service": "第一，点位布局要便民，把服务送到群众身边；第二，流程要简，能线上办的绝不让人跑第二趟；第三，体验要跟进，设置反馈渠道，发现问题马上改。",
    "public": "一路救急，先解决群众最急的诉求；一路查因，把来龙去脉弄清楚；一路沟通，及时通报进展、回应关切。处置中要有依据、有记录、有反馈，把工作做在明处，群众才放心。",
    "system": "一路安抚群众、提供替代渠道，别让人白跑；一路联系技术方排查故障，给出明确恢复时间；同时对已产生的数据差错逐一核对、主动更正，用技术手段把问题彻底解决。",
    "safety": "第一时间请专业部门到场，请他们判断风险等级、给出处置方案，我不擅自动手；同步设置警戒和提示、疏导周边群众，早发现早处置才能把风险压下去。",
    "dispute": "对合理的诉求当场回应、能办就办；对有误解的耐心讲清政策；对确有困难的，协调资源帮扶。过程中把群众意见记下来，改完还要回头告诉群众。",
}

CLOSING: dict[str, str] = {
    "relation": "说到底，「{t}」两面都要顾，既不因噎废食，也不放任自流，统筹推进才是正解。",
    "phenomenon": "说到底，对「{t}」这样的新现象，既要包容鼓励，也要规范引导，让它行稳致远。",
    "quote": "说到底，「{t}」不是一句口号，要落到一件件实事上，群众有获得感才算真正兑现。",
    "activity": "我相信，把每个环节做扎实，「{t}」这场活动一定能办得有序、有味、有实效。",
    "research": "这样形成的报告有数据、有案例、有对策，才能真正服务「{t}」的决策。",
    "coordination": "把工作做细、把沟通做透，「{t}」这件事就能赢得群众的理解和支持。",
    "service": "说到底，{t}的落脚点是群众满意，把服务做细做实，群众才会真的说好。",
    "public": "群众的事无小事，把「{t}」处理到位、把人心稳住，才是最重要的。",
    "system": " digitalplaceholder",
    "safety": "安全这条底线守住了，「{t}」才谈得上发展，我会把每一项措施落到实处。",
    "dispute": "说到底，把群众放在心上，「{t}」的分歧就能化成共识，基层也更有凝聚力。",
}
CLOSING["system"] = "系统稳则民心稳，把「{t}」修好、把机制补上，服务才不会掉链子。"


def speak_of(cid: str, speak: dict[str, str], corpus: dict[str, dict[str, Any]]) -> str:
    """把素材转成一句可直接口述的话。"""
    if cid in speak:
        return speak[cid]
    c = corpus.get(cid)
    if c:
        return c["content"]
    return "广东的成熟做法"


def build_answer(q: dict[str, str], sub: str, topic: str, subject: str,
                 eids: list[str], speak: dict[str, str], corpus: dict[str, dict[str, Any]],
                 step_key: str, tags: list[str]) -> str:
    # 只保留与题目主话题真正相关的素材，避免应急题串到电商、非遗
    def related_examples() -> list[str]:
        # 应急/安全类：只用安全、公共安全类素材，宁缺毋滥
        if sub in ("public", "system", "safety", "dispute"):
            allowed = {"安全生产", "公共安全", "数字政府", "基层治理"}
            good = [cid for cid in eids if set(corpus.get(cid, {}).get("tags", [])) & allowed]
            return good[:1]
        # 其他类：素材标签须与题目标签有交集，且优先主题标签
        tagset = set(tags)
        good = []
        for cid in eids:
            ctags = set(corpus.get(cid, {}).get("tags", []))
            if tagset & ctags:
                good.append(cid)
        return good

    rel = related_examples()
    e1 = speak_of(rel[0], speak, corpus) if rel else ""
    e2 = speak_of(rel[1], speak, corpus) if len(rel) > 1 else e1
    ex_clause = f"比如，{e1}。" if e1 else ""

    op = OPENERS[sub][STEP_KEYS[q["theory_id"]].index(step_key)]
    op = op.replace("{t}", topic).replace("{subject}", subject)

    if step_key in ("what", "before", "steady"):
        if sub in ("activity", "research", "coordination", "service"):
            body = f"我会明确三件事：一是目标，围绕「{topic}」要达成什么效果；二是对象和内容，把该覆盖的都覆盖到；三是方式和分工，谁来做、怎么做、做到什么程度算好，先想清楚再动手。"
        elif sub in ("public", "system", "safety", "dispute"):
            body = f"到场后先把人稳住、把情况摸清，围绕「{topic}」分清轻重缓急，防止小事拖大。同时表明态度：问题一定查清楚、给群众一个交代，先让场面冷静下来。"
        else:
            body = f"一方面它带来新动能、新空间，另一方面也会伴随风险和阵痛。我的态度很明确：两面都看到，关键是统筹兼顾、把人放在心上。"
        return op + body

    if step_key in ("why", "during", "handle"):
        return op + MIDDLE[sub] + ex_clause

    closing = CLOSING[sub].replace("{t}", topic)
    ex2_clause = f"{e2}这样的做法就值得借鉴。" if e2 else ""
    if sub in ("relation", "quote", "phenomenon"):
        body = "政府层面，完善制度和服务；企业和社会层面，主动履责、规范自律；个人层面，提升能力、主动适应。同时守住民生底线，别让一部分人独自承担代价。"
    elif sub in ("activity", "research", "coordination", "service"):
        body = "我会做好三件事：一是汇总复盘，把情况和数据梳理清楚，形成有用成果；二是及时反馈，向相关方通报、接受监督；三是建长效，把好做法固化成机制，防止一阵风。"
    else:
        body = "事后我会做好三件事：一是及时反馈，把处理结果公开、回应群众关切；二是复盘上报，把来龙去脉和经验教训写清楚；三是健全机制，把制度补上，防止反复。"
    return op + body + ex2_clause + closing


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", type=Path, default=Q_TSV)
    ap.add_argument("--corpus", type=Path, default=C_TSV)
    ap.add_argument("--speak", type=Path, default=SPEAK)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--version", default="v1")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    speak = json.loads(args.speak.read_text(encoding="utf-8"))
    corpus: dict[str, dict[str, Any]] = {}
    for row in load_tsv(args.corpus, 4):
        cid, code, tags, content = row
        corpus[cid] = {"short_code": code, "tags": parse_tags(tags), "content": content}
    if NEW_CARDS.exists():
        for card in json.loads(NEW_CARDS.read_text(encoding="utf-8")):
            corpus[card["id"]] = {"short_code": card["short_code"], "tags": card["tags"], "content": card["content"]}

    questions = load_tsv(args.questions, 5)
    if args.limit:
        questions = questions[: args.limit]
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    records: list[dict[str, Any]] = []
    manual_count = 0
    for qid, theory, source, tags, title in questions:
        q = {"id": qid, "theory_id": theory, "source": source, "tags": tags, "title": title}
        all_tags = derive_tags(title, parse_tags(tags))
        topic = topic_phrase(all_tags, title)
        subject = short_subject(title)
        sub = subclass(theory, title, all_tags)
        eids = pick_examples(all_tags, STEP_KEYS[theory][0], corpus)
        if not eids:
            eids = ["f15ed08f103648b5b48f10a6abbef89d"]
        steps = STEP_KEYS[theory]
        for i, step_key in enumerate(steps, start=1):
            if qid in MANUAL:
                answer = MANUAL[qid][i - 1]
                src = "workbuddy_manual"
                manual_count += 1
            else:
                answer = build_answer(q, sub, topic, subject, eids, speak, corpus, step_key, all_tags)
                src = f"workbuddy_batch:{sub}"
            records.append({
                "id": f"{qid}::{i}::{args.version}",
                "question_id": qid,
                "step_no": i,
                "step_title": STEP_TITLES[step_key],
                "model_answer": answer,
                "source": src,
                "version": args.version,
                "generated_at": generated_at,
            })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(records)} model answers for {len(questions)} questions -> {args.out} (manual steps={manual_count})")


if __name__ == "__main__":
    main()
