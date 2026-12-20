"""反馈闭环：点踩问题进入争议队列，管理员审核并可将纠错知识回流知识库。

存储 SQLite（outputs/review.db）：
- 同一问题的重复点踩去重合并（count 累加）；
- 每条记录有唯一 review_id（UUID），用于幂等回流；
- 状态机：pending -> resolved / ignored；resolved 后可进入 reflow:
  none -> pending -> applied（重复审核/重复回流不会重复追加知识）。

P2-02：重复调用 resolve/reflow 是幂等的，不能每次调用都向知识文件追加内容。
"""
from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from typing import Dict, List, Tuple

from app.config import OUTPUT_DIR

_db_path = OUTPUT_DIR / "review.db"
_lock = threading.Lock()

STATUS_PENDING = "pending"
STATUS_RESOLVED = "resolved"
STATUS_IGNORED = "ignored"

REFLOW_NONE = "none"
REFLOW_PENDING = "pending"
REFLOW_APPLIED = "applied"

_COLS = ("id, review_id, question, answer, session_id, user_id, count, status, "
         "note, reviewed_by, created_at, reviewed_at, reflow_status, reflowed_at")
_KEYS = ["id", "review_id", "question", "answer", "session_id", "user_id",
         "count", "status", "note", "reviewed_by", "created_at", "reviewed_at",
         "reflow_status", "reflowed_at"]


def _connect() -> sqlite3.Connection:
    _db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_db_path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS review_items ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "review_id TEXT,"
        "question TEXT NOT NULL,"
        "answer TEXT NOT NULL,"
        "session_id TEXT,"
        "user_id TEXT,"
        "count INTEGER NOT NULL DEFAULT 1,"
        "status TEXT NOT NULL DEFAULT 'pending',"
        "note TEXT,"
        "reviewed_by TEXT,"
        "created_at REAL NOT NULL,"
        "reviewed_at REAL,"
        "reflow_status TEXT NOT NULL DEFAULT 'none',"
        "reflowed_at REAL)"
    )
    _ensure_columns(conn)
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_review_review_id "
        "ON review_items(review_id) WHERE review_id IS NOT NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_review_status ON review_items(status)")
    conn.commit()
    return conn


def _ensure_columns(conn: sqlite3.Connection) -> None:
    cols = [r[1] for r in conn.execute("PRAGMA table_info(review_items)").fetchall()]
    if "review_id" not in cols:
        conn.execute("ALTER TABLE review_items ADD COLUMN review_id TEXT")
    if "reflow_status" not in cols:
        conn.execute(
            "ALTER TABLE review_items ADD COLUMN reflow_status TEXT NOT NULL DEFAULT 'none'")
    if "reflowed_at" not in cols:
        conn.execute("ALTER TABLE review_items ADD COLUMN reflowed_at REAL")
    # 回填旧记录的 review_id，保证每条回流记录有唯一幂等键
    rows = conn.execute(
        "SELECT id FROM review_items WHERE review_id IS NULL").fetchall()
    for (row_id,) in rows:
        conn.execute("UPDATE review_items SET review_id=? WHERE id=?",
                     (uuid.uuid4().hex, row_id))


def _row(r) -> Dict:
    return dict(zip(_KEYS, r))


def enqueue(question: str, answer: str, session_id: str = "",
            user_id: str = "") -> int:
    """点踩时入队；同一问题已有 pending 记录则累加 count 并复用（去重）。"""
    question = (question or "").strip()[:500]
    answer = (answer or "").strip()[:2000]
    if not question:
        return -1
    with _lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT id FROM review_items WHERE question=? AND status=? LIMIT 1",
                (question, STATUS_PENDING)).fetchone()
            if row:
                conn.execute(
                    "UPDATE review_items SET count = count + 1, created_at=? WHERE id=?",
                    (time.time(), row[0]))
                conn.commit()
                return row[0]
            cur = conn.execute(
                "INSERT INTO review_items"
                "(review_id, question, answer, session_id, user_id, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (uuid.uuid4().hex, question, answer, session_id, user_id, time.time()))
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()


def list_reviews(status: str = "") -> List[Dict]:
    with _lock:
        conn = _connect()
        try:
            if status in (STATUS_PENDING, STATUS_RESOLVED, STATUS_IGNORED):
                rows = conn.execute(
                    f"SELECT {_COLS} FROM review_items WHERE status=? ORDER BY id DESC",
                    (status,)).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {_COLS} FROM review_items ORDER BY id DESC").fetchall()
        finally:
            conn.close()
    return [_row(r) for r in rows]


def summary() -> Dict:
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT status, COUNT(*) FROM review_items GROUP BY status").fetchall()
        finally:
            conn.close()
    d = {s: 0 for s in (STATUS_PENDING, STATUS_RESOLVED, STATUS_IGNORED)}
    for status, n in rows:
        if status in d:
            d[status] = n
    d["total"] = sum(d.values())
    return d


def resolve(review_id: int, status: str, note: str = "",
            reviewed_by: str = "") -> bool:
    """状态流转：pending -> resolved/ignored。

    幂等：重复以相同状态调用返回 True；已处理为其他状态时拒绝（False）。
    """
    if status not in (STATUS_RESOLVED, STATUS_IGNORED):
        return False
    with _lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT status FROM review_items WHERE id=?", (review_id,)).fetchone()
            if not row:
                return False
            current = row[0]
            if current == status:
                # 幂等重复请求：保留原始审核信息
                return True
            if current != STATUS_PENDING:
                return False
            cur = conn.execute(
                "UPDATE review_items SET status=?, note=?, reviewed_by=?, reviewed_at=? "
                "WHERE id=? AND status=?",
                (status, note, reviewed_by, time.time(), review_id, STATUS_PENDING))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def claim_reflow(review_id: int) -> Tuple[bool, bool]:
    """原子申请回流：返回 (本次可执行, 已应用过)。

    状态: none -> pending -> applied；已 applied 时返回 (False, True)，
    调用方应直接返回既有结果，不得再次追加知识文件。
    """
    with _lock:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT status, reflow_status FROM review_items WHERE id=?",
                (review_id,)).fetchone()
            if not row or row[0] != STATUS_RESOLVED:
                return False, False
            if row[1] == REFLOW_APPLIED:
                return False, True
            if row[1] == REFLOW_PENDING:
                return False, False
            cur = conn.execute(
                "UPDATE review_items SET reflow_status=?, reflowed_at=? "
                "WHERE id=? AND reflow_status=?",
                (REFLOW_PENDING, time.time(), review_id, REFLOW_NONE))
            conn.commit()
            return cur.rowcount > 0, False
        finally:
            conn.close()


def mark_reflow_applied(review_id: int) -> None:
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE review_items SET reflow_status=?, reflowed_at=? WHERE id=?",
                (REFLOW_APPLIED, time.time(), review_id))
            conn.commit()
        finally:
            conn.close()


def release_reflow(review_id: int) -> None:
    """回流写入失败时释放占位，允许重试。"""
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE review_items SET reflow_status=? WHERE id=? AND reflow_status=?",
                (REFLOW_NONE, review_id, REFLOW_PENDING))
            conn.commit()
        finally:
            conn.close()
