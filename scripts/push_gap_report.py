#!/usr/bin/env python3
"""把最新的未推送学习报告推送到微信（个人微信，免费通道）。

通道（默认 serverchan = Server酱 Turbo 免费版，每天 5 条）：
  - serverchan: URL https://sctapi.ftqq.com/{SENDKEY}.send，POST title/desp，成功判定 code==0
    SendKey 读取优先级：环境变量 SERVERCHAN_KEY > data/interview/push_sendkey.txt
  - pushplus（可选）: token 读取 PUSHPLUS_TOKEN > data/interview/push_token.txt

推送成功后把 ib_gap_reports 标记为 pushed=1，避免重复推送。

用法（容器内）：
  python //app/scripts/push_gap_report.py --dry-run          # 只打印文案，不真推、不改状态
  python //app/scripts/push_gap_report.py --slot evening     # 真推晚报
  python //app/scripts/push_gap_report.py --channel pushplus # 改用 PushPlus 通道
  python //app/scripts/push_gap_report.py --force-push-id ID # 指定某条报告重推
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SENDKEY_FILE = ROOT / "data" / "interview" / "push_sendkey.txt"   # Server酱（默认，免费）
TOKEN_FILE = ROOT / "data" / "interview" / "push_token.txt"      # PushPlus（可选）
PUSHPLUS_URL = "https://www.pushplus.plus/send"


def get_key(channel: str) -> str:
    if channel == "serverchan":
        env = os.getenv("SERVERCHAN_KEY", "").strip()
        if env:
            return env
        if SENDKEY_FILE.exists():
            return SENDKEY_FILE.read_text(encoding="utf-8").strip()
        return ""
    env = os.getenv("PUSHPLUS_TOKEN", "").strip()
    if env:
        return env
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    return ""


def _http_json(url: str, data: bytes, content_type: str) -> dict:
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": content_type}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def push(key: str, title: str, content: str, channel: str) -> dict:
    if channel == "serverchan":
        body = urllib.parse.urlencode({"title": title, "desp": content}).encode("utf-8")
        url = f"https://sctapi.ftqq.com/{key}.send"
        return _http_json(url, body, "application/x-www-form-urlencoded")
    body = json.dumps({
        "token": key, "title": title, "content": content,
        "template": "txt", "channel": "wechat",
    }, ensure_ascii=False).encode("utf-8")
    return _http_json(PUSHPLUS_URL, body, "application/json")


def is_success(res: dict, channel: str) -> bool:
    if channel == "serverchan":
        return str(res.get("code")) == "0"
    return res.get("code") == 200


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-push-id", default="", help="指定报告 id 重推")
    ap.add_argument("--slot", choices=["morning", "evening"], default="", help="只推指定时段的未推送报告")
    ap.add_argument("--title", default="", help="推送标题；不填则按时段自动生成")
    ap.add_argument("--channel", choices=["serverchan", "pushplus"], default="serverchan",
                    help="推送通道，默认 serverchan（免费）")
    args = ap.parse_args()

    slot_title = {"morning": "面试学习早报 · 8:00", "evening": "面试学习晚报 · 20:00"}
    title = args.title or slot_title.get(args.slot, "面试学习报告")

    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            if args.force_push_id:
                cur.execute("SELECT * FROM ib_gap_reports WHERE id=%s", (args.force_push_id,))
            elif args.slot:
                cur.execute(
                    """SELECT * FROM ib_gap_reports WHERE pushed=0 AND report_slot=%s
                       AND COALESCE(report_text,'')<>''
                       ORDER BY period_start DESC, created_at DESC LIMIT 1""",
                    (args.slot,),
                )
            else:
                cur.execute(
                    """SELECT * FROM ib_gap_reports WHERE pushed=0 AND COALESCE(report_text,'')<>''
                       ORDER BY created_at DESC LIMIT 1"""
                )
            row = cur.fetchone()
            if not row:
                print(json.dumps({"skipped": "no_pending_report", "slot": args.slot}, ensure_ascii=False))
                return
            rid = str(row["id"])
            report_text = str(row["report_text"] or "")
            period = f"{row['period_start']} ~ {row['period_end']}"

    content = f"{report_text}\n\n（统计区间：{period}）"

    if args.dry_run:
        print("==== DRY RUN · 不推送、不改状态 ====")
        print("通道:", args.channel)
        print("标题:", title)
        print("正文:")
        print(content)
        return

    key = get_key(args.channel)
    if not key:
        hint = ("把 Server酱 SendKey 写入 data/interview/push_sendkey.txt 或设 SERVERCHAN_KEY 环境变量"
                if args.channel == "serverchan"
                else "把 PushPlus token 写入 data/interview/push_token.txt 或设 PUSHPLUS_TOKEN 环境变量")
        print(json.dumps({"error": "no_key", "channel": args.channel, "hint": hint}, ensure_ascii=False))
        return

    try:
        res = push(key, title, content, args.channel)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(json.dumps({"error": "push_failed", "detail": str(exc)}, ensure_ascii=False))
        return

    if not is_success(res, args.channel):
        print(json.dumps({"error": "push_rejected", "channel": args.channel, "response": res},
                         ensure_ascii=False, default=str))
        return

    with psycopg.connect(POSTGRES_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE ib_gap_reports SET pushed=1, pushed_at=%s WHERE id=%s",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), rid),
            )
        conn.commit()

    print(json.dumps({"ok": True, "id": rid, "response": res}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
