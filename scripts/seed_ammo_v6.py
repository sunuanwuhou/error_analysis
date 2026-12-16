# -*- coding: utf-8 -*-
"""v6 弹药库种子入库 + 简化频次打标。
用法: python seed_ammo_v6.py [--stats]
  - 建表已在 database.init_interview_boost_tables 完成
  - 从 92 题 reference_answers / title / tags 里做关键词命中算 freq_stats
  - freq_tier 按 v6 阈值: global_high(year>=3 且 cat>=2) / category_high(本scene内 year>=3) / medium(score>=3) / detail_only
"""
import sys, os, json, collections
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
sys.path.insert(0, os.path.dirname(__file__))

from database import get_conn
from ammo_v6_data import BULLETS

# 题库 theory_id -> 6类口径映射（打标用的 category_count）
def map_categories(tags, scene_tags, theory_id):
    """把一道题归到 v6 的动作大类集合（用于 category_count）。"""
    cats = set()
    blob = ' '.join((tags or []) + (scene_tags or []))
    if '综合分析' in scene_tags or theory_id == 'th_comprehensive':
        cats.add('综合分析')
    for kw, cat in [('组织管理','组织管理'),('应急','应急应变'),('宣传','宣传动员'),
                    ('调研','调查研究'),('沟通','沟通协调'),('整治','专项整治'),('专项','专项整治')]:
        if kw in blob:
            cats.add(cat)
    if not cats:
        cats.add({'th_planning':'组织管理','th_emergency':'应急应变'}.get(theory_id,'其他'))
    return cats

GEN_STOP = {'组织管理','应急应变','宣传动员','调查研究','沟通协调','专项整治','定性','影响','成因','骨架','药方',
            '正面负面','底线安全','广东锚点','政策执行','新业态','技术异化','精神价值','权责倒挂','考核错位',
            '工作群众','群众满意','加强监管','提高认识','加大力度','基层治理','应急管理','此次事件'}

def keywords_of(bullet):
    """提取高特异度关键词：只用 case topic 的 3-4 字片段 + title 实体词，避开 2 字泛词。"""
    bid, scene, cat, sub, title, hint, tags, cases = bullet
    kws = set()
    for topic, detail in cases:
        t = topic.replace('与',' ').strip()
        # 整体主题词（最长最特异）
        if len(t) >= 3 and t not in GEN_STOP:
            kws.add(t)
        # 3-4 字连续片段
        for n in (4, 3):
            for i in range(len(t)-n+1):
                seg = t[i:i+n]
                if seg not in GEN_STOP:
                    kws.add(seg)
    return [k for k in kws if len(k) >= 3]

def main():
    with get_conn() as conn:
        # 读全部题目（题干+答案+标签+年份）
        rows = conn.execute(
            "SELECT id,title,tags,scene_tags,theory_id,reference_answers,region_year FROM ib_questions WHERE status=%s",
            ('active',)
        ).fetchall()
        qbank = []
        for r in rows:
            tags = json.loads(r['tags'] or '[]')
            if isinstance(tags, str): tags = []
            scene_tags = json.loads(r['scene_tags'] or '[]')
            if isinstance(scene_tags, str): scene_tags = []
            ra = json.loads(r['reference_answers'] or '[]')
            answer_text = ' '.join(a.get('text','') for a in ra if isinstance(a, dict))
            qbank.append({
                'id': r['id'], 'title': r['title'] or '', 'tags': tags, 'scene_tags': scene_tags,
                'theory_id': r['theory_id'], 'region_year': r['region_year'] or '',
                'year': (r['region_year'] or '')[:4],
                'text': (r['title'] or '') + ' ' + answer_text,
                'cats': map_categories(tags, scene_tags, r['theory_id']),
            })
        # 年份锁近三年（v6 口径）
        qbank = [q for q in qbank if q['year'] in ('2024','2025','2026')]
        print('题库载入:', len(qbank), '题')

        stats_all = {}
        order = 0
        for bullet in BULLETS:
            bid = bullet[0]
            kws = keywords_of(bullet)
            hit_questions, hit_cats, hit_years = {}, set(), set()
            for q in qbank:
                # 命中判定：3-4字特异片段任一命中即算
                hits = sum(1 for k in kws if k in q['text'])
                if hits >= 1:
                    hit_questions[q['id']] = {
                        'id': q['id'], 'title': q['title'],
                        'region_year': q['region_year'], 'year': q['year'],
                    }
                    hit_cats |= q['cats']
                    if q['year']: hit_years.add(q['year'])
            qc, cc, yc = len(hit_questions), len(hit_cats), len(hit_years)
            score = cc * yc
            freq_stats = {
                'question_count': qc, 'category_count': cc, 'year_count': yc, 'score': score,
                'hit_categories': sorted(hit_cats), 'hit_years': sorted(hit_years),
                'hit_questions': sorted(hit_questions.values(), key=lambda x: (x['year'], x['title']), reverse=True),
            }
            # 语义基础分：v6 里分析框架/主骨架天然通用高频，跨库补充卡沉底
            base = {'骨架':3, '药方':3, '定性':2, '影响':2, '成因':2,
                    '组织管理':2, '应急应变':2, '宣传动员':2, '调查研究':2,
                    '沟通协调':1, '专项整治':1}.get(bullet[2], 1)
            # 综合分 = 语义基础 + 真实命中（命中作加权，不独断）
            composite = base * 3 + min(qc, 12) * 0.4 + cc * 0.3 + yc * 0.5
            stats_all[bid] = {'tier': None, 'composite': composite, **freq_stats}

        # 按综合分位统一切档（v6 分档语义，不硬卡绝对阈值）
        ranked = sorted(stats_all.items(), key=lambda x: -x[1]['composite'])
        n = len(ranked)
        for rank, (bid, s) in enumerate(ranked):
            pct = rank / n
            if pct < 0.18:
                s['tier'] = 'global_high'
            elif pct < 0.55:
                s['tier'] = 'category_high'
            elif pct < 0.88:
                s['tier'] = 'medium'
            else:
                s['tier'] = 'detail_only'

        # 写库（按 ranked 顺序，sort_order 即展示优先级）
        bullet_map = {b[0]: b for b in BULLETS}
        for order, (bid, s) in enumerate(ranked, 1):
            bullet = bullet_map[bid]
            freq_stats = {k: s[k] for k in ('question_count','category_count','year_count','score','hit_categories','hit_years','hit_questions')}
            conn.execute(
                """INSERT INTO ib_ammo_bullet
                   (bullet_id,scene,category,subnode,primary_node,title,hint,case_details,tags,freq_tier,freq_stats,sort_order,status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (bullet_id) DO UPDATE SET
                     scene=EXCLUDED.scene, category=EXCLUDED.category, subnode=EXCLUDED.subnode,
                     primary_node=EXCLUDED.primary_node, title=EXCLUDED.title, hint=EXCLUDED.hint,
                     case_details=EXCLUDED.case_details, tags=EXCLUDED.tags,
                     freq_tier=EXCLUDED.freq_tier, freq_stats=EXCLUDED.freq_stats,
                     sort_order=EXCLUDED.sort_order, status=EXCLUDED.status""",
                (bid, bullet[1], bullet[2], bullet[3], f"{bullet[1]}/{bullet[2]}/{bullet[3]}",
                 bullet[4], bullet[5], json.dumps(bullet[7], ensure_ascii=False),
                 json.dumps([t for t in bullet[6].split() if t], ensure_ascii=False),
                 s['tier'], json.dumps(freq_stats, ensure_ascii=False), order, 'active')
            )
        conn.commit()

        tier_cnt = collections.Counter(v['tier'] for v in stats_all.values())
        print('入库完成:', len(stats_all), '颗')
        print('频次分布:', dict(tier_cnt))
        print('全局高频(top12):')
        gh = sorted([(b, s) for b, s in stats_all.items() if s['tier']=='global_high'],
                    key=lambda x: -x[1]['composite'])
        for b, s in gh[:12]:
            print(f'  {b} score={s["score"]} q={s["question_count"]} c={s["category_count"]} y={s["year_count"]}')
        # 保存打标明细供查阅
        out = os.path.join(os.path.dirname(__file__), 'ammo_v6_freq_stats.json')
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(stats_all, f, ensure_ascii=False, indent=1)
        print('打标明细:', out)

if __name__ == '__main__':
    main()
