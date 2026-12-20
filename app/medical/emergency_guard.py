"""急症护栏状态机（P1-05）：单轮规则 + 会话级急症状态。

状态流转：
NORMAL --检测到急症--> EMERGENCY_ACTIVE --用户继续追问--> 仍保持 EMERGENCY_ACTIVE
只有明确的事件结束/安全处置表述（如「已拨打120」「已到医院」）才退出急症状态。
急症状态落库到 chat_history.db 的 emergency_states 表，服务重启后仍保持。
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import app.core.chat_history as chat_history
from app.core.guardrails import check_emergency

_LOCK = threading.Lock()
STATUS_ACTIVE = "active"

# 明确的急救已处置/结束表述（仅在这些强表述且无急症关键词时才允许退出急症状态）
_RESOLUTION_RE = re.compile(
    r"已(?:经)?(?:拨打|呼叫|联系)(?:了)?\s*120"
    r"|救护车(?:已经|已)?到"
    r"|已(?:经)?到(?:了)?医院"
    r"|已(?:经)?(?:就医|住院)"
    r"|(?:医生|急救人员)(?:已经|已)?(?:处理|到场|接手)"
)


@dataclass
class EmergencyDecision:
    is_emergency: bool
    keyword: Optional[str] = None
    emergency_type: Optional[str] = None
    state_active: bool = False
    event_id: Optional[str] = None
    resolved_from_state: bool = False


def _db_path() -> Path:
    return chat_history._DB_PATH


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS emergency_states ("
        "session_id TEXT PRIMARY KEY,"
        "status TEXT NOT NULL,"
        "emergency_type TEXT,"
        "triggered_at REAL NOT NULL,"
        "last_checked_at REAL NOT NULL,"
        "event_id TEXT)"
    )
    conn.commit()
    return conn


def _activate(session_id: str, emergency_type: str, event_id: str) -> None:
    now = time.time()
    with _LOCK:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO emergency_states(session_id, status, emergency_type, "
                "triggered_at, last_checked_at, event_id) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(session_id) DO UPDATE SET status=excluded.status, "
                "emergency_type=excluded.emergency_type, last_checked_at=excluded.last_checked_at, "
                "event_id=CASE WHEN emergency_states.status=? THEN emergency_states.event_id "
                "ELSE excluded.event_id END",
                (session_id, STATUS_ACTIVE, emergency_type, now, now, event_id, STATUS_ACTIVE),
            )
            conn.commit()
        finally:
            conn.close()


def _get_active(session_id: str) -> Optional[dict]:
    if not session_id:
        return None
    with _LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT session_id, status, emergency_type, triggered_at, "
                "last_checked_at, event_id FROM emergency_states "
                "WHERE session_id=? AND status=?",
                (session_id, STATUS_ACTIVE),
            ).fetchone()
        finally:
            conn.close()
    if not row:
        return None
    return {"session_id": row[0], "status": row[1], "emergency_type": row[2],
            "triggered_at": row[3], "last_checked_at": row[4], "event_id": row[5]}


def _touch(session_id: str) -> None:
    with _LOCK:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE emergency_states SET last_checked_at=? WHERE session_id=?",
                (time.time(), session_id),
            )
            conn.commit()
        finally:
            conn.close()


def clear(session_id: str) -> None:
    """清除指定会话的急症状态（会话删除或明确安全处置时调用）。"""
    if not session_id:
        return
    with _LOCK:
        conn = _connect()
        try:
            conn.execute("DELETE FROM emergency_states WHERE session_id=?", (session_id,))
            conn.commit()
        finally:
            conn.close()


def get_state(session_id: str) -> Optional[dict]:
    return _get_active(session_id)


async def check(question: str, history: Optional[List[dict]] = None,
                session_id: str = "") -> EmergencyDecision:
    """三层急症判定：规则层（含口语/错别字扩展）+ 会话状态层。"""
    keyword = check_emergency(question or "")
    if keyword:
        event_id = uuid.uuid4().hex
        if session_id:
            _activate(session_id, keyword, event_id)
        return EmergencyDecision(is_emergency=True, keyword=keyword,
                                 emergency_type=keyword, state_active=False,
                                 event_id=event_id)

    state = _get_active(session_id)
    if state:
        if _RESOLUTION_RE.search(question or ""):
            clear(session_id)
            return EmergencyDecision(is_emergency=False, resolved_from_state=True)
        _touch(session_id)
        return EmergencyDecision(
            is_emergency=True,
            keyword=None,
            emergency_type=state.get("emergency_type"),
            state_active=True,
            event_id=state.get("event_id"),
        )
    return EmergencyDecision(is_emergency=False)
