from __future__ import annotations

import os
import re
from typing import Any, Iterable

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


POSTGRES_DSN = os.getenv(
    "DATABASE_URL",
    "postgresql://xingce:xingce_password@postgres:5432/xingce",
)

_MIN_POOL_SIZE = max(1, int(os.getenv("DB_POOL_MIN_SIZE", "2")))
_MAX_POOL_SIZE = max(_MIN_POOL_SIZE, int(os.getenv("DB_POOL_MAX_SIZE", "12")))
_CONNECT_TIMEOUT = max(3, int(os.getenv("DB_CONNECT_TIMEOUT_SEC", "10")))
_POOL: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _POOL
    if _POOL is None:
        _POOL = ConnectionPool(
            conninfo=POSTGRES_DSN,
            min_size=_MIN_POOL_SIZE,
            max_size=_MAX_POOL_SIZE,
            timeout=_CONNECT_TIMEOUT,
            kwargs={
                "row_factory": dict_row,
                "connect_timeout": _CONNECT_TIMEOUT,
            },
        )
        _POOL.open(wait=True, timeout=_CONNECT_TIMEOUT)
    return _POOL


def close_pool() -> None:
    global _POOL
    if _POOL is None:
        return
    _POOL.close()
    _POOL = None


def _adapt_sql(sql: str) -> str:
    text = str(sql)
    had_insert_or_ignore = bool(re.search(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", text, flags=re.IGNORECASE))
    text = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", text, flags=re.IGNORECASE)
    # SQLite accepts datetime(column) in ORDER BY; PostgreSQL does not have datetime().
    text = re.sub(r"datetime\(\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\)", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(
        r"datetime\('now'\s*,\s*'-([0-9]+)\s+days?'\)",
        lambda m: f"(CURRENT_TIMESTAMP - INTERVAL '{m.group(1)} days')::text",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"date\('now'\s*,\s*'-([0-9]+)\s+days?'\)",
        lambda m: f"(CURRENT_DATE - INTERVAL '{m.group(1)} days')::text",
        text,
        flags=re.IGNORECASE,
    )
    # Support SQLite-style named placeholders while preserving PostgreSQL casts like "::text".
    text = re.sub(r"(?<!:):([A-Za-z_][A-Za-z0-9_]*)", r"%(\1)s", text)
    text = text.replace("?", "%s")
    if had_insert_or_ignore and "ON CONFLICT" not in text.upper():
        stripped = text.rstrip()
        trailing_semicolon = stripped.endswith(";")
        if trailing_semicolon:
            stripped = stripped[:-1].rstrip()
        text = stripped + "\nON CONFLICT DO NOTHING"
        if trailing_semicolon:
            text += ";"
    return text


class PgConn:
    def __init__(self) -> None:
        self._ctx = _get_pool().connection()
        self._conn = self._ctx.__enter__()

    @staticmethod
    def _normalize_params(params: Any) -> Any:
        if params is None:
            return ()
        if isinstance(params, dict):
            return params
        if isinstance(params, tuple):
            return params
        if isinstance(params, list):
            return tuple(params)
        return tuple(params)

    def execute(self, sql: str, params: Iterable[Any] | dict[str, Any] | None = None):
        return self._conn.execute(_adapt_sql(sql), self._normalize_params(params))

    def executemany(self, sql: str, params_seq: Iterable[Iterable[Any] | dict[str, Any]]):
        with self._conn.cursor() as cur:
            normalized = [self._normalize_params(params) for params in params_seq]
            cur.executemany(_adapt_sql(sql), normalized)
            return cur

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        if self._ctx is not None:
            self._ctx.__exit__(None, None, None)
            self._ctx = None
            self._conn = None

    def __enter__(self) -> "PgConn":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None:
            self.rollback()
        else:
            self.commit()
        self.close()


def get_conn() -> PgConn:
    return PgConn()


def init_db() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
              id TEXT PRIMARY KEY,
              username TEXT NOT NULL UNIQUE,
              password_hash TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
              token TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              expires_at TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_backups (
              user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
              payload_json TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_origin_status (
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              origin TEXT NOT NULL,
              last_local_change_at TEXT NOT NULL DEFAULT '',
              last_loaded_at TEXT NOT NULL DEFAULT '',
              last_saved_at TEXT NOT NULL DEFAULT '',
              last_backup_updated_at TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL,
              PRIMARY KEY (user_id, origin)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_images (
              hash TEXT NOT NULL,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              content_type TEXT NOT NULL DEFAULT 'image/jpeg',
              size_bytes INTEGER NOT NULL DEFAULT 0,
              ref_count INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL,
              PRIMARY KEY (hash, user_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS operations (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              op_type TEXT NOT NULL,
              entity_id TEXT NOT NULL,
              payload TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ops_user_time ON operations(user_id, created_at)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS state_entities (
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              entity_type TEXT NOT NULL,
              entity_id TEXT NOT NULL,
              payload_json TEXT NOT NULL DEFAULT '{}',
              updated_at TEXT NOT NULL,
              deleted_at TEXT NOT NULL DEFAULT '',
              PRIMARY KEY (user_id, entity_type, entity_id)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_state_entities_user_type_time ON state_entities(user_id, entity_type, updated_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_state_entities_user_type_deleted_time ON state_entities(user_id, entity_type, deleted_at, updated_at)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS practice_log (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              date TEXT NOT NULL,
              mode TEXT NOT NULL,
              weakness_tag TEXT NOT NULL DEFAULT '',
              total INTEGER NOT NULL DEFAULT 0,
              correct INTEGER NOT NULL DEFAULT 0,
              error_ids TEXT NOT NULL DEFAULT '[]',
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_plog_user_date ON practice_log(user_id, date)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS practice_attempts (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              session_mode TEXT NOT NULL DEFAULT '',
              source TEXT NOT NULL DEFAULT '',
              question_id TEXT NOT NULL DEFAULT '',
              error_id TEXT NOT NULL DEFAULT '',
              type TEXT NOT NULL DEFAULT '',
              subtype TEXT NOT NULL DEFAULT '',
              sub_subtype TEXT NOT NULL DEFAULT '',
              question_text TEXT NOT NULL DEFAULT '',
              my_answer TEXT NOT NULL DEFAULT '',
              correct_answer TEXT NOT NULL DEFAULT '',
              result TEXT NOT NULL DEFAULT '',
              duration_sec INTEGER NOT NULL DEFAULT 0,
              status_tag TEXT NOT NULL DEFAULT '',
              confidence INTEGER NOT NULL DEFAULT 0,
              solving_note TEXT NOT NULL DEFAULT '',
              scratch_data_json TEXT NOT NULL DEFAULT '{}',
              note_node_id TEXT NOT NULL DEFAULT '',
              meta_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS today_training_sessions (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              session_date TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'in_progress',
              total_count INTEGER NOT NULL DEFAULT 0,
              completed_count INTEGER NOT NULL DEFAULT 0,
              current_index INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              paused_at TEXT NOT NULL DEFAULT '',
              finished_at TEXT NOT NULL DEFAULT '',
              meta_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_today_session_user_date ON today_training_sessions(user_id, session_date)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_today_session_user_status ON today_training_sessions(user_id, status, session_date)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS today_training_session_items (
              id TEXT PRIMARY KEY,
              session_id TEXT NOT NULL REFERENCES today_training_sessions(id) ON DELETE CASCADE,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              seq_no INTEGER NOT NULL,
              error_id TEXT NOT NULL DEFAULT '',
              question_id TEXT NOT NULL DEFAULT '',
              status TEXT NOT NULL DEFAULT 'pending',
              queue_score INTEGER NOT NULL DEFAULT 0,
              payload_json TEXT NOT NULL DEFAULT '{}',
              answered_at TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_today_items_session_seq ON today_training_session_items(session_id, seq_no)"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_today_items_session_error ON today_training_session_items(session_id, error_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_today_items_user_status ON today_training_session_items(user_id, status, updated_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_practice_attempts_user_time ON practice_attempts(user_id, updated_at DESC)"
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_practice_attempts_user_error_time
            ON practice_attempts(user_id, error_id, updated_at DESC, created_at DESC, id DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_practice_attempts_user_question_time
            ON practice_attempts(user_id, question_id, updated_at DESC, created_at DESC, id DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ops_user_created_id
            ON operations(user_id, created_at, id)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ops_user_type_created
            ON operations(user_id, op_type, created_at)
            """
        )
        conn.commit()
        init_user_access_tables()


def init_user_access_tables() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'user'
            """
        )
        conn.execute(
            """
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS is_active INTEGER NOT NULL DEFAULT 1
            """
        )
        conn.execute(
            """
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS updated_at TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_module_grants (
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              module_key TEXT NOT NULL,
              granted_at TEXT NOT NULL,
              granted_by TEXT NOT NULL DEFAULT '',
              PRIMARY KEY (user_id, module_key)
            )
            """
        )
        conn.commit()

    from backend.services.user_access_service import backfill_legacy_user_grants, ensure_wesly_super_admin

    ensure_wesly_super_admin()
    backfill_legacy_user_grants()


def init_shenlun_tables() -> None:
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shenlun_sources (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              source_key TEXT NOT NULL,
              question_text_raw TEXT NOT NULL DEFAULT '',
              material_text_raw TEXT NOT NULL DEFAULT '',
              status TEXT NOT NULL DEFAULT 'raw_draft',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sl_sources_user_key ON shenlun_sources(user_id, source_key)"
        )
        conn.execute(
            """
            ALTER TABLE shenlun_sources
            ADD COLUMN IF NOT EXISTS node_id TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_sources_user_node_updated
            ON shenlun_sources(user_id, node_id, updated_at DESC)
            """
        )
        conn.execute(
            """
            ALTER TABLE shenlun_sources
            ADD COLUMN IF NOT EXISTS paper_year TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            ALTER TABLE shenlun_sources
            ADD COLUMN IF NOT EXISTS paper_province TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            ALTER TABLE shenlun_sources
            ADD COLUMN IF NOT EXISTS paper_suite_type TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shenlun_attempts (
              id TEXT PRIMARY KEY,
              source_id TEXT NOT NULL REFERENCES shenlun_sources(id) ON DELETE CASCADE,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              attempt_no INTEGER NOT NULL DEFAULT 1,
              segments_json TEXT NOT NULL DEFAULT '[]',
              my_final_summary TEXT NOT NULL DEFAULT '',
              cc_status TEXT NOT NULL DEFAULT 'none',
              cc_result_json TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sl_attempts_source ON shenlun_attempts(source_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sl_attempts_user_time ON shenlun_attempts(user_id, updated_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shenlun_hub_notes (
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              node_id TEXT NOT NULL DEFAULT '',
              body_md TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL,
              PRIMARY KEY (user_id, node_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_hub_notes_user_updated
            ON shenlun_hub_notes(user_id, updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shenlun_issue_entries (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              node_id TEXT NOT NULL DEFAULT '',
              source_id TEXT NOT NULL REFERENCES shenlun_sources(id) ON DELETE CASCADE,
              attempt_id TEXT NOT NULL REFERENCES shenlun_attempts(id) ON DELETE CASCADE,
              attempt_no INTEGER NOT NULL DEFAULT 1,
              scope TEXT NOT NULL,
              segment_index INTEGER,
              issue_tag TEXT NOT NULL,
              missed_points_json TEXT NOT NULL DEFAULT '[]',
              wrong_points_json TEXT NOT NULL DEFAULT '[]',
              cc_comment TEXT NOT NULL DEFAULT '',
              question_preview TEXT NOT NULL DEFAULT '',
              paper_year TEXT NOT NULL DEFAULT '',
              paper_province TEXT NOT NULL DEFAULT '',
              paper_suite_type TEXT NOT NULL DEFAULT '',
              detected_at TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'open',
              created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_issues_user_node_time
            ON shenlun_issue_entries(user_id, node_id, detected_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_issues_user_node_tag
            ON shenlun_issue_entries(user_id, node_id, issue_tag)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_issues_attempt
            ON shenlun_issue_entries(attempt_id)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_issues_source
            ON shenlun_issue_entries(source_id)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shenlun_knowledge_nodes (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              parent_id TEXT NOT NULL,
              title TEXT NOT NULL,
              sort_order INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_kn_user_parent
            ON shenlun_knowledge_nodes(user_id, parent_id, sort_order)
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_sl_kn_user_parent_title
            ON shenlun_knowledge_nodes(user_id, parent_id, title)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shenlun_source_reviews (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              source_id TEXT NOT NULL REFERENCES shenlun_sources(id) ON DELETE CASCADE,
              node_id TEXT NOT NULL DEFAULT '',
              review_md TEXT NOT NULL DEFAULT '',
              pain_tags TEXT NOT NULL DEFAULT '[]',
              wrong_count INTEGER NOT NULL DEFAULT 0,
              last_practiced_at TEXT,
              status TEXT NOT NULL DEFAULT 'open',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              UNIQUE(user_id, source_id)
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_reviews_user_node_status
            ON shenlun_source_reviews(user_id, node_id, status, updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sl_reviews_source
            ON shenlun_source_reviews(source_id)
            """
        )
        conn.commit()


def init_suite_bank_tables() -> None:
    """Standalone 套卷题库（与错题备份 user_backups 独立）."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS suite_papers (
              id TEXT PRIMARY KEY,
              source_rel_path TEXT NOT NULL UNIQUE,
              title TEXT NOT NULL DEFAULT '',
              folder TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              meta_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS suite_questions (
              id TEXT PRIMARY KEY,
              paper_id TEXT NOT NULL REFERENCES suite_papers(id) ON DELETE CASCADE,
              seq_no INTEGER NOT NULL,
              question_no TEXT NOT NULL DEFAULT '',
              stem TEXT NOT NULL DEFAULT '',
              options TEXT NOT NULL DEFAULT '',
              answer TEXT NOT NULL DEFAULT '',
              analysis TEXT NOT NULL DEFAULT '',
              type_label TEXT NOT NULL DEFAULT '',
              img_data TEXT NOT NULL DEFAULT '',
              meta_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_suite_q_paper ON suite_questions(paper_id, seq_no)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_suite_paper_folder ON suite_papers(folder)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS suite_practice_records (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              paper_id TEXT NOT NULL,
              paper_title TEXT NOT NULL DEFAULT '',
              paper_folder TEXT NOT NULL DEFAULT '',
              mode TEXT NOT NULL DEFAULT 'exam',
              created_at TEXT NOT NULL,
              duration_sec INTEGER NOT NULL DEFAULT 0,
              correct_count INTEGER NOT NULL DEFAULT 0,
              wrong_count INTEGER NOT NULL DEFAULT 0,
              unanswered_count INTEGER NOT NULL DEFAULT 0,
              submitted_count INTEGER NOT NULL DEFAULT 0,
              payload_json TEXT NOT NULL DEFAULT '{}'
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_suite_practice_user_time ON suite_practice_records(user_id, created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_suite_practice_user_paper ON suite_practice_records(user_id, paper_id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS suite_bank_drill_history (
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              question_id TEXT NOT NULL REFERENCES suite_questions(id) ON DELETE CASCADE,
              first_source_type TEXT NOT NULL DEFAULT '',
              last_source_type TEXT NOT NULL DEFAULT '',
              first_used_at TEXT NOT NULL DEFAULT '',
              last_used_at TEXT NOT NULL DEFAULT '',
              exam_track TEXT NOT NULL DEFAULT '',
              major_module TEXT NOT NULL DEFAULT '',
              years_json TEXT NOT NULL DEFAULT '[]',
              created_at TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL DEFAULT '',
              PRIMARY KEY (user_id, question_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS suite_bank_drill_exports (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              file_name TEXT NOT NULL DEFAULT '',
              exam_track TEXT NOT NULL DEFAULT '',
              years_csv TEXT NOT NULL DEFAULT '',
              modules_csv TEXT NOT NULL DEFAULT '',
              count INTEGER NOT NULL DEFAULT 0,
              question_ids_json TEXT NOT NULL DEFAULT '[]',
              title_text TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_suite_drill_hist_user_time
            ON suite_bank_drill_history(user_id, updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_suite_drill_hist_user_track_module
            ON suite_bank_drill_history(user_id, exam_track, major_module, updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_suite_drill_exports_user_time
            ON suite_bank_drill_exports(user_id, updated_at DESC)
            """
        )
        conn.commit()
    from backend.services.suite_bank_drill import (
        migrate_suite_drill_columns,
        migrate_suite_drill_exports,
        migrate_suite_drill_history,
    )
    from backend.services.suite_bank_service import migrate_suite_papers_schema, migrate_suite_practice_records_schema

    migrate_suite_papers_schema()
    migrate_suite_drill_columns()
    migrate_suite_practice_records_schema()
    migrate_suite_drill_history()
    migrate_suite_drill_exports()


def init_interview_boost_tables() -> None:
    """提分面试系统（替换旧面试模块）的 5 张表。ID 与时间字段统一 TEXT，适配现有库风格。"""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_tags (
              id TEXT PRIMARY KEY,
              name TEXT NOT NULL UNIQUE,
              category TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_theory_modules (
              id TEXT PRIMARY KEY,
              parent_id TEXT NOT NULL DEFAULT '',
              question_type TEXT NOT NULL,
              mantra TEXT NOT NULL DEFAULT '',
              skeleton_json TEXT NOT NULL DEFAULT '[]',
              pitfalls TEXT NOT NULL DEFAULT '',
              mastery_level INTEGER NOT NULL DEFAULT 0,
              sort_order INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_corpus (
              id TEXT PRIMARY KEY,
              category TEXT NOT NULL,
              short_code TEXT NOT NULL DEFAULT '',
              memory_hint TEXT NOT NULL DEFAULT '',
              content TEXT NOT NULL DEFAULT '',
              tags TEXT NOT NULL DEFAULT '[]',
              usage_count INTEGER NOT NULL DEFAULT 0,
              is_verified INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_questions (
              id TEXT PRIMARY KEY,
              title TEXT NOT NULL,
              region_year TEXT NOT NULL DEFAULT '',
              theory_id TEXT NOT NULL DEFAULT '',
              tags TEXT NOT NULL DEFAULT '[]',
              reference_outline TEXT NOT NULL DEFAULT '',
              sample_answer TEXT NOT NULL DEFAULT '',
              is_benchmark INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        # 题目来源：gd_real 广东真题 / other_real 外省真题 / mock 模拟题
        conn.execute(
            """
            ALTER TABLE ib_questions
            ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'gd_real'
            """
        )
        # v8：场景标签（多值）+ 状态（active/archived，模拟题归档不删）
        conn.execute(
            "ALTER TABLE ib_questions ADD COLUMN IF NOT EXISTS scene_tags TEXT NOT NULL DEFAULT '[]'"
        )
        conn.execute(
            "ALTER TABLE ib_questions ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'"
        )
        # v9：多参考答案（JSON 数组，每项 {label, source, text}）。网搜真题解析逐题填充。
        conn.execute(
            "ALTER TABLE ib_questions ADD COLUMN IF NOT EXISTS reference_answers TEXT NOT NULL DEFAULT '[]'"
        )
        # 材料结构化题的背景材料原文（一套材料配多道题，逐题冗余存储便于抽题展示）
        conn.execute(
            "ALTER TABLE ib_questions ADD COLUMN IF NOT EXISTS material TEXT NOT NULL DEFAULT ''"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_practice_records (
              id TEXT PRIMARY KEY,
              batch_id TEXT NOT NULL DEFAULT '',
              question_id TEXT NOT NULL,
              user_id TEXT NOT NULL DEFAULT '',
              mode TEXT NOT NULL DEFAULT 'single',
              time_spent_sec INTEGER NOT NULL DEFAULT 0,
              outline_snapshot TEXT NOT NULL DEFAULT '',
              clean_transcript TEXT NOT NULL DEFAULT '',
              speech_stats TEXT NOT NULL DEFAULT '',
              ai_review_report TEXT NOT NULL DEFAULT '',
              decision_score INTEGER NOT NULL DEFAULT 0,
              proficiency_tag TEXT NOT NULL DEFAULT '',
              status TEXT NOT NULL DEFAULT 'prepared',
              updated_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ib_corpus_verified
            ON ib_corpus(is_verified, usage_count DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ib_records_user_status
            ON ib_practice_records(user_id, status, updated_at DESC)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ib_records_batch
            ON ib_practice_records(batch_id)
            """
        )
        # ---------- 理论知识库三块（纯知识点，无视频/无时间戳，来源仅纯文本溯源） ----------
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_exam_context (
              id TEXT PRIMARY KEY,
              scope TEXT NOT NULL DEFAULT 'global',
              title TEXT NOT NULL,
              content TEXT NOT NULL DEFAULT '',
              source_note TEXT NOT NULL DEFAULT '',
              sort_order INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_topic_guide (
              id TEXT PRIMARY KEY,
              question_type TEXT NOT NULL,
              position INTEGER NOT NULL DEFAULT 0,
              title TEXT NOT NULL DEFAULT '',
              review_points TEXT NOT NULL DEFAULT '[]',
              skeleton_json TEXT NOT NULL DEFAULT '[]',
              high_score_points TEXT NOT NULL DEFAULT '[]',
              pitfalls TEXT NOT NULL DEFAULT '[]',
              templates_json TEXT NOT NULL DEFAULT '[]',
              source_note TEXT NOT NULL DEFAULT '',
              sort_order INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_argument_bank (
              id TEXT PRIMARY KEY,
              category TEXT NOT NULL,
              title TEXT NOT NULL DEFAULT '',
              content TEXT NOT NULL DEFAULT '',
              applicable_types TEXT NOT NULL DEFAULT '[]',
              tags TEXT NOT NULL DEFAULT '[]',
              source_note TEXT NOT NULL DEFAULT '',
              sort_order INTEGER NOT NULL DEFAULT 0,
              usage_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ib_arg_category
            ON ib_argument_bank(category, sort_order)
            """
        )
        # 树形可编辑知识库（参考申论 Hub）：节点树 + 每节点一篇 md
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_knowledge_nodes (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              parent_id TEXT NOT NULL DEFAULT '',
              title TEXT NOT NULL,
              sort_order INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ib_kn_user_parent
            ON ib_knowledge_nodes(user_id, parent_id, sort_order)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_knowledge_notes (
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              node_id TEXT NOT NULL,
              body_md TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL,
              PRIMARY KEY (user_id, node_id)
            )
            """
        )
        # ---------- 引导训练：一次训练 = 一条 record + 每个步骤一条 step ----------
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_coaching_records (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              question_id TEXT NOT NULL DEFAULT '',
              question_title TEXT NOT NULL DEFAULT '',
              theory_id TEXT NOT NULL DEFAULT '',
              source TEXT NOT NULL DEFAULT 'gd_real',
              mode TEXT NOT NULL DEFAULT 'single',
              status TEXT NOT NULL DEFAULT 'in_progress',
              total_steps INTEGER NOT NULL DEFAULT 0,
              done_steps INTEGER NOT NULL DEFAULT 0,
              time_spent_sec INTEGER NOT NULL DEFAULT 0,
              ai_report TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL DEFAULT '',
              finished_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_coaching_user_time ON ib_coaching_records(user_id, created_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_coaching_steps (
              id TEXT PRIMARY KEY,
              record_id TEXT NOT NULL REFERENCES ib_coaching_records(id) ON DELETE CASCADE,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              step_no INTEGER NOT NULL,
              step_key TEXT NOT NULL DEFAULT '',
              step_title TEXT NOT NULL DEFAULT '',
              guide_question TEXT NOT NULL DEFAULT '',
              hint TEXT NOT NULL DEFAULT '',
              reference TEXT NOT NULL DEFAULT '',
              example_ids TEXT NOT NULL DEFAULT '[]',
              my_answer TEXT NOT NULL DEFAULT '',
              time_spent_sec INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL DEFAULT '',
              UNIQUE(record_id, step_no)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_coaching_steps_record ON ib_coaching_steps(record_id, step_no)"
        )
        conn.execute(
            """
            ALTER TABLE ib_coaching_steps
            ADD COLUMN IF NOT EXISTS reference TEXT NOT NULL DEFAULT ''
            """
        )
        # 示范答案：训练时默认隐藏，用户主动点击才对照（先思考后看答案）
        conn.execute(
            """
            ALTER TABLE ib_coaching_steps
            ADD COLUMN IF NOT EXISTS model_answer TEXT NOT NULL DEFAULT ''
            """
        )

        # 每题每步专属引导提示词：WorkBuddy 批量生成 + 可重复 seed，网页运行时只读
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_coaching_prompts (
              id TEXT PRIMARY KEY,
              question_id TEXT NOT NULL REFERENCES ib_questions(id) ON DELETE CASCADE,
              step_no INTEGER NOT NULL,
              topic_tags TEXT NOT NULL DEFAULT '[]',
              guide_question TEXT NOT NULL DEFAULT '',
              hint TEXT NOT NULL DEFAULT '',
              reference TEXT NOT NULL DEFAULT '',
              model_answer TEXT NOT NULL DEFAULT '',
              example_ids TEXT NOT NULL DEFAULT '[]',
              source TEXT NOT NULL DEFAULT 'workbuddy_batch',
              version TEXT NOT NULL DEFAULT 'v1',
              is_active INTEGER NOT NULL DEFAULT 1,
              generated_at TEXT NOT NULL DEFAULT '',
              UNIQUE(question_id, step_no, version)
            )
            """
        )
        conn.execute(
            """
            ALTER TABLE ib_coaching_prompts
            ADD COLUMN IF NOT EXISTS model_answer TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_coaching_prompts_q ON ib_coaching_prompts(question_id, step_no)"
        )

        # 会议纪要留存：上传腾讯会议导出的文档，提取正文留存，供后续 AI 分析
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_meeting_docs (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              title TEXT NOT NULL DEFAULT '',
              meeting_date TEXT NOT NULL DEFAULT '',
              source_name TEXT NOT NULL DEFAULT '',
              file_name TEXT NOT NULL DEFAULT '',
              file_ext TEXT NOT NULL DEFAULT '',
              file_path TEXT NOT NULL DEFAULT '',
              size_bytes INTEGER NOT NULL DEFAULT 0,
              content_text TEXT NOT NULL DEFAULT '',
              note TEXT NOT NULL DEFAULT '',
              ai_report TEXT NOT NULL DEFAULT '',
              ai_status TEXT NOT NULL DEFAULT 'pending',
              doc_type TEXT NOT NULL DEFAULT 'meeting',
              created_at TEXT NOT NULL DEFAULT '',
              updated_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            "ALTER TABLE ib_meeting_docs ADD COLUMN IF NOT EXISTS doc_type TEXT NOT NULL DEFAULT 'meeting'"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_meeting_docs_user ON ib_meeting_docs(user_id, created_at DESC)"
        )
        # 缺口报告：WorkBuddy 离线生成 + 每晚推送到微信，网页可读
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ib_gap_reports (
              id TEXT PRIMARY KEY,
              user_id TEXT NOT NULL DEFAULT '',
              period_start TEXT NOT NULL DEFAULT '',
              period_end TEXT NOT NULL DEFAULT '',
              report_slot TEXT NOT NULL DEFAULT '',
              report_text TEXT NOT NULL DEFAULT '',
              stats_json TEXT NOT NULL DEFAULT '{}',
              pushed INTEGER NOT NULL DEFAULT 0,
              pushed_at TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL DEFAULT ''
            )
            """
        )
        # 兼容已存在的旧表：新增早晚时段字段
        conn.execute(
            "ALTER TABLE ib_gap_reports ADD COLUMN IF NOT EXISTS report_slot TEXT NOT NULL DEFAULT ''"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_gap_reports_user_time ON ib_gap_reports(user_id, created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_gap_reports_slot ON ib_gap_reports(user_id, period_start, report_slot)"
        )
        # 前端操作留痕：所有用户操作以事件流水落库，供离线分析/早晚报告用
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ib_activity_events (
                 id TEXT PRIMARY KEY,
                 user_id TEXT NOT NULL DEFAULT '',
                 event_type TEXT NOT NULL DEFAULT '',
                 event_data TEXT NOT NULL DEFAULT '{}',
                 created_at TEXT NOT NULL DEFAULT ''
               )"""
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_activity_events_user_time ON ib_activity_events(user_id, created_at DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_activity_events_type ON ib_activity_events(event_type, created_at DESC)"
        )
        # 答题拆解卡：每个题型每个骨架步骤「填什么/套用句式/常见坑」，WorkBuddy 离线生成、网页只读
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ib_answer_breakdown (
                 theory_id TEXT NOT NULL,
                 step_no INTEGER NOT NULL,
                 step_title TEXT NOT NULL DEFAULT '',
                 fill_in TEXT NOT NULL DEFAULT '',
                 template TEXT NOT NULL DEFAULT '',
                 pitfalls TEXT NOT NULL DEFAULT '',
                 generated_at TEXT NOT NULL DEFAULT '',
                 PRIMARY KEY (theory_id, step_no)
               )"""
        )
        # 做法子弹库：按主题沉淀可直接口述的「做法句」，一条子弹可挂多个标签，
        # 生成示范答案时按题干标签命中子弹，替代旧版按标签交集硬塞新闻案例。
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ib_bullet_library (
                 id TEXT PRIMARY KEY,
                 theme TEXT NOT NULL DEFAULT '',
                 subcategory TEXT NOT NULL DEFAULT '',
                 bullet TEXT NOT NULL DEFAULT '',
                 case_themes TEXT NOT NULL DEFAULT '[]',
                 tags TEXT NOT NULL DEFAULT '[]',
                 theory_ids TEXT NOT NULL DEFAULT '[]',
                 steps TEXT NOT NULL DEFAULT '[]',
                 source TEXT NOT NULL DEFAULT '',
                 is_verified INTEGER NOT NULL DEFAULT 1,
                 created_at TEXT NOT NULL DEFAULT ''
               )"""
        )
        # 兼容已建表：案例主题从 tags 中独立出来，避免把「案例主题」和「场景标签」混称
        conn.execute(
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS case_themes TEXT NOT NULL DEFAULT '[]'"
        )
        # 案例：子弹可引用的具体素材（绿美广东、万里碧道等），与「场景」「标签」分开
        conn.execute(
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS cases TEXT NOT NULL DEFAULT '[]'"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_bullets_tags ON ib_bullet_library(theme, subcategory)"
        )
        # v8 扁平子弹库：一条子弹 = 一句短做法 + 多标签；场景是标签不是归属。
        # 做法 type=做法，论证 type=论证；旧字段 bullet/tags/steps 保留兼容。
        for ddl in (
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS text TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS type TEXT NOT NULL DEFAULT '做法'",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS scene_tags TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS topic_tags TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS act_tags TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS prove TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active'",
            "ALTER TABLE ib_bullet_library ADD COLUMN IF NOT EXISTS source_qid TEXT NOT NULL DEFAULT ''",
        ):
            conn.execute(ddl)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_bullets_type ON ib_bullet_library(type, status)"
        )

        # ===== 面试弹药库：三层卡片 + 语义来源打标（v7：steps 具体操作 + source_questions）=====
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ib_ammo_bullet (
                bullet_id TEXT PRIMARY KEY,
                scene TEXT NOT NULL DEFAULT '动作',
                category TEXT NOT NULL DEFAULT '',
                subnode TEXT NOT NULL DEFAULT '',
                primary_node TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                hint TEXT NOT NULL DEFAULT '',
                case_details TEXT NOT NULL DEFAULT '[]',
                tags TEXT NOT NULL DEFAULT '[]',
                freq_tier TEXT NOT NULL DEFAULT 'medium',
                freq_stats TEXT NOT NULL DEFAULT '{}',
                sort_order INT NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active',
                steps TEXT NOT NULL DEFAULT '[]',
                source_questions TEXT NOT NULL DEFAULT '[]',
                groups TEXT NOT NULL DEFAULT '[]'
            )"""
        )
        # 兼容已有库：缺列则补
        conn.execute("ALTER TABLE ib_ammo_bullet ADD COLUMN IF NOT EXISTS steps TEXT NOT NULL DEFAULT '[]'")
        conn.execute("ALTER TABLE ib_ammo_bullet ADD COLUMN IF NOT EXISTS source_questions TEXT NOT NULL DEFAULT '[]'")
        conn.execute("ALTER TABLE ib_ammo_bullet ADD COLUMN IF NOT EXISTS groups TEXT NOT NULL DEFAULT '[]'")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_ammo_scene_cat ON ib_ammo_bullet(scene, category, status)"
        )

        # 弹药三级树：树 → 阶段 → 字段（自引用，子弹原文仍存 ib_ammo_bullet，本表只存结构与引用）
        # 阶段可增删：status=deleted 为软删（可恢复），不物理删、不丢子弹。
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ib_ammo_tree (
                id TEXT PRIMARY KEY,
                parent_id TEXT NOT NULL DEFAULT '',
                node_type TEXT NOT NULL DEFAULT 'stage',
                title TEXT NOT NULL DEFAULT '',
                sort_order INT NOT NULL DEFAULT 0,
                bullet_id TEXT NOT NULL DEFAULT '',
                group_name TEXT NOT NULL DEFAULT '',
                group_rule TEXT NOT NULL DEFAULT 'par',
                arg_cats TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMP NOT NULL DEFAULT NOW()
            )"""
        )
        # 兼容已建好的旧表：幂等补列
        conn.execute("ALTER TABLE ib_ammo_tree ADD COLUMN IF NOT EXISTS group_name TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE ib_ammo_tree ADD COLUMN IF NOT EXISTS group_rule TEXT NOT NULL DEFAULT 'par'")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ib_ammo_tree_parent ON ib_ammo_tree(parent_id, status, sort_order)"
        )
        conn.commit()



