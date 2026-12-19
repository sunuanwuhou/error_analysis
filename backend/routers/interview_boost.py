from __future__ import annotations

import io
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Cookie, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.config import DATA_DIR, IB_PROMPT_VERSION
from backend.core import require_module
from backend.database import get_conn

router = APIRouter(prefix="/api/interview/boost", tags=["interview-boost"])


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _uid() -> str:
    return uuid.uuid4().hex


def _loads(raw: str, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except (json.JSONDecodeError, TypeError):
        return default


def _reference_answers(q: Any) -> list[dict[str, Any]]:
    """题目网搜解析：优先 reference_answers 数组，兜底旧 sample_answer。"""
    arr = _loads(q["reference_answers"] if "reference_answers" in q.keys() else "", [])
    if not isinstance(arr, list):
        arr = []
    sample = str(q["sample_answer"] or "") if "sample_answer" in q.keys() else ""
    if not arr and sample.strip():
        arr = [{"label": "参考答案", "source": "真题解析", "text": sample}]
    return [a for a in arr if isinstance(a, dict)]


def _material(q: Any) -> str:
    """题目配套的背景材料原文（材料结构化题），无则空串。"""
    try:
        return str(q["material"] or "") if "material" in q.keys() else ""
    except Exception:
        return ""


def _user_id(user: dict[str, Any]) -> str:
    return str(user.get("id") or "")


def _fill_model_answers(conn: Any, question_id: str, steps: list[dict[str, Any]]) -> None:
    """旧记录兜底：步骤里没存示范答案时，从提示词表按题目+步号补上（就地修改 steps）。

    新版训练在 coaching/start 时已把示范答案快照进步骤；这条只对历史记录生效，不改库。
    """
    if not steps:
        return
    missing = [s for s in steps if not str(s.get("model_answer") or "").strip()]
    if not missing:
        return
    # v8 新标准答案优先：历史记录也吃到真题解析答案，不再显示串台新闻案例。
    q = conn.execute(
        "SELECT reference_outline FROM ib_questions WHERE id=%s", (question_id,)
    ).fetchone()
    answer_map: dict[int, str] = {}
    if q and q["reference_outline"]:
        try:
            outline = json.loads(q["reference_outline"])
            for st in outline.get("steps", []):
                pts = st.get("points", [])
                if pts:
                    answer_map[int(st.get("step_no"))] = "".join(
                        (p.rstrip("。") + "。") for p in pts
                    )
        except (ValueError, TypeError, AttributeError):
            answer_map = {}
    if not answer_map:
        rows = conn.execute(
            """SELECT step_no, model_answer FROM ib_coaching_prompts
               WHERE question_id=%s AND version=%s AND is_active=1""",
            (question_id, IB_PROMPT_VERSION),
        ).fetchall()
        answer_map = {int(r["step_no"]): str(r["model_answer"] or "") for r in rows}
    for s in missing:
        try:
            s["model_answer"] = answer_map.get(int(s["step_no"]), "")
        except (KeyError, TypeError, ValueError):
            s["model_answer"] = ""


def _compose_full_answer(steps: list[dict[str, Any]]) -> str:
    """把三步示范答案按步号拼成一段完整口述稿（只读拼装，不调 AI）。

    三段本来就是按「是什么/为什么/怎么做」一整题拆开写的，这里只做顺序拼接，
    保留每段的开场白，避免再加机械衔接词反而显得背诵。
    """
    parts = []
    for s in sorted(steps, key=lambda x: int(x.get("step_no") or 0)):
        text = str(s.get("model_answer") or "").strip()
        if text and text not in parts:
            parts.append(text)
    return "\n\n".join(parts)


# --------------------------- schemas ---------------------------
class TagInput(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    category: str = Field(default="", max_length=32)


class CorpusVerifyInput(BaseModel):
    is_verified: int = Field(ge=0, le=1)


class CorpusRecommendInput(BaseModel):
    tags: list[str] = Field(default_factory=list)
    question_id: str = Field(default="")
    step_no: int = Field(default=0)


class OutlineInput(BaseModel):
    question_id: str
    outline: list[str] = Field(default_factory=list)
    time_spent_sec: int = Field(default=0, ge=0)
    batch_id: str = Field(default="")
    mode: str = Field(default="single")


class TheoryMasteryInput(BaseModel):
    mastery_level: int = Field(ge=0, le=2)


class MasteryInput(BaseModel):
    proficiency_tag: str  # red_weak / yellow_normal / green_mastered
    clean_transcript: str = Field(default="", max_length=8000)
    ai_review_report: str = Field(default="", max_length=20000)
    decision_score: int = Field(default=0, ge=0, le=100)


class CoachingStartInput(BaseModel):
    question_id: str = Field(min_length=1, max_length=64)
    mode: str = Field(default="coaching_single")  # coaching_single / coaching_exam3


class CoachingStepInput(BaseModel):
    step_no: int = Field(ge=1, le=20)
    my_answer: str = Field(default="", max_length=8000)
    time_spent_sec: int = Field(default=0, ge=0)
    example_ids: list[str] = Field(default_factory=list)


class CoachingBatchDeleteInput(BaseModel):
    record_ids: list[str] = Field(default_factory=list, max_length=500)


class ChatDocInput(BaseModel):
    title: str = Field(default="", max_length=120)
    content: str = Field(min_length=1, max_length=200000)
    chat_date: str = Field(default="", max_length=40)
    note: str = Field(default="", max_length=2000)


# --------------------------- 初始化/统计 ---------------------------
@router.get("/init")
def boost_init(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    with get_conn() as conn:
        theory = conn.execute(
            """SELECT id, parent_id, question_type, mantra, skeleton_json, pitfalls,
                      mastery_level, sort_order
               FROM ib_theory_modules ORDER BY sort_order"""
        ).fetchall()
        tags = conn.execute("SELECT id, name, category FROM ib_tags ORDER BY name").fetchall()
        pending = conn.execute("SELECT COUNT(*)::int c FROM ib_corpus WHERE is_verified=0").fetchone()["c"]
        weak = conn.execute(
            "SELECT COUNT(*)::int c FROM ib_practice_records WHERE user_id=%s AND proficiency_tag IN ('red_weak','yellow_normal')",
            (uid,),
        ).fetchone()["c"]
        total_q = conn.execute("SELECT COUNT(*)::int c FROM ib_questions WHERE status='active'").fetchone()["c"]
        practiced_q = conn.execute(
            "SELECT COUNT(DISTINCT question_id)::int c FROM ib_practice_records WHERE user_id=%s", (uid,)
        ).fetchone()["c"]
        exam_ctx = conn.execute(
            "SELECT id, scope, title, content, source_note FROM ib_exam_context ORDER BY sort_order, id"
        ).fetchall()
        topic_guides = conn.execute(
            """SELECT id, question_type, position, title, review_points, skeleton_json,
                      high_score_points, pitfalls, templates_json, source_note
               FROM ib_topic_guide ORDER BY position"""
        ).fetchall()
        arg_bank = conn.execute(
            """SELECT id, category, title, content, applicable_types, tags, source_note, usage_count
               FROM ib_argument_bank ORDER BY category, sort_order"""
        ).fetchall()
    theory_out = []
    for r in theory:
        d = dict(r)
        d["skeleton_list"] = _loads(r["skeleton_json"], [])
        theory_out.append(d)

    def _guide(r: Any) -> dict[str, Any]:
        d = dict(r)
        for k in ("review_points", "skeleton_json", "high_score_points", "pitfalls", "templates_json"):
            d[k + "_list"] = _loads(r[k], [])
        return d

    def _arg(r: Any) -> dict[str, Any]:
        d = dict(r)
        d["applicable_types_list"] = _loads(r["applicable_types"], [])
        d["tags_list"] = _loads(r["tags"], [])
        return d

    return {
        "ok": True,
        "theory": theory_out,
        "tags": [dict(r) for r in tags],
        "pending_corpus": pending,
        "weak_count": weak,
        "question_total": total_q,
        "question_practiced": practiced_q,
        "coverage": round(practiced_q / total_q, 4) if total_q else 0,
        "exam_context": [dict(r) for r in exam_ctx],
        "topic_guides": [_guide(r) for r in topic_guides],
        "argument_bank": [_arg(r) for r in arg_bank],
    }


# --------------------------- 标签 ---------------------------
@router.post("/tags")
def add_tag(payload: TagInput, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    name = payload.name.strip().lstrip("#")
    with get_conn() as conn:
        exists = conn.execute("SELECT id FROM ib_tags WHERE name=%s", (name,)).fetchone()
        if exists:
            return {"ok": True, "id": exists["id"], "created": False}
        tid = _uid()
        conn.execute(
            "INSERT INTO ib_tags (id, name, category) VALUES (%s, %s, %s)",
            (tid, name, payload.category.strip()),
        )
    return {"ok": True, "id": tid, "created": True}


# --------------------------- 理论脱拐等级 ---------------------------
@router.patch("/theory/{theory_id}/mastery")
def set_theory_mastery(
    theory_id: str, payload: TheoryMasteryInput, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE ib_theory_modules SET mastery_level=%s WHERE id=%s",
            (payload.mastery_level, theory_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="theory_not_found")
    return {"ok": True, "mastery_level": payload.mastery_level}


# --------------------------- 素材 ---------------------------
@router.get("/corpus/list")
def list_corpus(
    verified: int = 1, limit: int = 200, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """verified=1 正式库 / verified=0 晨间待审核暂存区。"""
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM ib_corpus WHERE is_verified=%s
               ORDER BY usage_count DESC, created_at DESC LIMIT %s""",
            (verified, limit),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["tags_list"] = _loads(r["tags"], [])
        out.append(d)
    return {"ok": True, "items": out}


@router.patch("/corpus/{corpus_id}/verify")
def verify_corpus(
    corpus_id: str, payload: CorpusVerifyInput, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE ib_corpus SET is_verified=%s WHERE id=%s", (payload.is_verified, corpus_id)
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="corpus_not_found")
    return {"ok": True}


@router.post("/corpus/recommend")
def recommend_corpus(
    payload: CorpusRecommendInput, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    wanted = set(payload.tags or [])
    with get_conn() as conn:
        # 1) 引导训练：优先按本题这一步的专属提示词取弹药，没配就明确空态
        if payload.question_id and payload.step_no:
            p = conn.execute(
                """SELECT example_ids FROM ib_coaching_prompts
                   WHERE question_id=%s AND step_no=%s AND version=%s AND is_active=1""",
                (payload.question_id, payload.step_no, IB_PROMPT_VERSION),
            ).fetchone()
            if p:
                ids = _loads(p["example_ids"], [])
                if ids:
                    rows = conn.execute(
                        "SELECT * FROM ib_corpus WHERE id = ANY(%s)", (ids,)
                    ).fetchall()
                    by_id = {str(r["id"]): dict(r) for r in rows}
                    ordered = []
                    for cid in ids:
                        d = by_id.get(str(cid))
                        if not d:
                            continue
                        d["tags_list"] = _loads(d.get("tags"), [])
                        d["overlap"] = len(wanted & set(d["tags_list"]))
                        ordered.append(d)
                    return {
                        "ok": True,
                        "aces": ordered[:2],
                        "expand": ordered[2:4],
                        "source": "prompt",
                    }
                return {"ok": True, "aces": [], "expand": [], "source": "prompt_empty"}

        # 2) 非引导页：按标签匹配；无标签时不再退回全局热门，避免串台
        if not wanted:
            return {"ok": True, "aces": [], "expand": [], "source": "empty"}
        rows = conn.execute(
            "SELECT * FROM ib_corpus WHERE is_verified=1 ORDER BY usage_count DESC"
        ).fetchall()
    scored = []
    for r in rows:
        tags = set(_loads(r["tags"], []))
        overlap = len(wanted & tags)
        if overlap <= 0:
            continue
        scored.append({**dict(r), "tags_list": list(tags), "overlap": overlap})
    # 王牌：匹配度优先；拓展：同标签里 usage_count 低的补 2 个
    aces = sorted(scored, key=lambda x: (-x["overlap"], -x["usage_count"]))[:2]
    rest = [s for s in scored if s not in aces]
    expand = sorted(rest, key=lambda x: (-x["overlap"], x["usage_count"]))[:2]
    return {
        "ok": True,
        "aces": aces,
        "expand": expand,
        "source": "tags",
    }


# --------------------------- 题库清单（真题自由选） ---------------------------
@router.get("/questions/list")
def list_questions(
    year: str = "",
    question_type: str = "",
    keyword: str = "",
    source: str = "",
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """返回题库清单，按套卷(region_year)分组，带当前用户练习状态。
    支持来源筛选 source=gd_real/other_real/mock。
    返回网搜解析 reference_answers（供「查看解析」按钮展开），
    不返回分步示范 sample_answer / reference_outline。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    # 归档题（模拟题）不进练习池
    where, params = ["q.status='active'"], []
    if year:
        where.append("region_year LIKE %s")
        params.append(f"%{year}%")
    if question_type:
        where.append("theory_id=%s")
        params.append(question_type)
    if source:
        where.append("source=%s")
        params.append(source)
    if keyword:
        where.append("(title ILIKE %s OR region_year ILIKE %s)")
        params.extend([f"%{keyword}%", f"%{keyword}%"])
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT q.id, q.title, q.region_year, q.theory_id, q.tags, q.source,
                       q.reference_answers, q.material
                FROM ib_questions q{wsql}
                ORDER BY q.region_year DESC, q.id""",
            tuple(params),
        ).fetchall()
        done = conn.execute(
            """SELECT p.question_id,
                      COUNT(*)::int cnt,
                      (ARRAY_AGG(p.proficiency_tag ORDER BY p.updated_at DESC))[1] last_tag
               FROM ib_practice_records p
               WHERE p.user_id=%s
               GROUP BY p.question_id""",
            (uid,),
        ).fetchall()
        # 年份选项取全库（排除模拟题等非年份来源），避免筛选后下拉只剩当前年份
        all_regions = conn.execute(
            "SELECT DISTINCT region_year FROM ib_questions WHERE source IN ('gd_real','other_real')"
        ).fetchall()
    available_years = sorted(
        {
            str(r["region_year"]).split("·")[0]
            for r in all_regions
            if r["region_year"] and str(r["region_year"]).split("·")[0][:2] == "20"
        },
        reverse=True,
    )
    available_sources = [
        {"value": "gd_real", "label": "广东真题"},
        {"value": "other_real", "label": "外省真题"},
        {"value": "mock", "label": "模拟题"},
    ]
    done_map = {str(r["question_id"]): r for r in done}
    papers: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        d = {
            "id": str(r["id"]),
            "title": str(r["title"]),
            "region_year": str(r["region_year"]),
            "theory_id": str(r["theory_id"]),
            "source": str(r["source"] or "gd_real"),
            "tags_list": _loads(r["tags"], []),
            "reference_answers": _reference_answers(r),
            "material": _material(r),
        }
        st = done_map.get(d["id"])
        d["practice_count"] = int(st["cnt"]) if st else 0
        d["last_proficiency"] = str(st["last_tag"] or "") if st else ""
        papers.setdefault(d["region_year"], []).append(d)
    paper_list = [
        {"region_year": ry, "questions": qs}
        for ry, qs in sorted(papers.items(), reverse=True)
    ]
    return {
        "ok": True,
        "papers": paper_list,
        "total_questions": len(rows),
        "total_papers": len(paper_list),
        "available_years": available_years,
        "available_sources": available_sources,
    }


# --------------------------- 抽题 ---------------------------
@router.get("/questions/draw")
def draw_questions(
    mode: str = "single",
    year: str = "",
    tag: str = "",
    question_id: str = "",
    paper: str = "",
    source: str = "",
    theory_id: str = "",
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """mode=single 随机一题 / exam3 随机一套 / wrong_pool 错题
    / by_id 指定单题(question_id) / by_paper 指定整套(region_year)。
    做题阶段不返回答案，防剧透。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        if mode == "by_id":
            if not question_id:
                raise HTTPException(status_code=422, detail="question_id required")
            # 弹药库子弹里记的是题目 id 前 8 位短码（与解析表 answer_map 索引一致），
            # 题库实际存 32 位完整 id：先精确匹配，再按前缀匹配短码。
            rows = conn.execute(
                "SELECT * FROM ib_questions WHERE id=%s AND status='active'", (question_id,)
            ).fetchall()
            if not rows and len(question_id) < 32:
                rows = conn.execute(
                    "SELECT * FROM ib_questions WHERE id LIKE %s AND status='active' ORDER BY id",
                    (question_id + "%",),
                ).fetchall()
        elif mode == "by_paper":
            if not paper:
                raise HTTPException(status_code=422, detail="paper required")
            rows = conn.execute(
                "SELECT * FROM ib_questions WHERE region_year=%s AND status='active' ORDER BY id", (paper,)
            ).fetchall()
        elif mode == "wrong_pool":
            rows = conn.execute(
                """SELECT q.* FROM ib_questions q
                   JOIN ib_practice_records p ON p.question_id=q.id
                   WHERE p.user_id=%s AND p.proficiency_tag IN ('red_weak','yellow_normal')
                     AND q.status='active'
                   ORDER BY p.updated_at DESC LIMIT 20""",
                (uid,),
            ).fetchall()
        elif mode == "exam3":
            # 一套卷 = 同一 region_year 的 3 题；随机挑一套，避免跨套拼题
            where, params = " AND status='active'", []
            if year:
                where += " AND region_year LIKE %s"
                params.append(f"%{year}%")
            if source:
                where += " AND source=%s"
                params.append(source)
            chosen = conn.execute(
                f"""SELECT region_year, COUNT(*)::int c FROM ib_questions WHERE 1=1{where}
                    GROUP BY region_year HAVING COUNT(*)>=3
                    ORDER BY RANDOM() LIMIT 1""",
                tuple(params),
            ).fetchone()
            if chosen:
                rows = conn.execute(
                    "SELECT * FROM ib_questions WHERE region_year=%s AND status='active' ORDER BY id LIMIT 3",
                    (chosen["region_year"],),
                ).fetchall()
            else:
                rows = []
        else:
            where, params = " AND status='active'", []
            if year:
                where += " AND region_year LIKE %s"
                params.append(f"%{year}%")
            if source:
                where += " AND source=%s"
                params.append(source)
            if theory_id:
                where += " AND theory_id=%s"
                params.append(theory_id)
            rows = conn.execute(
                f"""SELECT * FROM ib_questions WHERE 1=1{where}
                    ORDER BY RANDOM() LIMIT 1""",
                tuple(params),
            ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d.pop("sample_answer", None)  # 防剧透
        d.pop("reference_outline", None)  # 防剧透
        d["tags_list"] = _loads(r["tags"], [])
        d["scene_tags_list"] = _loads(r["scene_tags"], [])
        # reference_answers 在库里是 JSON 文本，需转成数组返回；
        # 否则前端 .length 拿到的是字符数（如 2431），显示成"解析 2431 份"。
        d["reference_answers"] = _reference_answers(r)
        d["material"] = _material(r)  # 背景材料原文（材料结构化题）
        result.append(d)
    batch_id = ""
    if mode in ("exam3", "by_paper") and rows:
        batch_id = rows[0]["region_year"] + "｜" + _uid()[:8]
    return {"ok": True, "mode": mode, "batch_id": batch_id, "questions": result}


# --------------------------- 草稿纸提纲（提交后解锁答案） ---------------------------
@router.post("/practice/outline")
def save_outline(
    payload: OutlineInput, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        q = conn.execute("SELECT * FROM ib_questions WHERE id=%s", (payload.question_id,)).fetchone()
        if not q:
            raise HTTPException(status_code=404, detail="question_not_found")
        rid = _uid()
        conn.execute(
            """INSERT INTO ib_practice_records
               (id, question_id, user_id, mode, batch_id, time_spent_sec, outline_snapshot, status, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, 'prepared', %s)""",
            (
                rid, payload.question_id, uid, payload.mode or "single", payload.batch_id,
                payload.time_spent_sec,
                json.dumps(payload.outline, ensure_ascii=False), _now(),
            ),
        )
        # 累加挂载素材的 usage_count（提纲里出现的代号对应 short_code）
        outline_text = " ".join(payload.outline)
        corpus = conn.execute("SELECT id, short_code FROM ib_corpus WHERE is_verified=1").fetchall()
        for c in corpus:
            if c["short_code"] and c["short_code"] in outline_text:
                conn.execute(
                    "UPDATE ib_corpus SET usage_count=usage_count+1 WHERE id=%s", (c["id"],)
                )
    # 提交提纲后才解锁高分答案：优先多参考答案数组，兜底旧单答案字段
    try:
        ref_answers = json.loads(q["reference_answers"] or "[]")
        if not isinstance(ref_answers, list):
            ref_answers = []
    except (ValueError, TypeError):
        ref_answers = []
    if not ref_answers and (q["sample_answer"] or "").strip():
        ref_answers = [{"label": "参考答案一", "source": "真题解析", "text": q["sample_answer"]}]
    return {
        "ok": True,
        "record_id": rid,
        "sample_answer": q["sample_answer"],
        "reference_outline": q["reference_outline"],
        "reference_answers": ref_answers,
    }


# --------------------------- 重述打卡 / 体感评级 ---------------------------
@router.patch("/practice/{record_id}/mastery")
def set_mastery(
    record_id: str, payload: MasteryInput, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    uid = _user_id(require_module(xingce_session, "interview"))
    if payload.proficiency_tag not in {"red_weak", "yellow_normal", "green_mastered"}:
        raise HTTPException(status_code=400, detail="invalid_proficiency_tag")
    with get_conn() as conn:
        rec = conn.execute(
            "SELECT * FROM ib_practice_records WHERE id=%s AND user_id=%s", (record_id, uid)
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="record_not_found")
        conn.execute(
            """UPDATE ib_practice_records SET
                 proficiency_tag=%s, status='mastered', clean_transcript=%s,
                 ai_review_report=%s, decision_score=%s, updated_at=%s
               WHERE id=%s""",
            (
                payload.proficiency_tag, payload.clean_transcript, payload.ai_review_report,
                payload.decision_score, _now(), record_id,
            ),
        )
        # 检测题型脱拐：近3次该题型决策均分>=80 且无红标 -> 建议晋级
        q = conn.execute(
            "SELECT theory_id FROM ib_questions WHERE id=%s", (rec["question_id"],)
        ).fetchone()
        suggestion = None
        if q and q["theory_id"]:
            recent = conn.execute(
                """SELECT p.decision_score, p.proficiency_tag FROM ib_practice_records p
                   JOIN ib_questions q ON q.id=p.question_id
                   WHERE p.user_id=%s AND q.theory_id=%s AND p.status='mastered'
                   ORDER BY p.updated_at DESC LIMIT 3""",
                (uid, q["theory_id"]),
            ).fetchall()
            if len(recent) >= 3 and all(r["decision_score"] >= 80 for r in recent) and not any(
                r["proficiency_tag"] == "red_weak" for r in recent
            ):
                suggestion = {"theory_id": q["theory_id"], "action": "promote_mastery_level"}
    return {"ok": True, "promotion_suggestion": suggestion}


# --------------------------- 错题池 ---------------------------
@router.get("/practice/weak")
def weak_pool(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT p.id record_id, p.proficiency_tag, p.decision_score, p.updated_at,
                      q.id question_id, q.title, q.reference_outline, q.theory_id
               FROM ib_practice_records p JOIN ib_questions q ON q.id=p.question_id
               WHERE p.user_id=%s AND p.proficiency_tag IN ('red_weak','yellow_normal')
               ORDER BY CASE p.proficiency_tag WHEN 'red_weak' THEN 0 ELSE 1 END, p.updated_at DESC""",
            (uid,),
        ).fetchall()
    return {"ok": True, "records": [dict(r) for r in rows]}


# --------------------------- 练习记录（前端复盘看板用） ---------------------------
@router.get("/practice/records")
def list_records(limit: int = 50, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT p.*, q.title, q.theory_id FROM ib_practice_records p
               LEFT JOIN ib_questions q ON q.id=p.question_id
               WHERE p.user_id=%s ORDER BY p.updated_at DESC LIMIT %s""",
            (uid, limit),
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["outline_list"] = _loads(r["outline_snapshot"], [])
        out.append(d)
    return {"ok": True, "records": out}


# --------------------------- 理论知识库三块（考情/三题/论证库） ---------------------------
@router.get("/knowledge/exam-context")
def list_exam_context(scope: str = "", xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        if scope:
            rows = conn.execute(
                "SELECT id, scope, title, content, source_note FROM ib_exam_context WHERE scope=%s ORDER BY sort_order, id",
                (scope,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, scope, title, content, source_note FROM ib_exam_context ORDER BY sort_order, id"
            ).fetchall()
    return {"ok": True, "items": [dict(r) for r in rows]}


@router.get("/knowledge/topic-guides")
def list_topic_guides(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, question_type, position, title, review_points, skeleton_json,
                      high_score_points, pitfalls, templates_json, source_note
               FROM ib_topic_guide ORDER BY position"""
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        for k in ("review_points", "skeleton_json", "high_score_points", "pitfalls", "templates_json"):
            d[k + "_list"] = _loads(r[k], [])
        out.append(d)
    return {"ok": True, "items": out}


@router.get("/knowledge/argument-bank")
def list_argument_bank(category: str = "", xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        if category:
            rows = conn.execute(
                """SELECT id, category, title, content, applicable_types, tags, source_note, usage_count
                   FROM ib_argument_bank WHERE category=%s ORDER BY sort_order""",
                (category,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, category, title, content, applicable_types, tags, source_note, usage_count
                   FROM ib_argument_bank ORDER BY category, sort_order"""
            ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["applicable_types_list"] = _loads(r["applicable_types"], [])
        d["tags_list"] = _loads(r["tags"], [])
        out.append(d)
    return {"ok": True, "items": out}


@router.post("/knowledge/argument/{arg_id}/use")
def use_argument(arg_id: str, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        cur = conn.execute(
            "UPDATE ib_argument_bank SET usage_count=usage_count+1 WHERE id=%s", (arg_id,)
        )
    return {"ok": True, "updated": cur.rowcount > 0}


# --------------------------- 真题动作子弹库（左树右列表）---------------------------
# 只收从真题解析抽出的 ab- 子弹（带 source_qid），综合分析内核 arg- 暂不进此视图。
ACTION_BULLET_STEP_NAMES = {
    "before": "事前", "during": "事中", "after": "事后",
    "steady": "稳场面", "handle": "处置", "close": "长效",
}
ACTION_BULLET_SCENES = [
    ("组织管理", "zz", "📋"),
    ("应急应变", "yj", "🚨"),
    ("宣传", "xc", "📣"),
    ("调研", "dy", "🔍"),
]
ACTION_BULLET_STEP_ORDER = ["before", "during", "after", "steady", "handle", "close"]


@router.get("/knowledge/action-bullets")
def list_action_bullets(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT b.id, b.text, b.type, b.scene_tags, b.topic_tags, b.act_tags,
                      b.steps, b.prove, b.source, b.source_qid,
                      q.title AS q_title, q.region_year AS q_year
               FROM ib_bullet_library b
               LEFT JOIN ib_questions q ON q.id = b.source_qid
               WHERE b.status='active' AND b.id LIKE %s
               ORDER BY b.id""",
            ("ab-%",),
        ).fetchall()
    scene_map = {
        name: {"id": sid, "name": name, "icon": icon, "steps": {}}
        for name, sid, icon in ACTION_BULLET_SCENES
    }
    bullets = []
    for r in rows:
        d = dict(r)
        d["scene_tags_list"] = _loads(r["scene_tags"], [])
        d["topic_tags_list"] = _loads(r["topic_tags"], [])
        d["act_tags_list"] = _loads(r["act_tags"], [])
        steps = _loads(r["steps"], [])
        d["steps_list"] = steps
        bullets.append(d)
        for sc in d["scene_tags_list"]:
            if sc in scene_map:
                for st in steps:
                    node = scene_map[sc]["steps"].setdefault(
                        st, {"id": st, "name": ACTION_BULLET_STEP_NAMES.get(st, st), "count": 0}
                    )
                    node["count"] += 1
    scenes = []
    for name, sid, icon in ACTION_BULLET_SCENES:
        s = scene_map[name]
        ordered = sorted(
            s["steps"].values(),
            key=lambda x: ACTION_BULLET_STEP_ORDER.index(x["id"])
            if x["id"] in ACTION_BULLET_STEP_ORDER else 99,
        )
        scenes.append({**s, "steps": ordered})
    return {
        "ok": True,
        "scenes": scenes,
        "bullets": bullets,
        "total": len(bullets),
        "step_names": ACTION_BULLET_STEP_NAMES,
    }


# --------------------------- v6 三步向导弹药库（三层卡片 + 频次打标） ---------------------------
AMMO_TIER_ORDER = {"global_high": 0, "category_high": 1, "medium": 2, "detail_only": 3}
AMMO_TIER_LABEL = {
    "global_high": "高频",
    "category_high": "类目高频",
    "medium": "中频",
    "detail_only": "细节",
}
# 弹药场景大类固定顺序（v7：新增"通用"开头/结尾）
AMMO_SCENE_ORDER = {
    "通用": ["开头", "结尾"],
    "综合": ["定性", "影响", "成因", "骨架", "药方"],
    "动作": ["组织管理", "应急应变", "宣传动员", "调查研究", "沟通协调", "专项整治"],
}


@router.get("/knowledge/ammo")
def list_ammo(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    """返回 v6 弹药库全部子弹：树 + 平铺列表 + 按频次分档的候选（供先想后看向导排序摊牌）。"""
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT bullet_id, scene, category, subnode, primary_node, title, hint,
                      case_details, tags, freq_tier, freq_stats, sort_order, steps, source_questions, groups
               FROM ib_ammo_bullet WHERE status='active'
               ORDER BY sort_order"""
        ).fetchall()

        # 命中真题解析表：实时查题库（粉笔解析更新后自动生效），按题目 id 前 8 位索引。
        # 只取被子弹命中的题，去重；粉笔解析排最前，其余解析保留作补充。
        hit_ids: set[str] = set()
        for r in rows:
            fs = _loads(r["freq_stats"], {})
            for hq in (fs.get("hit_questions") or []):
                hid = str(hq.get("id") or "")
                if hid:
                    hit_ids.add(hid[:8])
        answer_map: dict[str, list[dict[str, Any]]] = {}
        if hit_ids:
            qrows = conn.execute(
                "SELECT id, reference_answers, sample_answer FROM ib_questions WHERE status='active'"
            ).fetchall()
            for q in qrows:
                key = str(q["id"])[:8]
                if key not in hit_ids:
                    continue
                ans = _reference_answers(q)
                # 粉笔为主：label/source 含「粉笔」的排最前，其余保留补充（稳定排序保持原相对顺序）
                ans.sort(
                    key=lambda a: 0
                    if "粉笔" in (str(a.get("label") or "") + str(a.get("source") or ""))
                    else 1
                )
                answer_map[key] = ans

    bullets = []
    tree: dict[str, dict] = {}
    by_tier: dict[str, list] = {k: [] for k in AMMO_TIER_ORDER}
    for r in rows:
        b = {
            "bullet_id": r["bullet_id"], "scene": r["scene"], "category": r["category"],
            "subnode": r["subnode"], "primary_node": r["primary_node"], "title": r["title"],
            "hint": r["hint"], "case_details_list": _loads(r["case_details"], []),
            "tags_list": _loads(r["tags"], []), "freq_tier": r["freq_tier"],
            "tier_label": AMMO_TIER_LABEL.get(r["freq_tier"], r["freq_tier"]),
            "freq_stats": _loads(r["freq_stats"], {}), "sort_order": r["sort_order"],
            "steps_list": _loads(r["steps"], []) if "steps" in r.keys() else [],
            "source_questions": _loads(r["source_questions"], []) if "source_questions" in r.keys() else [],
            # v9：做法按视角分组（每颗子弹一个框架，做法分组常显）
            "groups_list": _loads(r["groups"], []) if "groups" in r.keys() else [],
        }
        bullets.append(b)
        sc = tree.setdefault(r["scene"], {"name": r["scene"], "categories": {}})
        cat = sc["categories"].setdefault(r["category"], {"name": r["category"], "subnodes": {}})
        sub = cat["subnodes"].setdefault(r["subnode"], {"name": r["subnode"], "bullets": []})
        sub["bullets"].append(b["bullet_id"])
        by_tier.setdefault(r["freq_tier"], []).append(b["bullet_id"])

    # 树转有序 list
    # 动作类（组织管理/应急应变）的 subnode 带"事前·/事中·/事后·"前缀，
    # 额外聚合成 phases 中间层：scene → category → phase → subnode
    PHASE_ORDER = {"事前": 0, "事中": 1, "事后": 2}
    import re as _re
    scenes_out = []
    for scene in AMMO_SCENE_ORDER:
        if scene not in tree:
            continue
        cats_out = []
        for cat in AMMO_SCENE_ORDER[scene]:
            if cat not in tree[scene]["categories"]:
                continue
            cat_node = tree[scene]["categories"][cat]
            subs_out = []
            for name, node in cat_node["subnodes"].items():
                subs_out.append({"name": name, "bullet_ids": node["bullets"]})
            cat_out = {"name": cat, "subnodes": subs_out}
            # 动作类：按阶段前缀聚合 phases
            if scene == "动作":
                phase_map: dict[str, list] = {}
                no_phase = []
                for name, node in cat_node["subnodes"].items():
                    m = _re.match(r"(事前|事中|事后)[·・]", name)
                    if m:
                        phase_map.setdefault(m.group(1), []).append(
                            {"name": name.split("·", 1)[-1].split("・", 1)[-1],
                             "full_name": name, "bullet_ids": node["bullets"]}
                        )
                    else:
                        no_phase.append({"name": name, "bullet_ids": node["bullets"]})
                phases_out = []
                for ph in sorted(phase_map, key=lambda p: PHASE_ORDER.get(p, 9)):
                    phases_out.append({"name": ph, "subnodes": phase_map[ph]})
                if no_phase:
                    phases_out.append({"name": "其他", "subnodes": no_phase})
                cat_out["phases"] = phases_out
            cats_out.append(cat_out)
        scenes_out.append({"name": scene, "categories": cats_out})

    return {
        "ok": True,
        "total": len(bullets),
        "scenes": scenes_out,
        "bullets": bullets,
        "by_tier": by_tier,
        "answer_map": answer_map,
        "tier_order": list(AMMO_TIER_ORDER),
        "tier_label": AMMO_TIER_LABEL,
        "scene_order": AMMO_SCENE_ORDER,
    }


@router.get("/knowledge/tree")
def list_ammo_tree(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    """三级树：树 → 阶段 → 字段（子弹引用）。阶段可增删、字段可挪，全部来自 ib_ammo_tree。
    子弹原文与详情仍取 ib_ammo_bullet，本接口只按树表结构重新组织，零改动原文。
    阶段内字段按「并列组」聚合：stage.groups = [{name, rule(par/seq), fields:[...]}, ...]，
    组间先后（按 sort_order）+ 组内并列/顺序（rule）。前端只读本接口。
    """
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT bullet_id, scene, category, subnode, primary_node, title, hint,
                      case_details, tags, freq_tier, freq_stats, sort_order, steps, source_questions, groups
               FROM ib_ammo_bullet WHERE status='active'"""
        ).fetchall()
        bullet_by_id: dict[str, dict[str, Any]] = {}
        hit_ids: set[str] = set()
        for r in rows:
            b = {
                "bullet_id": r["bullet_id"], "scene": r["scene"], "category": r["category"],
                "subnode": r["subnode"], "primary_node": r["primary_node"], "title": r["title"],
                "hint": r["hint"], "case_details_list": _loads(r["case_details"], []),
                "tags_list": _loads(r["tags"], []), "freq_tier": r["freq_tier"],
                "tier_label": AMMO_TIER_LABEL.get(r["freq_tier"], r["freq_tier"]),
                "freq_stats": _loads(r["freq_stats"], {}), "sort_order": r["sort_order"],
                "steps_list": _loads(r["steps"], []) if "steps" in r.keys() else [],
                "source_questions": _loads(r["source_questions"], []) if "source_questions" in r.keys() else [],
                "groups_list": _loads(r["groups"], []) if "groups" in r.keys() else [],
            }
            bullet_by_id[b["bullet_id"]] = b
            for hq in (b["freq_stats"].get("hit_questions") or []):
                hid = str(hq.get("id") or "")
                if hid:
                    hit_ids.add(hid[:8])
        answer_map: dict[str, list[dict[str, Any]]] = {}
        if hit_ids:
            qrows = conn.execute(
                "SELECT id, reference_answers, sample_answer FROM ib_questions WHERE status='active'"
            ).fetchall()
            for q in qrows:
                key = str(q["id"])[:8]
                if key not in hit_ids:
                    continue
                ans = _reference_answers(q)
                ans.sort(key=lambda a: 0 if "粉笔" in (str(a.get("label") or "") + str(a.get("source") or "")) else 1)
                answer_map[key] = ans
        # 必须先父后子：tree → stage → field，保证建索引时父节点已在位
        nodes = conn.execute(
            """SELECT id, parent_id, node_type, title, sort_order, bullet_id, group_name, group_rule, arg_cats
               FROM ib_ammo_tree WHERE status='active'
               ORDER BY CASE node_type WHEN 'tree' THEN 0 WHEN 'stage' THEN 1 ELSE 2 END, sort_order"""
        ).fetchall()

    trees: list[dict[str, Any]] = []
    tree_idx: dict[str, dict[str, Any]] = {}
    stage_idx: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nt = n["node_type"]
        if nt == "tree":
            t = {"id": n["id"], "title": n["title"], "stages": []}
            trees.append(t)
            tree_idx[n["id"]] = t
        elif nt == "stage":
            s = {
                "id": n["id"], "title": n["title"],
                "arg_cats": _loads(n["arg_cats"], []), "fields": [], "groups": {},
            }
            stage_idx[n["id"]] = s
            parent = tree_idx.get(n["parent_id"])
            if parent is not None:
                parent["stages"].append(s)
        elif nt == "field":
            s = stage_idx.get(n["parent_id"])
            if s is not None:
                b = bullet_by_id.get(n["bullet_id"])
                if b is not None:
                    item = {"id": n["id"], "bullet_id": n["bullet_id"], "bullet": b}
                    s["fields"].append(item)
                    # 并列组聚合：同阶段内 group_name 相同的字段归一组，rule 取该组首个字段的标记
                    gname = n["group_name"] or "并列维度"
                    grule = n["group_rule"] or "par"
                    g = s["groups"].setdefault(gname, {"name": gname, "rule": grule, "fields": []})
                    g["fields"].append(item)

    # groups 字典转有序数组（nodes 已按 sort_order 排，dict 保序即组间先后）
    for t in trees:
        for s in t["stages"]:
            s["groups"] = list(s["groups"].values())

    return {
        "ok": True,
        "total": len(bullet_by_id),
        "trees": trees,
        "bullets": list(bullet_by_id.values()),
        "answer_map": answer_map,
        "tier_label": AMMO_TIER_LABEL,
        "tier_order": list(AMMO_TIER_ORDER),
    }


# --------------------------- 树形可编辑知识库 ---------------------------
# 内置节点：一级三块（不可增删改），二级种子节点由 seed 写入用户名下后可编辑
IB_BUILTIN_ROOTS = [
    {"id": "ib-kn-exam", "title": "广东考情"},
    {"id": "ib-kn-topics", "title": "三个题"},
    {"id": "ib-kn-method", "title": "方法论"},
    {"id": "ib-kn-args", "title": "论证库"},
]
IB_BUILTIN_ROOT_IDS = {n["id"] for n in IB_BUILTIN_ROOTS}


class IbNodeCreate(BaseModel):
    parent_id: str = Field(default="", max_length=64)
    title: str = Field(min_length=1, max_length=64)


class IbNodePatch(BaseModel):
    title: str = Field(min_length=1, max_length=64)


class IbNotePut(BaseModel):
    node_id: str = Field(min_length=1, max_length=64)
    body_md: str = Field(default="")


def _ib_node_out(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "parent_id": str(r["parent_id"] or ""),
        "title": str(r["title"]),
        "sort_order": int(r["sort_order"] or 0),
        "created_at": str(r["created_at"] or ""),
        "updated_at": str(r["updated_at"] or ""),
    }


def _ib_assert_editable(node_id: str) -> None:
    if node_id in IB_BUILTIN_ROOT_IDS:
        raise HTTPException(status_code=422, detail="内置一级节点不可改删")


@router.get("/knowledge/nodes")
def ib_list_nodes(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM ib_knowledge_nodes WHERE user_id=%s ORDER BY parent_id, sort_order, created_at",
            (uid,),
        ).fetchall()
    return {"ok": True, "builtin": IB_BUILTIN_ROOTS, "custom_nodes": [_ib_node_out(dict(r)) for r in rows]}


@router.post("/knowledge/nodes")
def ib_create_node(payload: IbNodeCreate, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    parent = (payload.parent_id or "").strip()
    title = (payload.title or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="title required")
    if parent and parent not in IB_BUILTIN_ROOT_IDS:
        with get_conn() as conn:
            p = conn.execute(
                "SELECT id FROM ib_knowledge_nodes WHERE user_id=%s AND id=%s", (uid, parent)
            ).fetchone()
        if not p:
            raise HTTPException(status_code=422, detail="parent node not found")
    now = _now()
    with get_conn() as conn:
        dup = conn.execute(
            "SELECT id FROM ib_knowledge_nodes WHERE user_id=%s AND parent_id=%s AND title=%s",
            (uid, parent, title),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=409, detail="same title under parent")
        m = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1)::int m FROM ib_knowledge_nodes WHERE user_id=%s AND parent_id=%s",
            (uid, parent),
        ).fetchone()
        nid = _uid()
        conn.execute(
            """INSERT INTO ib_knowledge_nodes
               (id,user_id,parent_id,title,sort_order,created_at,updated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (nid, uid, parent, title, int(m["m"]) + 1, now, now),
        )
        row = conn.execute("SELECT * FROM ib_knowledge_nodes WHERE id=%s", (nid,)).fetchone()
    return {"ok": True, "node": _ib_node_out(dict(row))}


@router.patch("/knowledge/nodes/{node_id}")
def ib_patch_node(node_id: str, payload: IbNodePatch, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    _ib_assert_editable(node_id)
    title = (payload.title or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="title required")
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM ib_knowledge_nodes WHERE user_id=%s AND id=%s", (uid, node_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="node not found")
        conn.execute(
            "UPDATE ib_knowledge_nodes SET title=%s, updated_at=%s WHERE user_id=%s AND id=%s",
            (title, _now(), uid, node_id),
        )
        out = conn.execute("SELECT * FROM ib_knowledge_nodes WHERE id=%s", (node_id,)).fetchone()
    return {"ok": True, "node": _ib_node_out(dict(out))}


@router.delete("/knowledge/nodes/{node_id}")
def ib_delete_node(node_id: str, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    _ib_assert_editable(node_id)
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM ib_knowledge_nodes WHERE user_id=%s AND id=%s", (uid, node_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="node not found")
        # 收集自身 + 所有后代，级联删笔记
        ids = [node_id]
        frontier = [node_id]
        while frontier:
            cur = frontier.pop()
            kids = conn.execute(
                "SELECT id FROM ib_knowledge_nodes WHERE user_id=%s AND parent_id=%s", (uid, cur)
            ).fetchall()
            for k in kids:
                ids.append(str(k["id"]))
                frontier.append(str(k["id"]))
        for nid in ids:
            conn.execute("DELETE FROM ib_knowledge_notes WHERE user_id=%s AND node_id=%s", (uid, nid))
            conn.execute("DELETE FROM ib_knowledge_nodes WHERE user_id=%s AND id=%s", (uid, nid))
    return {"ok": True, "deleted": len(ids)}


@router.get("/knowledge/notes")
def ib_get_note(node_id: str = "", xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    nid = (node_id or "").strip()
    if not nid:
        return {"node_id": nid, "body_md": "", "updated_at": ""}
    with get_conn() as conn:
        row = conn.execute(
            "SELECT node_id, body_md, updated_at FROM ib_knowledge_notes WHERE user_id=%s AND node_id=%s",
            (uid, nid),
        ).fetchone()
    if not row:
        return {"node_id": nid, "body_md": "", "updated_at": ""}
    return {
        "node_id": str(row["node_id"]),
        "body_md": str(row["body_md"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


@router.put("/knowledge/notes")
def ib_put_note(payload: IbNotePut, xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    user = require_module(xingce_session, "interview")
    uid = _user_id(user)
    nid = (payload.node_id or "").strip()
    if not nid:
        raise HTTPException(status_code=422, detail="node_id required")
    now = _now()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ib_knowledge_notes (user_id,node_id,body_md,updated_at)
               VALUES (%s,%s,%s,%s)
               ON CONFLICT (user_id,node_id) DO UPDATE SET
                 body_md=EXCLUDED.body_md, updated_at=EXCLUDED.updated_at""",
            (uid, nid, payload.body_md, now),
        )
        row = conn.execute(
            "SELECT node_id, body_md, updated_at FROM ib_knowledge_notes WHERE user_id=%s AND node_id=%s",
            (uid, nid),
        ).fetchone()
    return {
        "node_id": str(row["node_id"]),
        "body_md": str(row["body_md"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


# =========================== 引导训练（固定步骤，不调 AI） ===========================
# 三套固定脚本。key 用 theory_id；每步含 step_key/标题/引导问题/提示/参考要点
COACHING_SCRIPTS: dict[str, list[dict[str, str]]] = {
    "th_comprehensive": [
        {
            "step_key": "what", "step_title": "第一步 · 是什么",
            "guide_question": "这道题讲的是什么现象/观点？用一句话定性，并抓住关键词。",
            "hint": "先别急着讲道理。问自己：材料里反复出现的是哪个词？它是好事、坏事，还是要辩证看？",
            "reference": "表态定性：先亮明态度（肯定/否定/辩证），再点出关键词。例：这反映了……，本质上是……的体现，值得肯定/需要警惕/要辩证看待。",
        },
        {
            "step_key": "why", "step_title": "第二步 · 为什么",
            "guide_question": "从哪几个角度分析？试着说出意义或原因，至少 3 个角度。",
            "hint": "想不出角度就套万能分层：对群众、对政府、对社会/产业/文化/生态。补一句广东本地落点。",
            "reference": "多维拆解：按主体或维度分层（群众/政府/社会，或经济/文化/生态），每层一句意义+一句原因，最后落到广东实际。可到论证库「意义论证素材」看例子。",
        },
        {
            "step_key": "how", "step_title": "第三步 · 怎么做",
            "guide_question": "提出哪些对策？打算怎么收尾扣回主题？",
            "hint": "对策要「主体+动作+载体」，别只说加强重视。收尾回扣开头的关键词。",
            "reference": "对策收尾：每条对策写清谁来做、做什么、靠什么载体，3 条即可；结尾回扣主题升华。可到论证库「对策论证素材」「案例库」看例子。",
        },
    ],
    "th_planning": [
        {
            "step_key": "before", "step_title": "第一步 · 事前",
            "guide_question": "这件事开始前，你要准备什么？目标是什么、有哪些人和物要到位？",
            "hint": "从事前想起：明确目的→摸底调研→定方案→配人财物→通知提醒。别一上来讲流程。",
            "reference": "明确目的先行：先说清为什么办、要达到什么效果；再列筹备重点（调研、方案、人员、物资、宣传）。",
        },
        {
            "step_key": "during", "step_title": "第二步 · 事中",
            "guide_question": "执行中哪几个环节最关键？怎么把它们做扎实？",
            "hint": "挑 2-3 个重点环节展开，每个说清怎么做，别流水账从早报到晚。",
            "reference": "重点环节展开：抓关键节点（如报名、现场组织、服务保障），每个环节主体+动作+方式，体现条理和重点。",
        },
        {
            "step_key": "after", "step_title": "第三步 · 事后",
            "guide_question": "活动/任务结束后，还要做什么？怎么防止问题再发生？",
            "hint": "事后三件套：总结复盘、公示反馈、建长效机制。想一句应急兜底。",
            "reference": "收尾与长效：及时总结复盘、公开结果接受监督、形成制度长效；并预留应急预案兜底。",
        },
    ],
    "th_emergency": [
        {
            "step_key": "steady", "step_title": "第一步 · 定性质稳场面",
            "guide_question": "这是什么性质的突发情况？第一件事该做什么稳住局面？",
            "hint": "先控现场、稳情绪、保安全，别急着追责。人是第一位的。",
            "reference": "先稳场面：第一时间赶到/控制现场，安抚情绪、疏散导流、保障安全，防止事态扩大。",
        },
        {
            "step_key": "handle", "step_title": "第二步 · 分类处置",
            "guide_question": "核实情况后，你会分哪几路处理？",
            "hint": "先核实再分类，分清轻重缓急，一路救急、一路查因、一路沟通。",
            "reference": "核实分类处置：先了解核实真实情况，再按轻重缓急分类处理，同步做好沟通解释，避免次生问题。",
        },
        {
            "step_key": "after", "step_title": "第三步 · 善后长效",
            "guide_question": "事情处理完，后续怎么收尾、怎么防止再发生？",
            "hint": "善后三件事：回复群众、总结上报、完善制度堵漏洞。",
            "reference": "善后与防范：及时向群众/领导反馈结果，复盘总结、查明根源，完善制度流程防止再次发生。",
        },
    ],
}

# 非三类题型（人际/情景等）的兜底脚本
COACHING_SCRIPT_FALLBACK = COACHING_SCRIPTS["th_comprehensive"]


def _coaching_script(theory_id: str) -> list[dict[str, str]]:
    return COACHING_SCRIPTS.get(theory_id, COACHING_SCRIPT_FALLBACK)


@router.get("/coaching/scripts")
def coaching_scripts(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    """返回三套固定引导脚本（前端可缓存，纯预制不调 AI）。"""
    require_module(xingce_session, "interview")
    return {"ok": True, "scripts": COACHING_SCRIPTS}


@router.post("/coaching/start")
def coaching_start(
    payload: CoachingStartInput, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """开始一次引导训练：建一条 record + 按题型生成对应步骤。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    now = _now()
    with get_conn() as conn:
        q = conn.execute(
            "SELECT id, title, theory_id, source, tags, scene_tags, reference_outline, reference_answers, sample_answer, material FROM ib_questions WHERE id=%s",
            (payload.question_id,),
        ).fetchone()
        if not q:
            raise HTTPException(status_code=404, detail="题目不存在")
        # v8 新标准答案优先：reference_outline.steps[].points 拼成逐步示范，替代旧的串台 news 案例答案。
        new_answers: dict[int, str] = {}
        if q["reference_outline"]:
            try:
                outline = json.loads(q["reference_outline"])
                for st in outline.get("steps", []):
                    pts = st.get("points", [])
                    if pts:
                        new_answers[int(st.get("step_no"))] = "".join(
                            (p.rstrip("。") + "。") for p in pts
                        )
            except (ValueError, TypeError, AttributeError):
                new_answers = {}
        script = _coaching_script(str(q["theory_id"]))
        prompt_rows = conn.execute(
            """SELECT step_no, guide_question, hint, reference, model_answer, example_ids
               FROM ib_coaching_prompts
               WHERE question_id=%s AND version=%s AND is_active=1 ORDER BY step_no""",
            (payload.question_id, IB_PROMPT_VERSION),
        ).fetchall()
        prompt_map = {int(r["step_no"]): dict(r) for r in prompt_rows}
        rec_id = _uid()
        conn.execute(
            """INSERT INTO ib_coaching_records
               (id, user_id, question_id, question_title, theory_id, source, mode, status,
                total_steps, done_steps, time_spent_sec, created_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,'in_progress',%s,0,0,%s)""",
            (
                rec_id, uid, str(q["id"]), str(q["title"]), str(q["theory_id"]),
                str(q["source"] or "gd_real"), payload.mode, len(script), now,
            ),
        )
        step_rows = []
        for i, s in enumerate(script, start=1):
            p = prompt_map.get(i)
            guide = str(p["guide_question"]) if p and p.get("guide_question") else str(s["guide_question"])
            hint = str(p["hint"]) if p and p.get("hint") else str(s["hint"])
            ref = str(p["reference"]) if p and p.get("reference") else str(s["reference"])
            model_answer = str(p["model_answer"]) if p and p.get("model_answer") else ""
            if i in new_answers:  # v8 真题解析答案优先，避免旧版标签硬塞案例串台
                model_answer = new_answers[i]
            ex_ids = _loads(p["example_ids"], []) if p else []
            conn.execute(
                """INSERT INTO ib_coaching_steps
                   (id, record_id, user_id, step_no, step_key, step_title, guide_question, hint,
                    reference, model_answer, example_ids, my_answer, time_spent_sec, created_at, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'',0,%s,%s)""",
                (
                    _uid(), rec_id, uid, i, s["step_key"], s["step_title"],
                    guide, hint, ref, model_answer, json.dumps(ex_ids, ensure_ascii=False), now, now,
                ),
            )
            step_rows.append({
                "step_no": i,
                "step_key": s["step_key"],
                "step_title": s["step_title"],
                "guide_question": guide,
                "hint": hint,
                "reference": ref,
                "model_answer": model_answer,
                "my_answer": "",
                "time_spent_sec": 0,
                "example_ids": ex_ids,
            })
    return {
        "ok": True,
        "record_id": rec_id,
        "question": {
            "id": str(q["id"]),
            "title": str(q["title"]),
            "theory_id": str(q["theory_id"]),
            "source": str(q["source"] or "gd_real"),
            "tags_list": _loads(q["tags"], []),
            "scene_tags_list": _loads(q["scene_tags"], []),
            "reference_answers": _reference_answers(q),
            "material": _material(q),
        },
        "steps": step_rows,
    }


@router.get("/coaching/resume/{record_id}")
def coaching_resume(
    record_id: str, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """续练：取回一条已有记录的题目与步骤（含已作答内容），从断点继续。仅本人。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        rec = conn.execute(
            """SELECT id, question_id, question_title, theory_id, source, mode, status,
                      total_steps, done_steps, time_spent_sec
               FROM ib_coaching_records WHERE id=%s AND user_id=%s""",
            (record_id, uid),
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="训练记录不存在")
        q = conn.execute(
            "SELECT title, theory_id, source, tags, scene_tags, reference_answers, sample_answer, material FROM ib_questions WHERE id=%s",
            (rec["question_id"],),
        ).fetchone()
        step_rows = conn.execute(
            """SELECT step_no, step_key, step_title, guide_question, hint, reference, model_answer,
                      my_answer, time_spent_sec, example_ids
               FROM ib_coaching_steps WHERE record_id=%s AND user_id=%s ORDER BY step_no""",
            (record_id, uid),
        ).fetchall()
        steps = []
        for s in step_rows:
            d = dict(s)
            d["example_ids"] = _loads(s["example_ids"], [])
            d["my_answer"] = str(s["my_answer"] or "")
            d["reference"] = str(s["reference"] or "")
            d["model_answer"] = str(s["model_answer"] or "")
            steps.append(d)
        # 旧记录兜底：步骤没存示范答案时从提示词表补（不改库）
        _fill_model_answers(conn, str(rec["question_id"]), steps)
    # 断点 = 第一个还没作答的步骤；都写了则停在最后一步（供重述）
    resume_at = next((i for i, s in enumerate(steps) if not (s["my_answer"] or "").strip()), None)
    if resume_at is None:
        resume_at = max(len(steps) - 1, 0)
    return {
        "ok": True,
        "record_id": record_id,
        "status": str(rec["status"]),
        "resume_at": resume_at,
        "question": {
            "id": str(rec["question_id"]),
            "title": str(q["title"]) if q else str(rec["question_title"]),
            "theory_id": str(rec["theory_id"]),
            "source": str(rec["source"] or "gd_real"),
            "tags_list": _loads(q["tags"], []) if q else [],
            "scene_tags_list": _loads(q["scene_tags"], []) if q else [],
            "reference_answers": _reference_answers(q) if q else [],
            "material": _material(q) if q else "",
        },
        "steps": steps,
    }


@router.post("/coaching/step")
def coaching_step(
    payload: CoachingStepInput, record_id: str, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """提交/更新某一步的作答（含用时、引用的素材 id）。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    now = _now()
    with get_conn() as conn:
        rec = conn.execute(
            "SELECT id, status FROM ib_coaching_records WHERE id=%s AND user_id=%s",
            (record_id, uid),
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="训练记录不存在")
        cur = conn.execute(
            """SELECT my_answer FROM ib_coaching_steps
               WHERE record_id=%s AND step_no=%s AND user_id=%s""",
            (record_id, payload.step_no, uid),
        ).fetchone()
        if not cur:
            raise HTTPException(status_code=404, detail="步骤不存在")
        was_empty = not (cur["my_answer"] or "").strip()
        now_empty = not payload.my_answer.strip()
        conn.execute(
            """UPDATE ib_coaching_steps SET
                 my_answer=%s, time_spent_sec=%s, example_ids=%s, updated_at=%s
               WHERE record_id=%s AND step_no=%s AND user_id=%s""",
            (
                payload.my_answer, payload.time_spent_sec,
                json.dumps(payload.example_ids, ensure_ascii=False), now,
                record_id, payload.step_no, uid,
            ),
        )
        if was_empty and not now_empty:
            conn.execute(
                "UPDATE ib_coaching_records SET done_steps=done_steps+1 WHERE id=%s", (record_id,)
            )
        elif (not was_empty) and now_empty:
            conn.execute(
                "UPDATE ib_coaching_records SET done_steps=GREATEST(done_steps-1,0) WHERE id=%s",
                (record_id,),
            )
        conn.execute(
            "UPDATE ib_coaching_records SET time_spent_sec=time_spent_sec+%s WHERE id=%s",
            (payload.time_spent_sec, record_id),
        )
    return {"ok": True, "step_no": payload.step_no}


@router.post("/coaching/finish")
def coaching_finish(
    record_id: str, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """完成一次引导训练。AI 报告字段留空，日后可接。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    now = _now()
    with get_conn() as conn:
        rec = conn.execute(
            "SELECT id FROM ib_coaching_records WHERE id=%s AND user_id=%s", (record_id, uid)
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="训练记录不存在")
        conn.execute(
            "UPDATE ib_coaching_records SET status='finished', finished_at=%s WHERE id=%s",
            (now, record_id),
        )
    return {"ok": True, "finished_at": now}


@router.get("/coaching/records")
def coaching_records(
    limit: int = 50, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """训练记录列表（全部历史）；limit<=0 表示不限制，供「今日训练」按日期分组展示。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    sql = """SELECT id, question_id, question_title, theory_id, source, mode, status,
                    total_steps, done_steps, time_spent_sec, created_at, finished_at, ai_report
             FROM ib_coaching_records WHERE user_id=%s
             ORDER BY created_at DESC"""
    params: list[Any] = [uid]
    if limit > 0:
        sql += " LIMIT %s"
        params.append(limit)
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    records = []
    for r in rows:
        d = dict(r)
        d["created_at"] = str(d["created_at"] or "")
        d["has_diagnosis"] = bool(str(d.get("ai_report") or "").strip())
        d.pop("ai_report", None)  # 列表不带大段诊断正文，避免刷列表时拉冗余数据
        records.append(d)
    return {"ok": True, "records": records}


@router.get("/coaching/record/{record_id}")
def coaching_record_detail(
    record_id: str, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """单次训练详情：每一步的题目、引导、我的作答、参考要点、用时。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        rec = conn.execute(
            """SELECT id, question_id, question_title, theory_id, source, mode, status,
                      total_steps, done_steps, time_spent_sec, created_at, finished_at, ai_report
               FROM ib_coaching_records WHERE id=%s AND user_id=%s""",
            (record_id, uid),
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="训练记录不存在")
        steps = conn.execute(
            """SELECT step_no, step_key, step_title, guide_question, hint, reference, model_answer, example_ids,
                      my_answer, time_spent_sec, updated_at
               FROM ib_coaching_steps WHERE record_id=%s AND user_id=%s ORDER BY step_no""",
            (record_id, uid),
        ).fetchall()
        step_out = []
        for s in steps:
            d = dict(s)
            d["example_ids"] = _loads(s["example_ids"], [])
            d["model_answer"] = str(s["model_answer"] or "")
            step_out.append(d)
        # 旧记录兜底：步骤没存示范答案时从提示词表补（不改库）
        _fill_model_answers(conn, str(rec["question_id"]), step_out)
        q = conn.execute(
            "SELECT reference_answers, sample_answer FROM ib_questions WHERE id=%s",
            (str(rec["question_id"]),),
        ).fetchone()
        # 结构化问题清单：与 WorkBuddy 离线诊断、早晚报告共用（须在 with 内查）。
        issues_by_step: dict[int, list[dict[str, Any]]] = {}
        try:
            irows = conn.execute(
                """SELECT step_no, my_quote, issue, model_quote, issue_type, sort_order
                   FROM ib_coaching_issues WHERE record_id=%s ORDER BY step_no, sort_order""",
                (record_id,),
            ).fetchall()
            for ir in irows:
                issues_by_step.setdefault(int(ir["step_no"]), []).append({
                    "my_quote": str(ir["my_quote"] or ""),
                    "issue": str(ir["issue"] or ""),
                    "model_quote": str(ir["model_quote"] or ""),
                    "issue_type": str(ir["issue_type"] or ""),
                })
        except Exception:
            issues_by_step = {}
    script = _coaching_script(str(rec["theory_id"]))
    ref_map = {s["step_key"]: s["reference"] for s in script}
    # 渲染成「你的原句 → 问题 → 应该这么说」三栏对照，塞进 reference（前端已支持 pre-wrap）。
    for d in step_out:
        base_ref = str(d["reference"] or "") or ref_map.get(str(d["step_key"]), "")
        step_issues = issues_by_step.get(int(d["step_no"]), [])
        if step_issues:
            blocks = []
            should_parts = []
            for ix, it in enumerate(step_issues, 1):
                block = (
                    f"〔问题{ix}·{it['issue_type']}〕\n"
                    f"你的原句：{it['my_quote']}\n"
                    f"问题：{it['issue']}\n"
                    f"应该这么说：{it['model_quote']}"
                )
                blocks.append(block)
                should_parts.append(it["model_quote"])
            # 示范原文 = 本步「应该这么说」逐条拼接（与上方逐条完全同源，不再另取一套）
            model_full = "\n".join(should_parts)
            my_full = str(d.get("my_answer") or "").strip()
            compare_block = (
                "══════ 本步完整原文对照 ══════\n"
                f"【你的原文】\n{my_full if my_full else '（未作答）'}\n\n"
                f"【示范原文】\n{model_full}"
            )
            d["reference"] = "\n\n".join(blocks) + "\n\n\n" + compare_block
            d["model_answer"] = "\n\n".join(should_parts)
        d["issues"] = step_issues
    # 末尾总结：总评一句 + 本次问题标签 + 下次记住一句（与诊断/issues 同源）
    def _first_sentence(text, maxlen=140):
        text = str(text or "").strip()
        for sep in ("。", "；", "\n"):
            i = text.find(sep)
            if 0 < i <= maxlen:
                return text[:i + 1]
        return text[:maxlen]

    report_text = str(rec["ai_report"] or "")
    overall = ""
    next_tip = ""
    if "【总评】" in report_text:
        overall = _first_sentence(report_text.split("【总评】", 1)[1])
    if "【下一步怎么做】" in report_text:
        _nx = report_text.split("【下一步怎么做】", 1)[1].strip()
        _cut = _nx.find("；")
        if _cut < 0: _cut = _nx.find("。")
        next_tip = _nx[:_cut + 1] if _cut > 0 else _nx[:140]
    tags = []
    for _sn, _issues in issues_by_step.items():
        for _it in _issues:
            t = str(_it.get("issue_type") or "").strip()
            if t and t not in tags:
                tags.append(t)

    result = dict(rec)
    result["steps"] = step_out
    result["issues_by_step"] = issues_by_step
    result["full_answer"] = _compose_full_answer(step_out)
    result["diagnosis_text"] = str(rec["ai_report"] or "")
    result["reference_answers"] = _reference_answers(q) if q else []
    result["summary"] = {"overall": overall, "tags": tags, "next": next_tip}
    _tag_line = "  ·  ".join(tags) if tags else "无明显集中问题"
    result["summary_text"] = (
        "总评　" + (overall or "本次已作答") + "\n\n"
        "本次问题　" + _tag_line + "\n\n"
        "下次记住　" + (next_tip or "每步展开成完整句子再作答")
    )
    return {"ok": True, "record": result}


@router.delete("/coaching/record/{record_id}")
def delete_coaching_record(
    record_id: str, xingce_session: Optional[str] = Cookie(default=None)
) -> dict[str, Any]:
    """删除自己的训练记录；作答步骤一并清理，其他人记录不可删。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        rec = conn.execute(
            "SELECT id FROM ib_coaching_records WHERE id=%s AND user_id=%s",
            (record_id, uid),
        ).fetchone()
        if not rec:
            raise HTTPException(status_code=404, detail="训练记录不存在")
        conn.execute(
            "DELETE FROM ib_coaching_steps WHERE record_id=%s AND user_id=%s",
            (record_id, uid),
        )
        conn.execute(
            "DELETE FROM ib_coaching_records WHERE id=%s AND user_id=%s",
            (record_id, uid),
        )
        conn.commit()
    return {"ok": True}


@router.post("/coaching/records/batch-delete")
def batch_delete_coaching_records(
    payload: CoachingBatchDeleteInput,
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """批量删除自己的训练记录；作答步骤一并清理，只删属于当前用户的，其他人的 id 忽略。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    ids = list(dict.fromkeys([s for s in (str(x).strip() for x in payload.record_ids) if s]))
    if not ids:
        return {"ok": True, "deleted": 0}
    placeholders = ",".join(["%s"] * len(ids))
    with get_conn() as conn:
        owned = conn.execute(
            f"SELECT id FROM ib_coaching_records WHERE user_id=%s AND id IN ({placeholders})",
            [uid, *ids],
        ).fetchall()
        owned_ids = [r["id"] for r in owned]
        if owned_ids:
            owned_ph = ",".join(["%s"] * len(owned_ids))
            conn.execute(
                f"DELETE FROM ib_coaching_steps WHERE user_id=%s AND record_id IN ({owned_ph})",
                [uid, *owned_ids],
            )
            conn.execute(
                f"DELETE FROM ib_coaching_records WHERE user_id=%s AND id IN ({owned_ph})",
                [uid, *owned_ids],
            )
            conn.commit()
    return {"ok": True, "deleted": len(owned_ids)}


# --------------------------- 会议纪要留存 ---------------------------
MEETING_DOC_DIR = DATA_DIR / "interview" / "meeting_docs"
_MEETING_ALLOWED_EXT = {".txt", ".md", ".markdown", ".docx"}
_MEETING_MAX_BYTES = 20 * 1024 * 1024  # 20MB


def _extract_meeting_text(data: bytes, ext: str) -> str:
    """从上传文件提取纯文本。docx 用 python-docx；txt/md 按 utf-8→gb18030 尝试解码。"""
    ext = ext.lower()
    if ext in (".txt", ".md", ".markdown"):
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
    if ext == ".docx":
        try:
            from docx import Document
        except ImportError:
            raise HTTPException(status_code=500, detail="服务器缺少 docx 解析库")
        try:
            doc = Document(io.BytesIO(data))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Word 文档解析失败：{exc}")
        parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
    raise HTTPException(status_code=400, detail="仅支持 .docx / .txt / .md 文件")


@router.post("/meeting-docs/upload")
async def upload_meeting_doc(
    file: UploadFile = File(...),
    title: str = Form(""),
    meeting_date: str = Form(""),
    source_name: str = Form(""),
    note: str = Form(""),
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """上传腾讯会议导出的纪要文档，提取正文留存。AI 分析字段先留空。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    raw_name = file.filename or "untitled"
    ext = Path(raw_name).suffix.lower()
    if ext not in _MEETING_ALLOWED_EXT:
        raise HTTPException(status_code=400, detail="仅支持 .docx / .txt / .md 文件")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="文件为空")
    if len(data) > _MEETING_MAX_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 20MB")
    content_text = _extract_meeting_text(data, ext)
    now = _now()
    doc_id = _uid()
    user_dir = MEETING_DOC_DIR / uid
    user_dir.mkdir(parents=True, exist_ok=True)
    rel_path = f"{uid}/{doc_id}{ext}"
    (MEETING_DOC_DIR / rel_path).write_bytes(data)
    safe_title = (title or "").strip() or Path(raw_name).stem
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ib_meeting_docs
               (id, user_id, title, meeting_date, source_name, file_name, file_ext, file_path,
                size_bytes, content_text, note, ai_report, ai_status, created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '', 'pending', %s, %s)""",
            (doc_id, uid, safe_title, meeting_date.strip(), source_name.strip(), raw_name,
             ext.lstrip("."), rel_path, len(data), content_text, note.strip(), now, now),
        )
        conn.commit()
    return {
        "ok": True,
        "id": doc_id,
        "title": safe_title,
        "char_count": len(content_text),
        "created_at": now,
    }


@router.post("/chat-docs")
def create_chat_doc(
    payload: ChatDocInput,
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """保存粘贴的聊天记录（纯文本），与会议纪要共用一张表，doc_type=chat。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    content = payload.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="聊天内容不能为空")
    now = _now()
    doc_id = _uid()
    safe_title = (payload.title or "").strip() or "聊天记录"
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO ib_meeting_docs
               (id, user_id, title, meeting_date, source_name, file_name, file_ext, file_path,
                size_bytes, content_text, note, ai_report, ai_status, doc_type, created_at, updated_at)
               VALUES (%s, %s, %s, %s, %s, '', '', '', %s, %s, '', '', 'pending', 'chat', %s, %s)""",
            (doc_id, uid, safe_title, payload.chat_date.strip(), "聊天记录",
             len(content.encode("utf-8")), content, now, now),
        )
        conn.commit()
    return {
        "ok": True,
        "id": doc_id,
        "title": safe_title,
        "char_count": len(content),
        "created_at": now,
    }


@router.get("/meeting-docs")
def list_meeting_docs(
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """列出当前用户的会议纪要（不含全文，正文按需取详情）。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, title, meeting_date, source_name, file_name, file_ext, size_bytes,
                      length(content_text)::int char_count, left(content_text, 120) excerpt,
                      note, ai_status, doc_type, created_at, updated_at
               FROM ib_meeting_docs WHERE user_id=%s
               ORDER BY created_at DESC""",
            (uid,),
        ).fetchall()
    return {"ok": True, "docs": [dict(r) for r in rows]}


@router.get("/meeting-docs/{doc_id}")
def get_meeting_doc(
    doc_id: str,
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """取单篇纪要全文（仅本人）。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM ib_meeting_docs WHERE id=%s AND user_id=%s",
            (doc_id, uid),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="纪要不存在")
    d = dict(row)
    d["char_count"] = len(str(d.get("content_text") or ""))
    return {"ok": True, "doc": d}


@router.delete("/meeting-docs/{doc_id}")
def delete_meeting_doc(
    doc_id: str,
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """删除纪要记录与源文件（仅本人）。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        row = conn.execute(
            "SELECT file_path FROM ib_meeting_docs WHERE id=%s AND user_id=%s",
            (doc_id, uid),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="纪要不存在")
        conn.execute("DELETE FROM ib_meeting_docs WHERE id=%s AND user_id=%s", (doc_id, uid))
        conn.commit()
    path = MEETING_DOC_DIR / str(row["file_path"])
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return {"ok": True}


# --------------------------- 前端操作留痕 ---------------------------
class ActivityEventInput(BaseModel):
    event_type: str = Field(min_length=1, max_length=64)
    event_data: dict[str, Any] = Field(default_factory=dict)
    occurred_at: str = Field(default="", max_length=40)


class ActivityBatchInput(BaseModel):
    events: list[ActivityEventInput] = Field(default_factory=list)


@router.post("/activity/events")
def track_activity_events(
    payload: ActivityBatchInput,
    xingce_session: Optional[str] = Cookie(default=None),
) -> dict[str, Any]:
    """前端埋点批量写入。单条也走这个接口（events 传一个）。失败不影响主流程。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    if not uid or not payload.events:
        return {"ok": True, "written": 0}
    written = 0
    with get_conn() as conn:
        for e in payload.events[:100]:  # 单次上限，防刷
            conn.execute(
                """INSERT INTO ib_activity_events (id, user_id, event_type, event_data, created_at)
                   VALUES (%s, %s, %s, %s, %s)""",
                (
                    _uid(), uid, e.event_type[:64],
                    json.dumps(e.event_data or {}, ensure_ascii=False),
                    e.occurred_at or _now(),
                ),
            )
            written += 1
        conn.commit()
    return {"ok": True, "written": written}


@router.get("/learning-path")
def learning_path(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    """学习路径进度汇总：三阶段真实数据，供前端「学习路径」tab 展示。只读，不写库。"""
    uid = _user_id(require_module(xingce_session, "interview"))
    with get_conn() as conn:
        # ---- 阶段1：打基础（理论笔记 + 例证库 + 题型掌握度）----
        node_total = conn.execute("SELECT COUNT(*)::int c FROM ib_knowledge_nodes WHERE user_id=%s", (uid,)).fetchone()["c"]
        note_cnt = conn.execute("SELECT COUNT(*)::int c FROM ib_knowledge_notes WHERE user_id=%s", (uid,)).fetchone()["c"]
        # 有笔记的节点去重数（一个节点可能多条笔记历史，但实际按节点覆盖算）
        noted_nodes = conn.execute(
            "SELECT COUNT(DISTINCT node_id)::int c FROM ib_knowledge_notes WHERE user_id=%s", (uid,)
        ).fetchone()["c"]
        arg_bank_cnt = conn.execute("SELECT COUNT(*)::int c FROM ib_argument_bank").fetchone()["c"]
        corpus_cnt = conn.execute("SELECT COUNT(*)::int c FROM ib_corpus WHERE is_verified=1").fetchone()["c"]
        mastery_rows = conn.execute(
            """SELECT id, question_type, mastery_level FROM ib_theory_modules
               ORDER BY sort_order"""
        ).fetchall()
        mastery_done = sum(1 for r in mastery_rows if int(r["mastery_level"] or 0) > 0)
        mastery_sum = sum(int(r["mastery_level"] or 0) for r in mastery_rows)
        theory_total = len(mastery_rows)
        # 真正"练会"的题型：有 finished 记录且三步作答合计≥180字。
        # 主观脱拐等级、现成笔记都不算掌握——只有真刀真枪答出来才算。
        qualified = conn.execute(
            """SELECT r.question_id, q.theory_id,
                      SUM(CHAR_LENGTH(s.my_answer)) total_chars, COUNT(s.step_no) step_cnt
               FROM ib_coaching_records r
               JOIN ib_questions q ON q.id = r.question_id
               JOIN ib_coaching_steps s ON s.record_id = r.id
               WHERE r.user_id=%s AND r.status='finished'
               GROUP BY r.question_id, q.theory_id""",
            (uid,),
        ).fetchall()
        passed_theories = {
            str(x["theory_id"]) for x in qualified
            if int(x["total_chars"] or 0) >= 180 and int(x["step_cnt"] or 0) >= 3
        }
        passed_count = len(passed_theories)

        # ---- 阶段2：练起来（已练题 + 复盘 + 三题型覆盖率）----
        bank_by_theory = conn.execute(
            "SELECT theory_id, COUNT(*)::int n FROM ib_questions WHERE status='active' GROUP BY theory_id"
        ).fetchall()
        bank_map = {str(r["theory_id"]): int(r["n"]) for r in bank_by_theory}
        trained_by_theory = conn.execute(
            """SELECT q.theory_id, COUNT(DISTINCT r.question_id)::int n
               FROM ib_coaching_records r JOIN ib_questions q ON q.id=r.question_id
               WHERE r.user_id=%s GROUP BY q.theory_id""",
            (uid,),
        ).fetchall()
        trained_map = {str(r["theory_id"]): int(r["n"]) for r in trained_by_theory}
        coverage = []
        for th, total_n in bank_map.items():
            tn = trained_map.get(th, 0)
            coverage.append({
                "theory_id": th,
                "bank_count": total_n,
                "trained_count": tn,
                "coverage_pct": round(tn / total_n * 100, 1) if total_n else 0.0,
            })
        coverage.sort(key=lambda x: x["coverage_pct"])
        question_total = conn.execute("SELECT COUNT(*)::int c FROM ib_questions WHERE status='active'").fetchone()["c"]
        practiced_q = conn.execute(
            "SELECT COUNT(DISTINCT question_id)::int c FROM ib_coaching_records WHERE user_id=%s", (uid,)
        ).fetchone()["c"]
        review_cnt = conn.execute(
            """SELECT COUNT(*)::int c FROM ib_coaching_records
               WHERE user_id=%s AND status='finished' AND ai_report IS NOT NULL AND ai_report<>''""",
            (uid,),
        ).fetchone()["c"]

        # ---- 阶段3：突击（解锁条件 + 最弱题型 + 限时套题占位）----
        UNLOCK_AT = 10
        weakest = coverage[0]["theory_id"] if coverage else ""
        weakest_title = ""
        if weakest:
            wr = conn.execute(
                "SELECT question_type FROM ib_theory_modules WHERE id=%s", (weakest,)
            ).fetchone()
            weakest_title = str(wr["question_type"]) if wr else weakest

    # ---- 各阶段进度百分比 ----
    def pct(n: int, d: int) -> int:
        return min(100, round(n / d * 100)) if d else 0

    p1 = pct(mastery_sum, theory_total * 2)  # 每题型满分2级（0/1/2三档），按脱拐等级算真实掌握度
    p2 = pct(practiced_q, question_total)
    unlocked = practiced_q >= UNLOCK_AT
    p3 = 100 if unlocked else pct(practiced_q, UNLOCK_AT)

    return {
        "ok": True,
        "overall": round((p1 + p2 + p3) / 3),
        "stages": {
            "foundation": {
                "name": "打基础",
                "status": "active" if p1 < 100 else "done",
                "progress_pct": p1,
                "node_total": node_total,
                "noted_nodes": noted_nodes,
                "note_count": note_cnt,
                "argument_bank_count": arg_bank_cnt,
                "corpus_count": corpus_cnt,
                "example_total": arg_bank_cnt + corpus_cnt,
                "passed_theory_count": passed_count,
                "pass_threshold_chars": 180,
                "mastery_done": mastery_done,
                "mastery_sum": mastery_sum,
                "theory_total": theory_total,
                "note_count": note_cnt,
                "note_count_info": f"笔记 {note_cnt} 条仅供参考，不计入进度",
                "target_tab": "knowledge",
            },
            "practice": {
                "name": "练起来",
                "status": "active" if practiced_q > 0 else "locked",
                "progress_pct": p2,
                "practiced": practiced_q,
                "question_total": question_total,
                "review_count": review_cnt,
                "coverage": coverage,
                "target_tab": "practice",
            },
            "sprint": {
                "name": "突击",
                "status": "unlocked" if unlocked else "locked",
                "progress_pct": p3,
                "unlock_at": UNLOCK_AT,
                "practiced": practiced_q,
                "weakest_theory_id": weakest,
                "weakest_theory_title": weakest_title,
                "timed_sets": 0,
                "target_tab": "practice",
            },
        },
    }


@router.get("/answer-breakdown")
def answer_breakdown(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    """答题拆解卡：按题型返回每步「填什么/套用句式/常见坑」。WorkBuddy 离线生成，网页只读。"""
    require_module(xingce_session, "interview")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT theory_id, step_no, step_title, fill_in, template, pitfalls
               FROM ib_answer_breakdown ORDER BY theory_id, step_no"""
        ).fetchall()
    by_theory: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        d = dict(r)
        by_theory.setdefault(str(d["theory_id"]), []).append({
            "step_no": int(d["step_no"]),
            "step_title": str(d["step_title"]),
            "fill_in": str(d["fill_in"]),
            "template": str(d["template"]),
            "pitfalls": str(d["pitfalls"]),
        })
    return {"ok": True, "breakdown": by_theory}


# --------------------------- 备考资料（只读下载） ---------------------------
REFERENCE_DIR = DATA_DIR / "interview" / "references"
_REFERENCE_MANIFEST = REFERENCE_DIR / "manifest.json"
_REFERENCE_MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "doc": "application/msword",
}


def _load_references() -> list[dict[str, Any]]:
    """读取资料清单；文件缺失或损坏时返回空列表，不影响工作台其它功能。"""
    try:
        with _REFERENCE_MANIFEST.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    items = data.get("items") if isinstance(data, dict) else []
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


@router.get("/references")
def list_references(xingce_session: Optional[str] = Cookie(default=None)) -> dict[str, Any]:
    """列出可下载的备考资料（全局共享，仅只读元数据）。"""
    require_module(xingce_session, "interview")
    items = sorted(
        _load_references(),
        key=lambda i: (i.get("sort_order") or 0, str(i.get("id") or "")),
    )
    docs = [
        {
            "id": str(i.get("id") or ""),
            "title": str(i.get("title") or ""),
            "ext": str(i.get("ext") or ""),
            "size_bytes": int(i.get("size_bytes") or 0),
        }
        for i in items
        if str(i.get("id") or "") and str(i.get("title") or "")
    ]
    return {"ok": True, "docs": docs}


@router.get("/references/{ref_id}/download")
def download_reference(
    ref_id: str,
    xingce_session: Optional[str] = Cookie(default=None),
):
    """下载指定备考资料。id 走清单白名单，防止目录穿越；强制 attachment 不在线打开。"""
    require_module(xingce_session, "interview")
    item = next(
        (i for i in _load_references() if str(i.get("id") or "") == ref_id),
        None,
    )
    if not item:
        raise HTTPException(status_code=404, detail="资料不存在")

    file_name = str(item.get("file_name") or "")
    # 白名单：只允许清单里登记的文件名，杜绝 "../" 之类路径穿越
    allowed = {str(i.get("file_name") or "") for i in _load_references()}
    if not file_name or "/" in file_name or "\\" in file_name or file_name not in allowed:
        raise HTTPException(status_code=400, detail="非法文件名")

    path = REFERENCE_DIR / file_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="资料文件缺失")

    title = str(item.get("title") or Path(file_name).stem)
    ext = str(item.get("ext") or Path(file_name).suffix.lstrip(".")).lower()
    download_name = title if title.lower().endswith(f".{ext}") else f"{title}.{ext}"
    media_type = _REFERENCE_MEDIA.get(ext, "application/octet-stream")
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=download_name,
        content_disposition_type="attachment",
    )
