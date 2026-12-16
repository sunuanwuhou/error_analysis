#!/usr/bin/env python3
"""按用户克隆树形知识库的种子 md，带编辑保护与旧节点迁移。

树结构（v2 · 方法论与论证库分家）：
  1 广东考情 / 2 三个题 / 3 方法论 / 4 论证库

- 一级内置节点不写 nodes 表，笔记 node_id 固定为 base（笔记表按 user_id+node_id 隔离）。
- 二级种子节点按用户克隆，node_id = base + '__' + uid8（nodes.id 是全局主键）。
- 父节点指向内置一级 id，前端靠 parent_id 挂载。
- 编辑保护：笔记内容 != 种子内容视为用户编辑过，跳过；--force 才覆盖。
- 旧节点迁移：重构前的 5 个论证库节点（cause/meaning/counter/method/quote）会被删除；
  若用户编辑过其笔记，内容追加到映射的新节点笔记顶部「## 我的补充」段，不丢。
- 幂等：重复运行不产生重复数据。

运行：
  docker exec -e PYTHONPATH=/app -w /app xingce_v3_app python scripts/seed_ib_knowledge_md.py
  docker exec -e PYTHONPATH=/app -w /app xingce_v3_app python scripts/seed_ib_knowledge_md.py --force
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.database import POSTGRES_DSN  # noqa: E402

MD_DIR = Path(__file__).resolve().parents[1] / "data" / "interview" / "knowledge_md"

# node_base -> (标题, 父节点id, 排序)；父节点为空表示一级内置节点（笔记 node_id 用 base 本身）
SEED_NODES = [
    ("ib-kn-exam",        "广东考情",       "",             0),
    ("ib-kn-t-analysis",  "综合分析",       "ib-kn-topics", 0),
    ("ib-kn-t-org",       "组织管理",       "ib-kn-topics", 1),
    ("ib-kn-t-solve",     "问题解决",       "ib-kn-topics", 2),
    ("ib-kn-m-ways",      "五种论证方法",   "ib-kn-method", 0),
    ("ib-kn-m-angles",    "找点角度速查",   "ib-kn-method", 1),
    ("ib-kn-m-frame",     "表态与拆题",     "ib-kn-method", 2),
    ("ib-kn-a-cases",     "广东本土案例库", "ib-kn-args",   0),
    ("ib-kn-a-policy",    "政策话语库",     "ib-kn-args",   1),
    ("ib-kn-a-quotes",    "金句名言库",     "ib-kn-args",   2),
    ("ib-kn-a-themes",    "主题素材库",     "ib-kn-args",   3),
    ("ib-kn-a-benefit",   "意义论证素材",   "ib-kn-args",   4),
    ("ib-kn-a-action",    "对策论证素材",   "ib-kn-args",   5),
    ("ib-kn-a-topics",    "话题应答速查表", "ib-kn-args",   6),
]

# 重构前的旧论证库节点 base -> (迁移到新节点 base, 旧种子 md 文件名)
OLD_NODES = {
    "ib-kn-a-cause":   ("ib-kn-m-angles", "ib-kn-a-cause.md"),
    "ib-kn-a-meaning": ("ib-kn-m-angles", "ib-kn-a-meaning.md"),
    "ib-kn-a-counter": ("ib-kn-m-angles", "ib-kn-a-counter.md"),
    "ib-kn-a-method":  ("ib-kn-m-ways",   "ib-kn-a-method.md"),
    "ib-kn-a-quote":   ("ib-kn-a-quotes", "ib-kn-a-quote.md"),
}


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def main() -> None:
    force = "--force" in sys.argv
    seed_md: dict[str, str] = {}
    for base, _title, _parent, _sort in SEED_NODES:
        p = MD_DIR / f"{base}.md"
        if not p.exists():
            print(f"[FATAL] 缺少种子 md: {p}")
            sys.exit(1)
        seed_md[base] = p.read_text(encoding="utf-8")

    # 旧种子内容（用于判断是否被编辑）
    old_seed: dict[str, str] = {}
    for _base, (_newbase, mdname) in OLD_NODES.items():
        p = MD_DIR / mdname
        if p.exists():
            old_seed[mdname] = p.read_text(encoding="utf-8")

    stats = {
        "nodes_new": 0, "notes_new": 0, "notes_refreshed": 0,
        "notes_skipped_edited": 0, "old_nodes_removed": 0,
        "user_notes_migrated": 0, "users": 0,
    }
    with psycopg.connect(POSTGRES_DSN, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            users = cur.execute("SELECT id, username FROM users ORDER BY created_at").fetchall()
            for u in users:
                uid = u["id"]
                uid8 = uid[:8]
                stats["users"] += 1

                # ---- 1. 迁移并删除旧节点 ----
                migrated: dict[str, list[str]] = {}  # newbase -> [用户编辑内容]
                for old_base, (newbase, mdname) in OLD_NODES.items():
                    old_nid = f"{old_base}__{uid8}"
                    r = cur.execute(
                        "SELECT body_md FROM ib_knowledge_notes WHERE user_id=%s AND node_id=%s",
                        (uid, old_nid),
                    ).fetchone()
                    if r and r["body_md"]:
                        seed = old_seed.get(mdname, "")
                        if r["body_md"] != seed:
                            migrated.setdefault(newbase, []).append(
                                f"## 我的补充（旧「{old_base}」节点，重构前手动编辑）\n\n{r['body_md']}"
                            )
                            stats["user_notes_migrated"] += 1
                    # 删除旧笔记 + 旧节点
                    cur.execute(
                        "DELETE FROM ib_knowledge_notes WHERE user_id=%s AND node_id=%s", (uid, old_nid)
                    )
                    cur.execute("DELETE FROM ib_knowledge_nodes WHERE id=%s", (old_nid,))
                    stats["old_nodes_removed"] += 1

                # ---- 2. 写新节点与笔记 ----
                for base, title, parent, sort in SEED_NODES:
                    nid = base if not parent else f"{base}__{uid8}"
                    if parent:
                        exists = cur.execute(
                            "SELECT id, sort_order FROM ib_knowledge_nodes WHERE id=%s", (nid,)
                        ).fetchone()
                        if not exists:
                            ts = now()
                            cur.execute(
                                """INSERT INTO ib_knowledge_nodes
                                   (id, user_id, parent_id, title, sort_order, created_at, updated_at)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                                (nid, uid, parent, title, sort, ts, ts),
                            )
                            stats["nodes_new"] += 1
                        elif exists["sort_order"] != sort:
                            cur.execute(
                                "UPDATE ib_knowledge_nodes SET sort_order=%s WHERE id=%s", (sort, nid)
                            )

                    md = seed_md[base]
                    # 有迁移来的用户编辑内容则拼到种子前
                    if base in migrated:
                        md = "\n\n---\n\n".join(migrated[base]) + "\n\n---\n\n" + md
                    row = cur.execute(
                        "SELECT body_md FROM ib_knowledge_notes WHERE user_id=%s AND node_id=%s", (uid, nid)
                    ).fetchone()
                    if not row:
                        cur.execute(
                            "INSERT INTO ib_knowledge_notes (user_id, node_id, body_md, updated_at) VALUES (%s,%s,%s,%s)",
                            (uid, nid, md, now()),
                        )
                        stats["notes_new"] += 1
                    elif force:
                        cur.execute(
                            "UPDATE ib_knowledge_notes SET body_md=%s, updated_at=%s WHERE user_id=%s AND node_id=%s",
                            (md, now(), uid, nid),
                        )
                        stats["notes_refreshed"] += 1
                    elif base in migrated:
                        # 已迁移过用户内容，不覆盖（下次再跑也不重复拼）
                        stats["notes_skipped_edited"] += 1
                    elif row["body_md"] == seed_md[base]:
                        # 未编辑 → 刷新到最新种子
                        cur.execute(
                            "UPDATE ib_knowledge_notes SET body_md=%s, updated_at=%s WHERE user_id=%s AND node_id=%s",
                            (md, now(), uid, nid),
                        )
                        stats["notes_refreshed"] += 1
                    else:
                        stats["notes_skipped_edited"] += 1
            conn.commit()

    print("seed ib knowledge md done:", stats)
    print("seed total chars:", sum(len(v) for v in seed_md.values()), "users:", stats["users"])


if __name__ == "__main__":
    main()
