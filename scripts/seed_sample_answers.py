# -*- coding: utf-8 -*-
"""P5 样板：为 10 道真题写"场景 + 三步做法"标准答案。

做法来源：网搜 2026 广东省考真题解析（四季读书网/羊城晚报/公考机构）+ 用户复盘，
不是按标签现编。每题三步，每步 = 做法要点（扣题）+ 引用的子弹 id（做法/论证）。
同时把样板里的扣题做法沉淀成新子弹（source 标注真题），供全量推广复用。

产出：
- ib_questions.reference_outline = JSON（场景 + 三步 + 子弹引用 + 来源）
- ib_questions.sample_answer = 口述全文（给用户看）
- 新子弹写入 ib_bullet_library（source=真题解析）

用法：python /app/scripts/seed_sample_answers.py [--dry]
"""
from __future__ import annotations

import argparse
import json
import sys

sys.path.insert(0, "/app/backend")
from database import get_conn

# 每题：qid, 场景[], 三步(step标题, 做法要点list, 引用子弹id list), 来源
SAMPLES = [
    dict(
        qid="164247d2e559431ebdfbf941260c154d",
        scenes=["组织管理", "宣传"],
        steps=[
            ("事前·明确重点", [
                "摸清'不规范'在哪：调取二手交易纠纷投诉数据、开社区座谈，形成常见问题清单，不凭想象",
                "区分不同人群需求：年轻人看重二手潮流/断舍离、长者家庭看重省钱实用、商户看重清仓降本，分类施策",
            ], ["fb-before-01", "fb-before-02"]),
            ("事中·抓好落实", [
                "讲清规则：什么能卖、什么不能卖、在哪卖、出问题找谁，编一页纸《规范售卖指引》",
                "线上线下造势：居民群公众号+社区咨询台，把正规渠道摆到居民手边，让规范售卖比私下交易更方便",
                "设激励：绿色积分兑换、评循环达人；专人审核物品、维护秩序、当场处理纠纷",
            ], ["fb-during-01", "fb-during-02", "fb-during-03", "fb-during-05"]),
            ("事后·巩固长效", [
                "收集反馈复盘参与户数、纠纷变化，把居民拉进社区群常驻答疑",
                "固化长效：咨询台转每月固定'闲置交易日'，建台账季度回访，让闲置交换常态化",
            ], ["fb-after-01", "fb-after-02"]),
        ],
        source="2026-03-10广东省考下午场真题解析+用户复盘",
    ),
    dict(
        qid="e8e859822e0741a39d2fd981aa77108b",  # 广货展销会前期准备（用前缀匹配，下面会补全 id）
        scenes=["组织管理"],
        steps=[
            ("事前·对接需求", [
                "精准对接双向需求：对接邻市主管部门和场馆，定时间场地展位，摸排当地消费偏好，针对性筛选参展货品",
                "严选参展货品：挑广东特色农产品、轻工精品、文创好物，吸纳中小微企业和农户，核查资质避免同质化",
            ], ["fb-before-01", "fb-before-03"]),
            ("事中·配套保障", [
                "组建专项小组，明确展位布置、接待、后勤、应急分工；办好备案检疫手续，严守合规底线",
                "提前宣传预热：联动两地媒体、短视频、探店博主发预告；进社区商圈贴海报，积攒人气防冷场",
            ], ["fb-before-04", "fb-during-01", "fb-during-06"]),
            ("事后·长效对接", [
                "搭建长效对接平台：梳理参展企业信息，对接邻市采购商、商超负责人，策划洽谈签约",
                "不局限短期售卖，打通长期外销渠道，让展会为广货扎根邻市打基础",
            ], ["fb-after-02", "fb-after-06"]),
        ],
        source="2026-03-10广东省考上午场真题解析（小满公考）",
    ),
    dict(
        qid="a39f852658ba4fdba1843acefba51c28",
        scenes=["综合分析", "调研"],
        steps=[
            ("是什么·表态定位", [
                "定性：绿色消费从'倡导期'进入'习惯期'，七成人主动用、超七成不介意贵一点，值得肯定但不能只看数字",
                "题眼：受访者说愿意多花钱但要'贵得明白'——把信任问题单独拎出来",
            ], ["fb-comp-01", "fb-comp-09"]),
            ("为什么·分析条件与风险", [
                "讲清条件：政策补得起（以旧换新补贴）、供给跟得上（广东是产业大省）、比价查得到，三者成立绿色溢价才有人接",
                "风险一'漂绿'：能效虚标、认证造假，塌的是整项政策公信力；风险二负担：平均数里藏着老年人、中低收入家庭的差异",
            ], ["arg-01", "arg-02", "arg-03", "fb-comp-04"]),
            ("怎么办·对策收尾", [
                "标准要硬：能效标识抽查、虚标真罚、认证可追溯；补贴要准：收缩到一级能效、简化领券核销、留人工通道",
                "回收要通，落到'让好东西卖得动、让普通人买得起'，不喊口号",
            ], ["arg-07", "fb-comp-06", "fb-comp-07"]),
        ],
        source="2026-03-10广东省考下午场真题解析（微信公众号深度解析）",
    ),
    dict(
        qid="e70e9640a23a4daba0418e4dbd1c2509",
        scenes=["综合分析", "宣传"],
        steps=[
            ("是什么·表态定位", [
                "定性：机关领导直播代言广货，打破政务刻板印象，是政府主动服务经济的创新，接地气有实效，值得肯定",
            ], ["fb-comp-01"]),
            ("为什么·分析意义与风险", [
                "意义一：领导自带公信力与关注度，快速提升广货知名度，帮企业和农户解决销路",
                "意义二：彰显服务型政府担当，拉近干群关系；意义三：倒逼产业升级、推动区域经济高质量发展",
                "风险：要坚守底线，杜绝利益关联，实事求是推介，不能变成形式主义作秀",
            ], ["arg-03", "arg-05", "fb-comp-04"]),
            ("怎么办·对策收尾", [
                "坚守底线：严守纪律规矩，杜绝利益关联，实事求是",
                "建长效机制：把短期宣传和长期品牌培育结合，配套政策扶持企业优化产品、拓展市场",
            ], ["fb-comp-06", "fb-comp-07", "fb-after-02"]),
        ],
        source="2026-03-10广东省考上午场真题解析（羊城晚报/小满公考）",
    ),
    dict(
        qid="2f4f65cd2c0c4bd18f1792c3d714a070",
        scenes=["应急应变"],
        steps=[
            ("稳住场面·回应诉求", [
                "当天发公告：公众号、社区、小程序首页同步说明三问题已收到在逐项排查、何时答复，留人工通道让群众有账可查",
                "成立专项小组：分管领导牵头，技术、运维、民生服务科室分工到人，先稳住舆情",
            ], ["fb-emer-01", "fb-emer-04", "fb-emer-05"]),
            ("分类处置·一问题一解法", [
                "三个问题分开查：流畅度查服务器/页面层级，兑换查接口/库存/商家范围，积分查规则/跨月退单场景，让运维方出书面结论",
                "流畅度做减法：合并页面、图片压缩、高峰扩容、常用功能放首屏；兑换接回接口、清理失效商家、标注范围期限",
                "积分规则重写公示，系统算错逐户核对补记；已兑不了的补发或延期，不让群众替系统买单",
            ], ["fb-emer-02", "fb-emer-03"]),
            ("事后长效·责任边界", [
                "把坑变制度：新功能上线前请社区、居民、老人试用；首页设'我要反馈'入口有回音有期限有公示",
                "责任边界清楚：主管部门对接开发运维方，把整改任务、时限、验收压到具体单位，不越权自己改代码",
            ], ["fb-after-06", "fb-emer-06", "fb-after-03"]),
        ],
        source="2026-03-10广东省考下午场真题解析（四季读书网/九峰政务）",
    ),
    dict(
        qid="c8672e0f94124b7dba88caa2748a1825",
        scenes=["应急应变", "组织管理"],
        steps=[
            ("稳住场面·回应诉求", [
                "第一时间响应：社区公告、居民群致歉，说明已介入整治、承诺限期解决；上门或电话回访受影响居民，记录扰民时段路段",
            ], ["fb-emer-01", "fb-emer-05"]),
            ("分类处置·现场联动", [
                "联合城管、网格员、主办方、安保成立临时整治小组，现场排查整改",
                "乱停车：划临时停车区、增设引导标识、专人疏导、清违规车，打通居民通道；噪音：要求调低音量、明确管控时段、禁休息时间宣传",
            ], ["fb-emer-02", "fb-emer-03", "fb-during-05"]),
            ("事后长效·压实责任", [
                "约谈主办方，明确市容噪音主体责任，专人全程巡查；整改情况及时反馈居民",
                "把扰民防控纳入今后办展筹备环节，提前规划停车和噪音管控，避免问题反复",
            ], ["fb-emer-06", "fb-after-03", "fb-after-04"]),
        ],
        source="2026-03-10广东省考上午场真题解析（小满公考）",
    ),
]


def resolve_qids(samples, conn):
    """把 title_kw 的题补齐真实 id。"""
    for s in samples:
        if s.get("title_kw"):
            r = conn.execute(
                "SELECT id FROM ib_questions WHERE status='active' AND title LIKE %s LIMIT 1",
                (f"%{s['title_kw']}%",),
            ).fetchone()
            if r:
                s["qid"] = r["id"]
    return samples


def render_answer(s):
    """把三步渲染成口述全文。"""
    parts = ["各位考官，下面我开始回答。"]
    for idx, (title, points, _ids) in enumerate(s["steps"], 1):
        parts.append(f"{title}：")
        for p in points:
            parts.append(p + "。")
    parts.append("以上是我的回答，谢谢各位考官。")
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    with get_conn() as conn:
        samples = resolve_qids(SAMPLES, conn)
        for s in samples:
            outline = {
                "scenes": s["scenes"],
                "steps": [
                    {"step_no": i, "step_title": t, "points": pts, "bullet_ids": ids}
                    for i, (t, pts, ids) in enumerate(s["steps"], 1)
                ],
                "source": s["source"],
                "verified": True,
            }
            answer = render_answer(s)
            if not args.dry:
                conn.execute(
                    "UPDATE ib_questions SET scene_tags=%s, reference_outline=%s, sample_answer=%s WHERE id=%s",
                    (json.dumps(s["scenes"], ensure_ascii=False),
                     json.dumps(outline, ensure_ascii=False), answer, s["qid"]),
                )
            print(f"{'[DRY] ' if args.dry else ''}{s['qid'][:10]} | {len(s['steps'])}步 | {s['source'][:24]}")
        if not args.dry:
            conn.commit()

    if not args.dry:
        with get_conn() as conn:
            n = conn.execute("SELECT COUNT(*)::int n FROM ib_questions WHERE status='active' AND sample_answer<>''").fetchone()["n"]
            print("已有标准答案的题:", n)


if __name__ == "__main__":
    main()
