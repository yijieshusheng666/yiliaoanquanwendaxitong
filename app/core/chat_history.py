"""会话历史持久化：SQLite（Python 标准库 sqlite3，零外部依赖）。

支持多会话管理：每个会话有独立 ID 与标题，
可新建 / 列表 / 删除 / 恢复最近 N 轮上下文。
存储于 outputs/chat_history.db。

V1.0 数据完整性改造（P1-06 / P2-03）：
- 管理员会话归属 user_id，游客会话归属独立 anonymous_id 列（不再混用 user_id）；
- messages 表启用外键（PRAGMA foreign_keys=ON）并级联删除；
- 消息写入前校验会话存在与可选归属，避免向已删除/越权会话写入。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import List, Optional, Tuple

from app.config import OUTPUT_DIR

_DB_PATH: Path = OUTPUT_DIR / "chat_history.db"
_LOCK = threading.Lock()
DEFAULT_TITLE = "新对话"
_TITLE_MAX = 12


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON")
    # 多会话结构：conversations（会话）+ messages（消息）
    conn.execute(
        "CREATE TABLE IF NOT EXISTS conversations ("
        "id TEXT PRIMARY KEY,"
        "title TEXT NOT NULL,"
        "created_at REAL NOT NULL,"
        "updated_at REAL NOT NULL,"
        "user_id TEXT,"
        "anonymous_id TEXT)"
    )
    # 先迁移旧表（早期单会话版 chat_history -> messages），再建 messages：
    # 顺序反了会让 _migrate 看到的 messages 恒为"已存在"，迁移分支永不执行，
    # 旧库数据静默不可见。
    _migrate(conn)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS messages ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "conversation_id TEXT NOT NULL,"
        "role TEXT NOT NULL,"
        "content TEXT NOT NULL,"
        "created_at REAL NOT NULL,"
        "message_id TEXT,"
        "metadata_json TEXT,"
        "FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE)"
    )
    _ensure_message_id_column(conn)
    _ensure_messages_fk(conn)
    _ensure_anonymous_identity(conn)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_conv "
        "ON messages(conversation_id, id)"
    )
    # 助手消息的 UUID 标识：用于关联 reasoning_traces（旧消息为 NULL，不参与回放）
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_message_id "
        "ON messages(message_id) WHERE message_id IS NOT NULL"
    )
    conn.commit()
    return conn


def _ensure_message_id_column(conn: sqlite3.Connection) -> None:
    """V2 推理轨迹关联 + 证据引用历史：旧库 messages 表补列（幂等）。"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(messages)").fetchall()]
    if "message_id" not in cols:
        conn.execute("ALTER TABLE messages ADD COLUMN message_id TEXT")
    if "metadata_json" not in cols:
        conn.execute("ALTER TABLE messages ADD COLUMN metadata_json TEXT")


def _ensure_messages_fk(conn: sqlite3.Connection) -> None:
    """旧库 messages 表无外键时重建表以启用 ON DELETE CASCADE（保留全部数据）。"""
    fks = conn.execute("PRAGMA foreign_key_list(messages)").fetchall()
    if fks:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        conn.execute(
            "CREATE TABLE messages_new ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "conversation_id TEXT NOT NULL,"
            "role TEXT NOT NULL,"
            "content TEXT NOT NULL,"
            "created_at REAL NOT NULL,"
            "message_id TEXT,"
            "metadata_json TEXT,"
            "FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE)"
        )
        conn.execute(
            "INSERT INTO messages_new(id, conversation_id, role, content, created_at, "
            "message_id, metadata_json) "
            "SELECT id, conversation_id, role, content, created_at, message_id, "
            "metadata_json FROM messages"
        )
        conn.execute("DROP TABLE messages")
        conn.execute("ALTER TABLE messages_new RENAME TO messages")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _ensure_user_column(conn: sqlite3.Connection) -> None:
    """P2 用户体系：确保 conversations 表带 user_id 列（幂等）。"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(conversations)").fetchall()]
    if "user_id" not in cols:
        conn.execute("ALTER TABLE conversations ADD COLUMN user_id TEXT")


def _ensure_anonymous_identity(conn: sqlite3.Connection) -> None:
    """P1-06：独立 anonymous_id 列，并把旧版存在 user_id 里的 anon_ 标识迁移过来。"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(conversations)").fetchall()]
    if "anonymous_id" not in cols:
        conn.execute("ALTER TABLE conversations ADD COLUMN anonymous_id TEXT")
    conn.execute(
        "UPDATE conversations SET anonymous_id=user_id, user_id=NULL "
        "WHERE user_id IS NOT NULL AND substr(user_id,1,5)='anon_' "
        "AND anonymous_id IS NULL"
    )


def _migrate(conn: sqlite3.Connection) -> None:
    """旧版只有 chat_history 表时，迁移为 conversations + messages。"""
    has_old = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_history'"
    ).fetchone()
    has_new = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
    ).fetchone()
    if has_new or not has_old:
        # 新结构无需迁移，但仍需保证用户体系列存在
        _ensure_user_column(conn)
        return
    conn.execute("ALTER TABLE chat_history RENAME TO messages")
    old_cols = [r[1] for r in conn.execute("PRAGMA table_info(messages)").fetchall()]
    if "session_id" in old_cols and "conversation_id" not in old_cols:
        conn.execute("ALTER TABLE messages RENAME COLUMN session_id TO conversation_id")
    rows = conn.execute(
        "SELECT DISTINCT conversation_id FROM messages"
    ).fetchall()
    for (cid,) in rows:
        conn.execute(
            "INSERT OR IGNORE INTO conversations(id, title, created_at, updated_at) "
            "VALUES (?,?,?,?)",
            (cid, DEFAULT_TITLE, time.time(), time.time()),
        )
    _ensure_user_column(conn)


def _title_from(question: str) -> str:
    q = (question or "").replace("\n", " ").strip()
    return q if len(q) <= _TITLE_MAX else q[:_TITLE_MAX] + "…"


def _split_owner(owner: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """把统一归属标识拆成 (user_id, anonymous_id) 两个存储列。"""
    if owner is not None and not isinstance(owner, str):
        owner = str(owner)
    if owner is not None and owner.startswith("anon_"):
        return None, owner
    return owner, None


def create_conversation(user_id: Optional[str] = None) -> str:
    """新建会话，返回会话 ID。

    归属规则：
    - ``anon_...``：游客匿名身份，写入 anonymous_id 列，user_id 为 NULL；
    - 其他非空标识：管理员/用户身份，写入 user_id 列；
    - None / 空串：未归属会话（任何人不可通过 API 访问）。
    """
    cid = "s_" + uuid.uuid4().hex[:12]
    now = time.time()
    uid, aid = _split_owner(user_id)
    with _LOCK:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO conversations(id, title, created_at, updated_at, "
                "user_id, anonymous_id) VALUES (?,?,?,?,?,?)",
                (cid, DEFAULT_TITLE, now, now, uid, aid),
            )
            conn.commit()
        finally:
            conn.close()
    return cid


def list_conversations(user_id: Optional[str] = None) -> List[dict]:
    """会话列表（按最近更新倒序），仅返回归属该身份的会话。"""
    if user_id is not None and str(user_id).startswith("anon_"):
        where = "c.user_id IS NULL AND c.anonymous_id IS ?"
        params = (str(user_id),)
    else:
        where = "c.user_id IS ? AND c.anonymous_id IS NULL"
        params = (user_id,)
    with _LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT c.id, c.title, c.created_at, c.updated_at, "
                "       (SELECT COUNT(*) FROM messages m "
                "         WHERE m.conversation_id = c.id) AS msg_count "
                "FROM conversations c WHERE " + where + " "
                "ORDER BY c.updated_at DESC",
                params,
            ).fetchall()
        finally:
            conn.close()
    return [
        {"id": r[0], "title": r[1], "created_at": r[2],
         "updated_at": r[3], "msg_count": r[4]}
        for r in rows
    ]


def get_conversation_owner(conversation_id: str) -> Optional[str]:
    """返回会话归属标识（user_id 或 anonymous_id）；不存在或未归属返回 None。"""
    if not conversation_id:
        return None
    with _LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT user_id, anonymous_id FROM conversations WHERE id=?",
                (conversation_id,),
            ).fetchone()
            if not row:
                return None
            if row[0] is not None:
                return row[0]
            return row[1]
        finally:
            conn.close()


def get_messages(conversation_id: str,
                 turns: Optional[int] = None,
                 with_ids: bool = False,
                 with_meta: bool = False) -> List[dict]:
    """返回某会话消息；turns 为 None 时返回全部（用于界面恢复），
    指定 turns 时仅返回最近 N 轮（用于 Agent 上下文）。

    with_ids=True 时附带 message_id（助手消息与推理轨迹关联用，旧消息为 None）。
    with_meta=True 时附带 metadata（助手消息的来源/引用信息，供历史恢复证据面板）。
    """
    if not conversation_id:
        return []
    with _LOCK:
        conn = _connect()
        try:
            if turns is not None:
                rows = conn.execute(
                    "SELECT role, content, message_id, metadata_json FROM ("
                    "SELECT id, role, content, message_id, metadata_json FROM messages "
                    "WHERE conversation_id=? ORDER BY id DESC LIMIT ?"
                    ") ORDER BY id ASC",
                    (conversation_id, turns * 2),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT role, content, message_id, metadata_json FROM messages "
                    "WHERE conversation_id=? ORDER BY id ASC",
                    (conversation_id,),
                ).fetchall()
        finally:
            conn.close()
    result: List[dict] = []
    for row in rows:
        item: dict = {"role": row[0], "content": row[1]}
        if with_ids:
            item["message_id"] = row[2]
        if with_meta:
            meta = None
            if row[3]:
                try:
                    parsed = json.loads(row[3])
                    if isinstance(parsed, dict):
                        meta = parsed
                except (TypeError, ValueError):
                    meta = None
            item["metadata"] = meta
        result.append(item)
    return result


def append(conversation_id: str, role: str, content: str,
           message_id: Optional[str] = None,
           owner: Optional[str] = None,
           metadata: Optional[dict] = None) -> bool:
    """追加一条消息；首条用户消息自动设为会话标题。

    - 会话不存在、已删除或归属不匹配时不写入并返回 False；
    - message_id：助手消息 UUID（关联推理轨迹）；
    - owner 可选：传入时校验会话归属，防止越权写入；
    - metadata：助手消息的结构化元数据（sources/citation/citations）。
    """
    if not conversation_id or not content:
        return False
    uid, aid = _split_owner(owner) if owner is not None else (None, None)
    meta_json: Optional[str] = None
    if metadata:
        try:
            meta_json = json.dumps(metadata, ensure_ascii=False)
        except (TypeError, ValueError):
            meta_json = None
    with _LOCK:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conv = conn.execute(
                "SELECT user_id, anonymous_id FROM conversations WHERE id=?",
                (conversation_id,),
            ).fetchone()
            if conv is None:
                conn.execute("ROLLBACK")
                return False
            if owner is not None and (conv[0] != uid or conv[1] != aid):
                conn.execute("ROLLBACK")
                return False
            conn.execute(
                "INSERT INTO messages(conversation_id, role, content, created_at, "
                "message_id, metadata_json) VALUES (?,?,?,?,?,?)",
                (conversation_id, role, content, time.time(), message_id, meta_json),
            )
            conn.execute(
                "UPDATE conversations SET updated_at=? WHERE id=?",
                (time.time(), conversation_id),
            )
            # 首条用户消息自动设为会话标题
            if role == "user":
                cnt = conn.execute(
                    "SELECT COUNT(*) FROM messages "
                    "WHERE conversation_id=? AND role='user'",
                    (conversation_id,),
                ).fetchone()[0]
                if cnt == 1:
                    conn.execute(
                        "UPDATE conversations SET title=? WHERE id=? AND title=?",
                        (_title_from(content), conversation_id, DEFAULT_TITLE),
                    )
            conn.commit()
            return True
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


def delete_conversation(conversation_id: str,
                        user_id: Optional[str] = None) -> bool:
    """删除会话及其全部消息；仅当归属匹配时删除，返回是否删除成功。

    ★ user_id 为 None 时直接拒绝删除 ★
    无归属会话不该被任何人删除。messages 通过外键 ON DELETE CASCADE 级联清理。
    """
    if not conversation_id or user_id is None:
        return False
    uid, aid = _split_owner(user_id)
    with _LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "DELETE FROM conversations WHERE id=? AND user_id IS ? AND anonymous_id IS ?",
                (conversation_id, uid, aid),
            )
            if cur.rowcount:
                # 外键开启时已级联删除；此处保留显式清理兼容未启用外键的旧连接
                conn.execute(
                    "DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()
