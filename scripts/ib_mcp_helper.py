"""容器内 helper：供 MCP server 通过 docker exec 调用，直连 Postgres 读写 ib_ 表。
用法: python ib_mcp_helper.py <action> '<json-args>'
输出: 单行 JSON 到 stdout。
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import datetime, timezone

from backend.database import get_conn


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def uid() -> str:
    return uuid.uuid4().hex


def jloads(raw, default):
    try:
        return json.loads(raw) if raw else default
    except (json.JSONDecodeError, TypeError):
        return default


def get_system_context(args):
    """合法标签池 + 王牌案例代号，作为 AI 提炼/批改的严格边界。"""
    with get_conn() as conn:
        tags = [r["name"] for r in conn.execute("SELECT name FROM ib_tags ORDER BY name").fetchall()]
        aces = conn.execute(
            "SELECT short_code, category FROM ib_corpus WHERE is_verified=1 ORDER BY usage_count DESC LIMIT 12"
        ).fetchall()
    return {
        "legal_tags": tags,
        "ace_codes": [{"short_code": r["short_code"], "category": r["category"]} for r in aces],
        "rules": "提炼素材/批改时，tags 只能从 legal_tags 中选；不得自造标签。",
    }


def save_corpus_item(args):
    """写入素材。is_verified=0 进晨间暂存区，=1 正式入库。按 short_code 幂等。"""
    category = str(args.get("category", "gd_case")).strip()
    short_code = str(args.get("short_code", "")).strip()[:8]
    memory_hint = str(args.get("memory_hint", "")).strip()
    content = str(args.get("content", "")).strip()
    tags = args.get("tags", [])
    if isinstance(tags, str):
        tags = jloads(tags, [])
    is_verified = int(args.get("is_verified", 0))
    if not short_code or not content:
        return {"ok": False, "error": "short_code 与 content 不能为空"}
    with get_conn() as conn:
        exists = conn.execute("SELECT id FROM ib_corpus WHERE short_code=%s", (short_code,)).fetchone()
        if exists:
            return {"ok": True, "created": False, "id": exists["id"]}
        cid = uid()
        conn.execute(
            """INSERT INTO ib_corpus
               (id, category, short_code, memory_hint, content, tags, usage_count, is_verified, created_at)
               VALUES (%s,%s,%s,%s,%s,%s,0,%s,%s)""",
            (cid, category, short_code, memory_hint, content,
             json.dumps(tags, ensure_ascii=False), is_verified, now()),
        )
    return {"ok": True, "created": True, "id": cid}


def save_meeting_review(args):
    """会议纪要复盘结果写回。优先合并最近2小时 prepared 记录，否则新建。"""
    qtitle = str(args.get("question_title", "")).strip()
    clean = str(args.get("my_clean_answer", "")).strip()
    diagnosis = str(args.get("ai_diagnosis_markdown", "")).strip()
    score = int(args.get("decision_score", 0) or 0)
    proficiency = str(args.get("suggested_proficiency", "yellow_normal")).strip()
    if proficiency not in {"red_weak", "yellow_normal", "green_mastered"}:
        proficiency = "yellow_normal"
    tags = args.get("tags_json", [])
    if isinstance(tags, str):
        tags = jloads(tags, [])
    with get_conn() as conn:
        q = conn.execute("SELECT id, theory_id FROM ib_questions WHERE title=%s LIMIT 1", (qtitle,)).fetchone()
        if not q:
            return {"ok": False, "error": "question_not_found", "hint": "题干未匹配到题库，请核对 question_title"}
        # 最近2小时 prepared 记录
        rec = conn.execute(
            """SELECT id FROM ib_practice_records
               WHERE question_id=%s AND status='prepared'
                 AND updated_at >= (now() - interval '2 hours')::text
               ORDER BY updated_at DESC LIMIT 1""",
            (q["id"],),
        ).fetchone()
        if rec:
            rid = rec["id"]
            conn.execute(
                """UPDATE ib_practice_records SET
                     clean_transcript=%s, ai_review_report=%s, decision_score=%s,
                     proficiency_tag=%s, status='reviewed', updated_at=%s
                   WHERE id=%s""",
                (clean, diagnosis, score, proficiency, now(), rid),
            )
            merged = True
        else:
            rid = uid()
            conn.execute(
                """INSERT INTO ib_practice_records
                   (id, question_id, user_id, mode, clean_transcript, ai_review_report,
                    decision_score, proficiency_tag, status, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'reviewed',%s)""",
                (rid, q["id"], "", "workbuddy_mcp", clean, diagnosis, score, proficiency, now()),
            )
            merged = False
        # 新题缺标杆则顺带用标签占位（不覆盖已有）
        conn.execute(
            "UPDATE ib_questions SET tags=%s WHERE id=%s AND (tags='[]' OR tags='')",
            (json.dumps(tags, ensure_ascii=False), q["id"]),
        )
    needs_benchmark = not bool(q.get("theory_id"))
    return {"ok": True, "record_id": rid, "merged_prepared": merged, "needs_benchmark": needs_benchmark}


def query_weak(args):
    limit = int(args.get("limit", 10))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT p.id, q.title, q.reference_outline, p.proficiency_tag, p.decision_score
               FROM ib_practice_records p JOIN ib_questions q ON q.id=p.question_id
               WHERE p.proficiency_tag IN ('red_weak','yellow_normal')
               ORDER BY CASE p.proficiency_tag WHEN 'red_weak' THEN 0 ELSE 1 END, p.updated_at DESC
               LIMIT %s""",
            (limit,),
        ).fetchall()
    return {"ok": True, "questions": [dict(r) for r in rows]}


ACTIONS = {
    "get_system_context": get_system_context,
    "save_corpus_item": save_corpus_item,
    "save_meeting_review": save_meeting_review,
    "query_weak": query_weak,
}


def main():
    if len(sys.argv) < 3:
        print(json.dumps({"ok": False, "error": "usage: helper.py <action> '<json>'"}, ensure_ascii=False))
        return
    action, raw_args = sys.argv[1], sys.argv[2]
    fn = ACTIONS.get(action)
    if not fn:
        print(json.dumps({"ok": False, "error": f"unknown_action:{action}"}, ensure_ascii=False))
        return
    try:
        result = fn(jloads(raw_args, {}))
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
