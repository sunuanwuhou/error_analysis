"""提分面试系统 MCP Server（FastMCP stdio）。
运行在主机 Python，通过 docker exec 调用容器内 ib_mcp_helper.py 读写同一个 Postgres。
不暴露数据库端口、不改现有容器。工具对应设计文档 mcp_server.py 的四个能力。
"""
from __future__ import annotations

import json
import os
import subprocess

from mcp.server.fastmcp import FastMCP

CONTAINER = os.getenv("IB_APP_CONTAINER", "xingce_v3_app")
HELPER = "/app/scripts/ib_mcp_helper.py"

mcp = FastMCP("interview-boost")


def _run(action: str, args: dict) -> dict:
    payload = json.dumps(args, ensure_ascii=False)
    cmd = ["docker", "exec", "-e", "PYTHONPATH=/app", CONTAINER, "python", HELPER, action, payload]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=30,
            encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        return {"ok": False, "error": "docker 命令不可用，请确认 Docker 在 PATH 中"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "docker exec 超时"}
    out = (proc.stdout or "").strip()
    if not out:
        return {"ok": False, "error": f"helper 无输出: {(proc.stderr or '')[:300]}"}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"ok": False, "error": f"helper 返回非 JSON: {out[:300]}"}


@mcp.tool()
def get_system_context() -> str:
    """读取合法受控标签池与王牌案例代号，作为 AI 提炼素材与批改的严格边界。
    在任何需要生成标签或点评前先调用本工具，禁止自造标签。"""
    result = _run("get_system_context", {})
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def save_corpus_item(
    category: str = "gd_case",
    short_code: str = "",
    memory_hint: str = "",
    content: str = "",
    tags_json: str = "[]",
    is_verified: int = 0,
) -> str:
    """写入一条论证素材到弹药库。
    is_verified=0 进晨间暂存区待人工审核（定时巡检用）；=1 正式入库（人工确认/同侪偷师用）。
    short_code 为 8 字内草稿纸速记代号，按它幂等去重。tags_json 为标签名数组字符串。"""
    result = _run("save_corpus_item", {
        "category": category,
        "short_code": short_code,
        "memory_hint": memory_hint,
        "content": content,
        "tags": tags_json,
        "is_verified": is_verified,
    })
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def save_meeting_review_result(
    question_title: str,
    my_clean_answer: str = "",
    ai_diagnosis_markdown: str = "",
    decision_score: int = 0,
    suggested_proficiency: str = "yellow_normal",
    tags_json: str = "[]",
) -> str:
    """把会议纪要 AI 解析/批改结果写回复盘看板。
    自动合并最近 2 小时内状态为 prepared 的战前提纲记录（若无则新建盲测记录）。
    question_title 需与题库题干匹配。suggested_proficiency 取 red_weak/yellow_normal/green_mastered。"""
    result = _run("save_meeting_review", {
        "question_title": question_title,
        "my_clean_answer": my_clean_answer,
        "ai_diagnosis_markdown": ai_diagnosis_markdown,
        "decision_score": decision_score,
        "suggested_proficiency": suggested_proficiency,
        "tags_json": tags_json,
    })
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def query_weak_questions(limit: int = 10) -> str:
    """检索红/黄错题池（附标杆提纲），供桌面端或微信远程随时抽题复习。"""
    result = _run("query_weak", {"limit": limit})
    return json.dumps(result, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
