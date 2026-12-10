from __future__ import annotations

import base64
import copy
import hashlib
import json
import logging
import mimetypes
import re
import sqlite3
import threading
import uuid
from typing import Any, Optional

from backend.config import IMAGES_DIR
from backend.database import get_conn
from backend.security import utcnow

ENTITY_SYNC_OPS: dict[str, tuple[str, str]] = {
    "error": ("error_upsert", "error_delete"),
    "note_type": ("note_type_upsert", "note_type_delete"),
    "note_image": ("note_image_upsert", "note_image_delete"),
    "knowledge_node": ("knowledge_node_upsert", "knowledge_node_delete"),
    "setting": ("setting_upsert", "setting_delete"),
}
UPSERT_TO_ENTITY_TYPE: dict[str, str] = {ops[0]: entity_type for entity_type, ops in ENTITY_SYNC_OPS.items()}
DELETE_TO_ENTITY_TYPE: dict[str, str] = {ops[1]: entity_type for entity_type, ops in ENTITY_SYNC_OPS.items()}

IMAGE_API_REF_RE = re.compile(r"^/api/images/([a-f0-9]{32,64})$", re.I)
_DATA_URL_RE = re.compile(r"^data:([^;,]+);base64,(.+)$", re.I | re.DOTALL)
_SNAPSHOT_CACHE_LOCK = threading.Lock()
_WORKSPACE_SNAPSHOT_CACHE: dict[tuple[str, bool], tuple[tuple[int, str], dict[str, Any]]] = {}
logger = logging.getLogger(__name__)


def invalidate_workspace_snapshot_cache(user_id: str) -> None:
    with _SNAPSHOT_CACHE_LOCK:
        _WORKSPACE_SNAPSHOT_CACHE.pop((user_id, True), None)
        _WORKSPACE_SNAPSHOT_CACHE.pop((user_id, False), None)


def cleanup_old_ops(user_id: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        "DELETE FROM operations WHERE user_id = ? AND created_at < (CURRENT_TIMESTAMP - INTERVAL '30 days')::text",
        (user_id,),
    )


def normalize_error_sync_record(raw: Any, fallback_updated_at: str) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    entry_kind = str(raw.get("entryKind") or "error").strip() or "error"
    if entry_kind != "error":
        return None
    record = dict(raw)
    record["id"] = str(record.get("id") or uuid.uuid4())
    record["entryKind"] = "error"
    record["updatedAt"] = record.get("updatedAt") or fallback_updated_at or utcnow().isoformat()
    return record


def materialize_backup_image_value(
    user_id: str,
    value: Any,
    conn: sqlite3.Connection,
) -> Any:
    if not isinstance(value, str):
        return value
    match = IMAGE_API_REF_RE.match(value.strip())
    if not match:
        return value
    sha256 = match.group(1)
    row = conn.execute(
        "SELECT content_type FROM user_images WHERE hash = ? AND user_id = ?",
        (sha256, user_id),
    ).fetchone()
    img_path = IMAGES_DIR / user_id / sha256
    if not row or not img_path.exists():
        return value
    content_type = str(row["content_type"] or "").strip() or (mimetypes.guess_type(img_path.name)[0] or "image/jpeg")
    encoded = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def materialize_backup_error_images(
    user_id: str,
    error: dict[str, Any],
    conn: sqlite3.Connection,
) -> dict[str, Any]:
    record = dict(error or {})
    record["imgData"] = materialize_backup_image_value(user_id, record.get("imgData"), conn)
    record["analysisImgData"] = materialize_backup_image_value(user_id, record.get("analysisImgData"), conn)
    return record


def dematerialize_backup_image_value(
    user_id: str,
    value: Any,
    extra_image_rows: list[dict[str, Any]],
    *,
    created_at: str = "",
) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return value
    if IMAGE_API_REF_RE.match(text):
        return text
    match = _DATA_URL_RE.match(text)
    if not match:
        return value
    content_type = (match.group(1) or "image/jpeg").strip() or "image/jpeg"
    try:
        raw = base64.b64decode(match.group(2), validate=False)
    except Exception:
        return value
    if not raw:
        return value
    sha256 = hashlib.sha256(raw).hexdigest()
    user_dir = IMAGES_DIR / user_id
    user_dir.mkdir(parents=True, exist_ok=True)
    img_path = user_dir / sha256
    if not img_path.exists():
        img_path.write_bytes(raw)
    extra_image_rows.append(
        {
            "hash": sha256,
            "content_type": content_type,
            "size_bytes": len(raw),
            "ref_count": 1,
            "created_at": created_at or utcnow().isoformat(),
        }
    )
    return f"/api/images/{sha256}"


def dematerialize_snapshot_images(
    user_id: str,
    snapshot: dict[str, Any],
    *,
    created_at: str = "",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = snapshot if isinstance(snapshot, dict) else {}
    extra_image_rows: list[dict[str, Any]] = []
    errors = data.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if not isinstance(item, dict):
                continue
            item["imgData"] = dematerialize_backup_image_value(
                user_id, item.get("imgData"), extra_image_rows, created_at=created_at
            )
            item["analysisImgData"] = dematerialize_backup_image_value(
                user_id, item.get("analysisImgData"), extra_image_rows, created_at=created_at
            )
    note_images = data.get("noteImages")
    if isinstance(note_images, dict):
        for key, value in list(note_images.items()):
            note_images[key] = dematerialize_backup_image_value(
                user_id, value, extra_image_rows, created_at=created_at
            )
    return data, extra_image_rows


def normalize_note_type_sync_record(entity_id: str, raw: Any, fallback_updated_at: str) -> dict[str, Any]:
    payload = raw if isinstance(raw, dict) else {"value": raw}
    value = payload.get("value") if isinstance(payload, dict) and "value" in payload else raw
    updated_at = payload.get("updatedAt") if isinstance(payload, dict) else ""
    return {
        "key": str(entity_id),
        "value": value if value is not None else {},
        "updatedAt": updated_at or fallback_updated_at or utcnow().isoformat(),
    }


def normalize_note_image_sync_record(entity_id: str, raw: Any, fallback_updated_at: str) -> dict[str, Any]:
    payload = raw if isinstance(raw, dict) else {"data": raw}
    data = payload.get("data") if isinstance(payload, dict) and "data" in payload else raw
    updated_at = payload.get("updatedAt") if isinstance(payload, dict) else ""
    return {
        "id": str(entity_id),
        "data": data or "",
        "updatedAt": updated_at or fallback_updated_at or utcnow().isoformat(),
    }


def normalize_setting_sync_record(entity_id: str, raw: Any, fallback_updated_at: str) -> dict[str, Any]:
    payload = raw if isinstance(raw, dict) else {"value": raw}
    value = payload.get("value") if isinstance(payload, dict) and "value" in payload else raw
    updated_at = payload.get("updatedAt") if isinstance(payload, dict) else ""
    return {
        "key": str(entity_id),
        "value": value,
        "updatedAt": updated_at or fallback_updated_at or utcnow().isoformat(),
    }


def normalize_knowledge_node_sync_record(entity_id: str, raw: Any, fallback_updated_at: str) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    node_id = str(raw.get("id") or entity_id or uuid.uuid4())
    return {
        "id": node_id,
        "parentId": str(raw.get("parentId") or ""),
        "title": str(raw.get("title") or "").strip() or f"知识点{node_id[-4:]}",
        "contentMd": str(raw.get("contentMd") or ""),
        "updatedAt": str(raw.get("updatedAt") or fallback_updated_at or utcnow().isoformat()),
        "sort": int(raw.get("sort") or 0),
    }


def _normalize_node_title_key(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    return text.casefold()


def _load_active_knowledge_nodes(user_id: str, conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT entity_id, payload_json, updated_at
        FROM state_entities
        WHERE user_id = ? AND entity_type = 'knowledge_node' AND deleted_at = ''
        """,
        (user_id,),
    ).fetchall()
    records: dict[str, dict[str, Any]] = {}
    for row in rows:
        entity_id = str(row["entity_id"] or "").strip()
        if not entity_id:
            continue
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        record = normalize_knowledge_node_sync_record(entity_id, payload, str(row["updated_at"] or ""))
        if not record:
            continue
        records[entity_id] = record
    return records


def _mark_knowledge_node_deleted(user_id: str, entity_id: str, deleted_at: str, conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
        VALUES (?, 'knowledge_node', ?, '{}', ?, ?)
        ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
          payload_json = '{}',
          updated_at = excluded.updated_at,
          deleted_at = excluded.deleted_at
        """,
        (user_id, entity_id, deleted_at, deleted_at),
    )


def _remap_knowledge_node_references(
    user_id: str,
    from_node_id: str,
    to_node_id: str,
    updated_at: str,
    conn: sqlite3.Connection,
) -> int:
    if not from_node_id or not to_node_id or from_node_id == to_node_id:
        return 0
    touched = 0
    error_rows = conn.execute(
        """
        SELECT entity_id, payload_json
        FROM state_entities
        WHERE user_id = ? AND entity_type = 'error' AND deleted_at = ''
        """,
        (user_id,),
    ).fetchall()
    for row in error_rows:
        entity_id = str(row["entity_id"] or "").strip()
        if not entity_id:
            continue
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            continue
        if str(payload.get("noteNodeId") or "").strip() != from_node_id:
            continue
        payload["noteNodeId"] = to_node_id
        payload["updatedAt"] = str(payload.get("updatedAt") or updated_at)
        conn.execute(
            """
            INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
            VALUES (?, 'error', ?, ?, ?, '')
            ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
              payload_json = excluded.payload_json,
              updated_at = excluded.updated_at,
              deleted_at = ''
            """,
            (user_id, entity_id, json.dumps(payload, ensure_ascii=False), updated_at),
        )
        touched += 1

    conn.execute(
        """
        UPDATE practice_attempts
        SET note_node_id = ?, updated_at = ?
        WHERE user_id = ? AND note_node_id = ?
        """,
        (to_node_id, updated_at, user_id, from_node_id),
    )
    return touched


def _merge_knowledge_node_records(left: dict[str, Any], right: dict[str, Any], updated_at: str) -> dict[str, Any]:
    left_content = str(left.get("contentMd") or "")
    right_content = str(right.get("contentMd") or "")
    content = left_content if left_content.strip() else right_content
    title = str(left.get("title") or "").strip() or str(right.get("title") or "").strip()
    parent_id = str(left.get("parentId") or "").strip() or str(right.get("parentId") or "").strip()
    sort_value = min(int(left.get("sort") or 0), int(right.get("sort") or 0))
    latest = max(
        str(left.get("updatedAt") or ""),
        str(right.get("updatedAt") or ""),
        str(updated_at or ""),
    )
    return {
        "id": str(left.get("id") or right.get("id") or ""),
        "parentId": parent_id,
        "title": title,
        "contentMd": content,
        "updatedAt": latest or utcnow().isoformat(),
        "sort": sort_value,
    }


def _remap_knowledge_node_children_parent(
    user_id: str,
    from_parent_id: str,
    to_parent_id: str,
    updated_at: str,
    conn: sqlite3.Connection,
) -> int:
    if not from_parent_id or from_parent_id == to_parent_id:
        return 0
    moved = 0
    rows = conn.execute(
        """
        SELECT entity_id, payload_json
        FROM state_entities
        WHERE user_id = ? AND entity_type = 'knowledge_node' AND deleted_at = ''
        """,
        (user_id,),
    ).fetchall()
    for row in rows:
        entity_id = str(row["entity_id"] or "").strip()
        if not entity_id:
            continue
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        record = normalize_knowledge_node_sync_record(entity_id, payload, updated_at)
        if not record:
            continue
        if str(record.get("parentId") or "") != from_parent_id:
            continue
        record["parentId"] = to_parent_id
        record["updatedAt"] = str(record.get("updatedAt") or updated_at)
        conn.execute(
            """
            INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
            VALUES (?, 'knowledge_node', ?, ?, ?, '')
            ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
              payload_json = excluded.payload_json,
              updated_at = excluded.updated_at,
              deleted_at = ''
            """,
            (user_id, entity_id, json.dumps(record, ensure_ascii=False), updated_at),
        )
        moved += 1
    return moved


def _repair_orphan_knowledge_nodes(user_id: str, conn: sqlite3.Connection, updated_at: str) -> int:
    records = _load_active_knowledge_nodes(user_id, conn)
    if not records:
        return 0
    fixed = 0
    for record in records.values():
        parent_id = str(record.get("parentId") or "")
        if not parent_id or parent_id in records:
            continue
        record["parentId"] = ""
        record["updatedAt"] = str(record.get("updatedAt") or updated_at)
        conn.execute(
            """
            INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
            VALUES (?, 'knowledge_node', ?, ?, ?, '')
            ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
              payload_json = excluded.payload_json,
              updated_at = excluded.updated_at,
              deleted_at = ''
            """,
            (
                user_id,
                str(record.get("id") or ""),
                json.dumps(record, ensure_ascii=False),
                str(record.get("updatedAt") or updated_at),
            ),
        )
        fixed += 1
    if fixed:
        logger.info("repaired orphan knowledge nodes user=%s fixed=%s", user_id, fixed)
    return fixed


def _canonicalize_existing_knowledge_nodes(user_id: str, conn: sqlite3.Connection, updated_at: str) -> int:
    records = _load_active_knowledge_nodes(user_id, conn)
    if not records:
        return 0
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in records.values():
        title_key = _normalize_node_title_key(record.get("title"))
        if not title_key:
            continue
        parent_id = str(record.get("parentId") or "")
        grouped.setdefault((parent_id, title_key), []).append(record)

    merged_nodes = 0
    for _, group in grouped.items():
        if len(group) <= 1:
            continue
        ordered = sorted(group, key=lambda item: (str(item.get("updatedAt") or ""), str(item.get("id") or "")))
        canonical = ordered[0]
        for duplicate in ordered[1:]:
            if str(duplicate.get("id") or "") == str(canonical.get("id") or ""):
                continue
            canonical = _merge_knowledge_node_records(canonical, duplicate, updated_at)
            conn.execute(
                """
                INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
                VALUES (?, 'knowledge_node', ?, ?, ?, '')
                ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at,
                  deleted_at = ''
                """,
                (
                    user_id,
                    canonical["id"],
                    json.dumps(canonical, ensure_ascii=False),
                    str(canonical.get("updatedAt") or updated_at),
                ),
            )
            _mark_knowledge_node_deleted(user_id, str(duplicate.get("id") or ""), updated_at, conn)
            _remap_knowledge_node_children_parent(
                user_id,
                str(duplicate.get("id") or ""),
                str(canonical.get("id") or ""),
                updated_at,
                conn,
            )
            _remap_knowledge_node_references(
                user_id,
                str(duplicate.get("id") or ""),
                str(canonical.get("id") or ""),
                updated_at,
                conn,
            )
            merged_nodes += 1
    _repair_orphan_knowledge_nodes(user_id, conn, updated_at)
    if merged_nodes:
        logger.info("canonicalized knowledge nodes user=%s merged=%s", user_id, merged_nodes)
    return merged_nodes


def iter_backup_sync_entities(data: dict[str, Any], fallback_updated_at: str) -> list[tuple[str, str, str, str]]:
    entities: list[tuple[str, str, str, str]] = []
    backup_updated_at = fallback_updated_at or utcnow().isoformat()
    knowledge_notes = data.get("knowledgeNotes") or {}

    for raw in data.get("errors") or []:
        record = normalize_error_sync_record(raw, backup_updated_at)
        if not record:
            continue
        entities.append(("error", record["id"], json.dumps(record, ensure_ascii=False), record["updatedAt"]))

    for key, value in (data.get("notesByType") or {}).items():
        record = normalize_note_type_sync_record(str(key), {"value": value}, backup_updated_at)
        entities.append(("note_type", record["key"], json.dumps(record, ensure_ascii=False), record["updatedAt"]))

    for key, value in (data.get("noteImages") or {}).items():
        record = normalize_note_image_sync_record(str(key), {"data": value}, backup_updated_at)
        entities.append(("note_image", record["id"], json.dumps(record, ensure_ascii=False), record["updatedAt"]))

    def walk_knowledge_nodes(nodes: Any, parent_id: str) -> None:
        for idx, raw_node in enumerate(nodes or []):
            if not isinstance(raw_node, dict):
                continue
            node_id = str(raw_node.get("id") or uuid.uuid4())
            legacy_note = knowledge_notes.get(node_id) if isinstance(knowledge_notes, dict) else None
            record = normalize_knowledge_node_sync_record(
                node_id,
                {
                    "id": node_id,
                    "parentId": parent_id,
                    "title": raw_node.get("title"),
                    "contentMd": raw_node.get("contentMd")
                    if raw_node.get("contentMd") is not None
                    else (legacy_note.get("content") if isinstance(legacy_note, dict) else ""),
                    "updatedAt": raw_node.get("updatedAt")
                    or (legacy_note.get("updatedAt") if isinstance(legacy_note, dict) else "")
                    or backup_updated_at,
                    "sort": raw_node.get("sort", idx),
                },
                backup_updated_at,
            )
            if not record:
                continue
            entities.append(("knowledge_node", record["id"], json.dumps(record, ensure_ascii=False), record["updatedAt"]))
            walk_knowledge_nodes(raw_node.get("children") or [], record["id"])

    tree = data.get("knowledgeTree") or {}
    roots = tree.get("roots") if isinstance(tree, dict) else tree
    walk_knowledge_nodes(roots or [], "")

    setting_values = {
        "revealed": data.get("revealed"),
        "exp_types": data.get("expTypes"),
        "expansion_state": {
            "main": data.get("expMain") or [],
            "sub": data.get("expMainSub") or [],
            "sub2": data.get("expMainSub2") or [],
        },
        "global_note": data.get("globalNote"),
        "type_rules": data.get("typeRules"),
        "dir_tree": data.get("dirTree"),
        "knowledge_expanded": data.get("knowledgeExpanded"),
        "today_progress": {
            "date": data.get("todayDate") or "",
            "done": int(data.get("todayDone") or 0),
        },
        "history": data.get("history") or [],
    }
    for key, value in setting_values.items():
        if value is None:
            continue
        record = normalize_setting_sync_record(key, {"value": value}, backup_updated_at)
        entities.append(("setting", key, json.dumps(record, ensure_ascii=False), record["updatedAt"]))

    return entities


def replace_workspace_entities_from_snapshot(
    user_id: str,
    data: dict[str, Any],
    conn: sqlite3.Connection,
    fallback_updated_at: str,
) -> int:
    entities = iter_backup_sync_entities(data, fallback_updated_at)
    conn.execute(
        f"DELETE FROM state_entities WHERE user_id = ? AND entity_type IN ({', '.join('?' for _ in ENTITY_SYNC_OPS)})",
        (user_id, *ENTITY_SYNC_OPS.keys()),
    )
    if entities:
        conn.executemany(
            """
            INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
            VALUES (?, ?, ?, ?, ?, '')
            """,
            [(user_id, entity_type, entity_id, payload_json, updated_at) for entity_type, entity_id, payload_json, updated_at in entities],
        )
    _canonicalize_existing_knowledge_nodes(user_id, conn, fallback_updated_at or utcnow().isoformat())
    invalidate_workspace_snapshot_cache(user_id)
    return len(entities)


def append_workspace_snapshot_ops(
    user_id: str,
    data: dict[str, Any],
    conn: sqlite3.Connection,
    created_at: str,
) -> None:
    current_rows = conn.execute(
        """
        SELECT entity_type, entity_id, payload_json
        FROM state_entities
        WHERE user_id = ? AND entity_type IN ('error', 'note_type', 'note_image', 'knowledge_node', 'setting') AND deleted_at = ''
        """,
        (user_id,),
    ).fetchall()
    current_map = {
        (row["entity_type"], row["entity_id"]): row["payload_json"]
        for row in current_rows
    }
    next_entities = iter_backup_sync_entities(data, created_at)
    next_map = {(entity_type, entity_id): payload_json for entity_type, entity_id, payload_json, _ in next_entities}

    for (entity_type, entity_id), payload_json in next_map.items():
        if current_map.get((entity_type, entity_id)) == payload_json:
            continue
        upsert_op = ENTITY_SYNC_OPS[entity_type][0]
        conn.execute(
            """
            INSERT INTO operations(id, user_id, op_type, entity_id, payload, created_at)
            VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(uuid.uuid4()), user_id, upsert_op, entity_id, payload_json, created_at),
        )

    for entity_type, entity_id in current_map.keys() - next_map.keys():
        delete_op = ENTITY_SYNC_OPS[entity_type][1]
        conn.execute(
            """
            INSERT INTO operations(id, user_id, op_type, entity_id, payload, created_at)
            VALUES(?, ?, ?, ?, '{}', ?)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(uuid.uuid4()), user_id, delete_op, entity_id, created_at),
        )


def apply_sync_op_to_state_entity(user_id: str, op: dict[str, Any], conn: sqlite3.Connection) -> None:
    op_type = str(op.get("op_type") or "").strip()
    entity_id = str(op.get("entity_id") or "").strip()
    created_at = str(op.get("created_at") or utcnow().isoformat())
    if not entity_id:
        return
    if op_type in DELETE_TO_ENTITY_TYPE:
        entity_type = DELETE_TO_ENTITY_TYPE[op_type]
        conn.execute(
            """
            INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
            VALUES (?, ?, ?, '{}', ?, ?)
            ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
              payload_json = '{}',
              updated_at = excluded.updated_at,
              deleted_at = excluded.deleted_at
            """,
            (user_id, entity_type, entity_id, created_at, created_at),
        )
        invalidate_workspace_snapshot_cache(user_id)
        return

    payload = op.get("payload") or {}
    entity_type = UPSERT_TO_ENTITY_TYPE.get(op_type)
    record: Optional[dict[str, Any]] = None
    if entity_type == "error":
        record = normalize_error_sync_record(payload, created_at)
    elif entity_type == "note_type":
        record = normalize_note_type_sync_record(entity_id, payload, created_at)
    elif entity_type == "note_image":
        record = normalize_note_image_sync_record(entity_id, payload, created_at)
    elif entity_type == "knowledge_node":
        record = normalize_knowledge_node_sync_record(entity_id, payload, created_at)
    elif entity_type == "setting":
        record = normalize_setting_sync_record(entity_id, payload, created_at)
    if not entity_type or not record:
        return
    if entity_type == "knowledge_node":
        active_nodes = _load_active_knowledge_nodes(user_id, conn)
        title_key = _normalize_node_title_key(record.get("title"))
        parent_id = str(record.get("parentId") or "")
        duplicate: Optional[dict[str, Any]] = None
        if title_key:
            for candidate_id, candidate in active_nodes.items():
                if candidate_id == entity_id:
                    continue
                if str(candidate.get("parentId") or "") != parent_id:
                    continue
                if _normalize_node_title_key(candidate.get("title")) != title_key:
                    continue
                duplicate = candidate
                break
        if duplicate:
            merged = _merge_knowledge_node_records(duplicate, record, created_at)
            conn.execute(
                """
                INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
                VALUES (?, 'knowledge_node', ?, ?, ?, '')
                ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at,
                  deleted_at = ''
                """,
                (
                    user_id,
                    str(duplicate.get("id") or ""),
                    json.dumps(merged, ensure_ascii=False),
                    str(merged.get("updatedAt") or created_at),
                ),
            )
            _mark_knowledge_node_deleted(user_id, entity_id, created_at, conn)
            _remap_knowledge_node_references(
                user_id,
                entity_id,
                str(duplicate.get("id") or ""),
                created_at,
                conn,
            )
            invalidate_workspace_snapshot_cache(user_id)
            return
    conn.execute(
        """
        INSERT INTO state_entities(user_id, entity_type, entity_id, payload_json, updated_at, deleted_at)
        VALUES (?, ?, ?, ?, ?, '')
        ON CONFLICT(user_id, entity_type, entity_id) DO UPDATE SET
          payload_json = excluded.payload_json,
          updated_at = excluded.updated_at,
          deleted_at = ''
        """,
        (
            user_id,
            entity_type,
            entity_id,
            json.dumps(record, ensure_ascii=False),
            str(record.get("updatedAt") or created_at),
        ),
    )
    invalidate_workspace_snapshot_cache(user_id)


def ensure_workspace_entities_seeded(user_id: str, conn: sqlite3.Connection) -> None:
    existing = conn.execute(
        """
        SELECT 1
        FROM state_entities
        WHERE user_id = ? AND entity_type IN ('error', 'note_type', 'note_image', 'knowledge_node', 'setting')
        LIMIT 1
        """,
        (user_id,),
    ).fetchone()
    if existing:
        return

    backup_row = conn.execute(
        "SELECT payload_json, updated_at FROM user_backups WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if not backup_row:
        return

    try:
        backup = json.loads(backup_row["payload_json"] or "{}")
    except json.JSONDecodeError:
        return
    replace_workspace_entities_from_snapshot(
        user_id,
        backup,
        conn,
        backup_row["updated_at"] or utcnow().isoformat(),
    )
    ops = conn.execute(
        """
        SELECT op_type, entity_id, payload, created_at
        FROM operations
        WHERE user_id = ?
        ORDER BY created_at ASC
        """,
        (user_id,),
    ).fetchall()
    for row in ops:
        try:
            op_payload = json.loads(row["payload"] or "{}")
        except json.JSONDecodeError:
            op_payload = {}
        apply_sync_op_to_state_entity(
            user_id,
            {
                "op_type": row["op_type"],
                "entity_id": row["entity_id"],
                "payload": op_payload,
                "created_at": row["created_at"],
            },
            conn,
        )


SYNC_SNAPSHOT_PAGE_SIZE = 50


def _rows_to_snapshot_sync_ops(rows: list[Any]) -> list[dict[str, Any]]:
    ops: list[dict[str, Any]] = []
    for row in rows:
        upsert_op = ENTITY_SYNC_OPS[row["entity_type"]][0]
        ops.append(
            {
                "id": f"snapshot:{row['entity_type']}:{row['entity_id']}:{row['updated_at']}",
                "op_type": upsert_op,
                "entity_id": row["entity_id"],
                "payload": row["payload_json"],
                "created_at": row["updated_at"],
            }
        )
    return ops


def list_current_sync_ops_page(
    user_id: str,
    conn: sqlite3.Connection,
    cursor_at: str = "",
    cursor_entity_type: str = "",
    cursor_entity_id: str = "",
    limit: int = SYNC_SNAPSHOT_PAGE_SIZE,
) -> tuple[list[dict[str, Any]], bool, tuple[str, str, str]]:
    ensure_workspace_entities_seeded(user_id, conn)
    page_limit = max(1, min(int(limit or SYNC_SNAPSHOT_PAGE_SIZE), 200))
    params: list[Any] = [user_id]
    where = (
        "user_id = ? AND entity_type IN ('error', 'note_type', 'note_image', 'knowledge_node', 'setting') "
        "AND deleted_at = ''"
    )
    if cursor_at:
        where += " AND (updated_at, entity_type, entity_id) > (?, ?, ?)"
        params.extend([cursor_at, cursor_entity_type, cursor_entity_id])
    params.append(page_limit + 1)
    rows = conn.execute(
        f"""
        SELECT entity_type, entity_id, payload_json, updated_at
        FROM state_entities
        WHERE {where}
        ORDER BY updated_at ASC, entity_type ASC, entity_id ASC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    has_more = len(rows) > page_limit
    rows = rows[:page_limit]
    next_cursor = ("", "", "")
    if rows:
        last = rows[-1]
        next_cursor = (str(last["updated_at"] or ""), str(last["entity_type"] or ""), str(last["entity_id"] or ""))
    return _rows_to_snapshot_sync_ops(rows), has_more, next_cursor


def list_current_sync_ops(user_id: str, conn: sqlite3.Connection) -> list[dict[str, Any]]:
    ops, _, _ = list_current_sync_ops_page(user_id, conn, limit=10_000)
    return ops


def build_knowledge_tree_snapshot(records: list[dict[str, Any]]) -> dict[str, Any]:
    node_map: dict[str, dict[str, Any]] = {}
    children_map: dict[str, list[dict[str, Any]]] = {}
    roots: list[dict[str, Any]] = []
    for raw in records:
        record = normalize_knowledge_node_sync_record(str(raw.get("id") or ""), raw, str(raw.get("updatedAt") or ""))
        if not record:
            continue
        node_map[record["id"]] = record
    for record in node_map.values():
        parent_id = str(record.get("parentId") or "")
        if parent_id and parent_id in node_map:
            children_map.setdefault(parent_id, []).append(record)
        else:
            roots.append(record)

    def finalize(nodes: list[dict[str, Any]], level: int) -> list[dict[str, Any]]:
        ordered = sorted(
            nodes,
            key=lambda item: (int(item.get("sort") or 0), str(item.get("title") or "")),
        )
        result: list[dict[str, Any]] = []
        for node in ordered:
            kids = finalize(children_map.get(node["id"], []), level + 1)
            result.append(
                {
                    "id": node["id"],
                    "title": str(node.get("title") or ""),
                    "contentMd": str(node.get("contentMd") or ""),
                    "updatedAt": str(node.get("updatedAt") or ""),
                    "level": level,
                    "isLeaf": len(kids) == 0,
                    "children": kids,
                    "sort": int(node.get("sort") or 0),
                }
            )
        return result

    return {"version": 1, "roots": finalize(roots, 1)}


def build_workspace_snapshot_from_entities(
    user_id: str,
    conn: sqlite3.Connection,
    *,
    materialize_images: bool = True,
) -> dict[str, Any]:
    ensure_workspace_entities_seeded(user_id, conn)
    signature_row = conn.execute(
        """
        SELECT COUNT(*) AS total_count, COALESCE(MAX(updated_at), '') AS latest_updated_at
        FROM state_entities
        WHERE user_id = ? AND entity_type IN ('error', 'note_type', 'note_image', 'knowledge_node', 'setting')
        """,
        (user_id,),
    ).fetchone()
    signature = (
        int(signature_row["total_count"] or 0) if signature_row else 0,
        str(signature_row["latest_updated_at"] or "") if signature_row else "",
    )
    cache_key = (user_id, bool(materialize_images))
    with _SNAPSHOT_CACHE_LOCK:
        cached = _WORKSPACE_SNAPSHOT_CACHE.get(cache_key)
        if cached and cached[0] == signature:
            return copy.deepcopy(cached[1])

    rows = conn.execute(
        """
        SELECT entity_type, entity_id, payload_json, updated_at, deleted_at
        FROM state_entities
        WHERE user_id = ? AND entity_type IN ('error', 'note_type', 'note_image', 'knowledge_node', 'setting')
        ORDER BY updated_at ASC, entity_type ASC, entity_id ASC
        """,
        (user_id,),
    ).fetchall()
    if not rows:
        with _SNAPSHOT_CACHE_LOCK:
            _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (signature, {})
        return {}

    latest_updated_at = ""
    errors: list[dict[str, Any]] = []
    notes_by_type: dict[str, Any] = {}
    note_images: dict[str, Any] = {}
    knowledge_records: list[dict[str, Any]] = []
    settings: dict[str, Any] = {}

    for row in rows:
        latest_updated_at = max(latest_updated_at, str(row["updated_at"] or ""))
        if str(row["deleted_at"] or "").strip():
            continue
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except json.JSONDecodeError:
            payload = {}
        entity_type = str(row["entity_type"] or "")
        updated_at = str(row["updated_at"] or "")
        entity_id = str(row["entity_id"] or "")
        if entity_type == "error":
            record = normalize_error_sync_record(payload, updated_at)
            if record:
                if materialize_images:
                    errors.append(materialize_backup_error_images(user_id, record, conn))
                else:
                    errors.append(record)
            continue
        if entity_type == "note_type":
            record = normalize_note_type_sync_record(entity_id, payload, updated_at)
            notes_by_type[record["key"]] = record["value"]
            continue
        if entity_type == "note_image":
            record = normalize_note_image_sync_record(entity_id, payload, updated_at)
            note_images[record["id"]] = record["data"]
            continue
        if entity_type == "knowledge_node":
            record = normalize_knowledge_node_sync_record(entity_id, payload, updated_at)
            if record:
                knowledge_records.append(record)
            continue
        if entity_type == "setting":
            record = normalize_setting_sync_record(entity_id, payload, updated_at)
            settings[record["key"]] = record["value"]

    knowledge_tree = build_knowledge_tree_snapshot(knowledge_records)
    knowledge_notes: dict[str, Any] = {}

    def collect_notes(nodes: list[dict[str, Any]]) -> None:
        for node in nodes or []:
            node_id = str(node.get("id") or "")
            if node_id:
                knowledge_notes[node_id] = {
                    "title": str(node.get("title") or ""),
                    "content": str(node.get("contentMd") or ""),
                    "updatedAt": str(node.get("updatedAt") or ""),
                }
            collect_notes(node.get("children") or [])

    collect_notes(knowledge_tree.get("roots") or [])
    expansion_state = settings.get("expansion_state") if isinstance(settings.get("expansion_state"), dict) else {}
    today_progress = settings.get("today_progress") if isinstance(settings.get("today_progress"), dict) else {}

    snapshot = {
        "xc_version": 2,
        "exportTime": latest_updated_at or utcnow().isoformat(),
        "baseUpdatedAt": latest_updated_at or "",
        "errors": errors,
        "revealed": settings.get("revealed") or [],
        "expTypes": settings.get("exp_types") or [],
        "expMain": expansion_state.get("main") or [],
        "expMainSub": expansion_state.get("sub") or [],
        "expMainSub2": expansion_state.get("sub2") or [],
        "notesByType": notes_by_type,
        "noteImages": note_images,
        "globalNote": settings.get("global_note") or "",
        "typeRules": settings.get("type_rules"),
        "dirTree": settings.get("dir_tree"),
        "knowledgeTree": knowledge_tree,
        "knowledgeNotes": knowledge_notes,
        "knowledgeExpanded": settings.get("knowledge_expanded") or [],
        "todayDate": str(today_progress.get("date") or ""),
        "todayDone": int(today_progress.get("done") or 0),
        "history": settings.get("history") or [],
    }
    with _SNAPSHOT_CACHE_LOCK:
        _WORKSPACE_SNAPSHOT_CACHE[cache_key] = (signature, copy.deepcopy(snapshot))
    return snapshot

