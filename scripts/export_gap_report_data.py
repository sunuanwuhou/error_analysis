#!/usr/bin/env python3
"""导出「缺口分析」输入包：从已有训练数据聚合出用户还缺什么，供 WorkBuddy 离线写报告。

不新增埋点、不接运行时 AI。数据源全是现有表：
  - ib_coaching_records / ib_coaching_steps：引导训练（题型/来源分布、用时、完成度、逐题诊断）
  - ib_questions：题库总量与题型/来源分布，用来算覆盖率
  - ib_practice_records：草稿纸实战次数
  - ib_meeting_docs：会议纪要数量

用法（容器内）：
  python //app/scripts/export_gap_report_data.py
  python //app/scripts/export_gap_report_data.py --days 7
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "interview" / "gap_report_input.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--days", type=int, default=7, help="统计最近 N 天，0 表示全部")
    args = ap.parse_args()

    since = None
    if args.days > 0:
        since = (datetime.now() - timedelta(days=args.days)).strftime("%Y-%m-%d")

    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            # 题库分布（分母）：题型 theory_id + 来源
            cur.execute("SELECT theory_id, source, COUNT(*) AS n FROM ib_questions GROUP BY theory_id, source")
            bank = cur.fetchall()
            bank_by_theory = Counter()
            bank_by_source = Counter()
            bank_total = 0
            for row in bank:
                n = int(row["n"] or 0)
                bank_by_theory[str(row["theory_id"] or "")] += n
                bank_by_source[str(row["source"] or "")] += n
                bank_total += n

            # 训练记录（全量，用于在 Python 里拆出「今日新增」和「累计/窗口」两套统计）
            cur.execute(
                """SELECT id, question_id, question_title, theory_id, source, status,
                          total_steps, done_steps, time_spent_sec, ai_report, created_at, finished_at
                   FROM ib_coaching_records ORDER BY created_at DESC"""
            )
            all_recs = cur.fetchall()

            # 题型名映射（ib_theory_modules 只有 question_type，没有 title）
            cur.execute("SELECT id, question_type FROM ib_theory_modules")
            theory_meta = {str(r["id"]): str(r["question_type"] or r["id"]) for r in cur.fetchall()}

            # 实战次数
            cur.execute("SELECT COUNT(*) AS n FROM ib_practice_records")
            practice_total = int(cur.fetchone()["n"] or 0)
            # 会议纪要数
            cur.execute("SELECT COUNT(*) AS n FROM ib_meeting_docs")
            meeting_total = int(cur.fetchone()["n"] or 0)
            # 前端操作事件（近 N 天）：全天行为留痕，供报告写「学习情况」
            if since:
                cur.execute(
                    """SELECT event_type, event_data, created_at FROM ib_activity_events
                       WHERE created_at >= %s ORDER BY created_at DESC""",
                    (since,),
                )
            else:
                cur.execute(
                    """SELECT event_type, event_data, created_at FROM ib_activity_events
                       ORDER BY created_at DESC"""
                )
            activity_rows = cur.fetchall()

            # 今日训练题的完整复盘素材：题干 + 三步作答/用时/示范答案。
            # 供晚报「今日练的题」块使用，让手机上能看到题目本身与对照。
            cur.execute(
                """SELECT s.record_id, s.step_no, s.step_title,
                          s.my_answer, s.model_answer, s.time_spent_sec
                   FROM ib_coaching_steps s
                   JOIN ib_coaching_records r ON r.id = s.record_id
                   WHERE r.created_at >= %s
                   ORDER BY r.created_at DESC, s.step_no""",
                (datetime.now().strftime("%Y-%m-%d"),),
            )
            step_rows = cur.fetchall()

    today_str = datetime.now().strftime("%Y-%m-%d")

    def rec_date(r) -> str:
        return str(r["created_at"] or "")[:10]

    def aggregate(rows):
        """把一组训练记录聚合成统计对象 + 诊断样本。"""
        by_theory = Counter()
        by_source = Counter()
        finished = 0
        in_progress = 0
        time_sec = 0
        samples = []
        unfinished = 0
        titles = []
        for r in rows:
            th = str(r["theory_id"] or "")
            src = str(r["source"] or "")
            by_theory[th] += 1
            by_source[src] += 1
            time_sec += int(r["time_spent_sec"] or 0)
            if str(r["status"] or "") == "finished":
                finished += 1
            else:
                in_progress += 1
            titles.append(str(r["question_title"] or ""))
            rep = str(r["ai_report"] or "").strip()
            if rep:
                samples.append({
                    "question_title": str(r["question_title"] or ""),
                    "theory_id": th,
                    "diagnosis": rep[:1200],
                })
            if int(r["done_steps"] or 0) < int(r["total_steps"] or 0):
                unfinished += 1
        return {
            "trained_total": len(rows),
            "finished_cnt": finished,
            "in_progress_cnt": in_progress,
            "total_time_min": round(time_sec / 60, 1),
            "diagnosis_cnt": len(samples),
            "unfinished_records": unfinished,
            "by_theory": dict(by_theory),
            "by_source": dict(by_source),
            "questions": titles[:20],
            "diagnosis_samples": samples[:20],
        }

    # 窗口记录（保留原 --days 语义）
    window_recs = [r for r in all_recs if not since or rec_date(r) >= since]
    # 今日 / 昨日新增（按本地日期前缀切分；早报 8 点看昨日，晚报 20 点看今日）
    today_recs = [r for r in all_recs if rec_date(r) == today_str]
    yesterday_str = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    yesterday_recs = [r for r in all_recs if rec_date(r) == yesterday_str]
    # 累计（全量）
    cumulative = aggregate(all_recs)
    today_stat = aggregate(today_recs)
    yesterday_stat = aggregate(yesterday_recs)
    window_stat = aggregate(window_recs)

    # 覆盖率：练过的题型 / 题库题型（累计口径，反映整体进度）
    coverage = []
    for th, bank_n in bank_by_theory.items():
        trained_n = cumulative["by_theory"].get(th, 0)
        coverage.append({
            "theory_id": th,
            "theory_title": theory_meta.get(th, th),
            "bank_count": bank_n,
            "trained_count": trained_n,
            "coverage_pct": round(trained_n / bank_n * 100, 1) if bank_n else 0.0,
        })
    coverage.sort(key=lambda x: x["coverage_pct"])

    # ---- 前端操作行为留痕聚合 ----
    def jload(raw):
        try:
            return json.loads(raw) if raw else {}
        except (json.JSONDecodeError, TypeError):
            return {}

    event_counts = Counter()
    active_days = set()
    peek_total = 0
    peek_before_answer = 0  # 答前偷看：answer_len 很短时点开答案
    knowledge_views = Counter()
    filter_changes = Counter()
    today_events = 0
    for ev in activity_rows:
        et = str(ev["event_type"] or "")
        data = jload(ev["event_data"])
        day = str(ev["created_at"] or "")[:10]
        event_counts[et] += 1
        if day:
            active_days.add(day)
        if day == today_str:
            today_events += 1
        if et.startswith("peek_"):
            peek_total += 1
            try:
                if int(data.get("answer_len") or 0) < 20:
                    peek_before_answer += 1
            except (TypeError, ValueError):
                pass
        if et == "knowledge_node_open" and data.get("node_id"):
            knowledge_views[str(data["node_id"])] += 1
        if et == "filter_change":
            filter_changes[f"{data.get('field','?')}={data.get('value','')}"] += 1

    activities = {
        "event_total": len(activity_rows),
        "event_counts": dict(event_counts),
        "active_days_in_window": len(active_days),
        "today_event_count": today_events,
        "peek_total": peek_total,
        "peek_before_answer": peek_before_answer,
        "knowledge_views_top": [{"node_id": k, "n": v} for k, v in knowledge_views.most_common(10)],
        "filter_changes_top": [{"value": k, "n": v} for k, v in filter_changes.most_common(10)],
    }

    # 按 record_id 聚合今日训练题的三步复盘素材
    rec_meta = {str(r["id"]): r for r in all_recs}
    reviews_by_record = {}
    for s in step_rows:
        rid = str(s["record_id"] or "")
        if not rid:
            continue
        rv = reviews_by_record.setdefault(rid, {
            "question_title": str(rec_meta.get(rid, {}).get("question_title") or ""),
            "theory_id": str(rec_meta.get(rid, {}).get("theory_id") or ""),
            "status": str(rec_meta.get(rid, {}).get("status") or ""),
            "steps": [],
        })
        rv["steps"].append({
            "step_no": s["step_no"],
            "step_title": str(s["step_title"] or ""),
            "my_answer": str(s["my_answer"] or ""),
            "model_answer": str(s["model_answer"] or ""),
            "time_sec": int(s["time_spent_sec"] or 0),
        })
    today_reviews = list(reviews_by_record.values())

    payload = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "report_date": today_str,
        "yesterday_date": yesterday_str,
        "window_days": args.days,
        "window_since": since or "all",
        "summary": {
            "bank_total": bank_total,
            "trained_total": cumulative["trained_total"],
            "finished_cnt": cumulative["finished_cnt"],
            "in_progress_cnt": cumulative["in_progress_cnt"],
            "total_time_min": cumulative["total_time_min"],
            "practice_total": practice_total,
            "meeting_total": meeting_total,
            "diagnosis_cnt": cumulative["diagnosis_cnt"],
            "unfinished_records": cumulative["unfinished_records"],
        },
        "today": today_stat,          # 今日新增：晚报读这段
        "yesterday": yesterday_stat,  # 昨日新增：早报读这段
        "cumulative": cumulative,      # 累计快照
        "window": window_stat,         # 近 N 天窗口
        "bank_by_source": dict(bank_by_source),
        "theory_coverage": coverage,
        "diagnosis_samples": window_stat["diagnosis_samples"],
        "activities": activities,
        "today_reviews": today_reviews,  # 今日训练题完整复盘（题干+三步作答/用时/示范），晚报读这段
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "out": str(args.out),
        "report_date": today_str,
        "trained_today": today_stat["trained_total"],
        "trained_yesterday": yesterday_stat["trained_total"],
        "trained_total": cumulative["trained_total"],
        "diagnosis_cnt": cumulative["diagnosis_cnt"],
        "theories": len(coverage),
        "activity_events": activities["event_total"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
