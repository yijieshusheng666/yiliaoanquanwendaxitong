"""推理轨迹持久化：SQLite 标准库实现，与会话库共用 chat_history.db。

表结构（与方案一致，附证据快照表）：
- reasoning_traces    一次问答一条轨迹（message_id 唯一）
- reasoning_events    轨迹中的独立事件（trace_id + sequence 唯一）
- reasoning_evidence  证据快照（文档版本 + 哈希，避免说明书更新后历史依据失真）

数据库路径复用 app.core.chat_history._DB_PATH（每次调用时解析），
因此测试中对 chat_history._DB_PATH 的临时库重定向同样作用于本模块。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import app.core.chat_history as chat_history

_LOCK = threading.Lock()

_SCHEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS reasoning_traces ("
    "id TEXT PRIMARY KEY,"
    "conversation_id TEXT NOT NULL,"
    "message_id TEXT NOT NULL UNIQUE,"
    "question TEXT NOT NULL,"
    "status TEXT NOT NULL,"
    "protocol_version TEXT NOT NULL DEFAULT 'v2',"
    "started_at TEXT NOT NULL,"
    "completed_at TEXT,"
    "duration_ms INTEGER)",
    "CREATE INDEX IF NOT EXISTS idx_reasoning_traces_conv "
    "ON reasoning_traces(conversation_id)",
    "CREATE TABLE IF NOT EXISTS reasoning_events ("
    "id TEXT PRIMARY KEY,"
    "trace_id TEXT NOT NULL,"
    "sequence INTEGER NOT NULL,"
    "event_type TEXT NOT NULL,"
    "stage TEXT NOT NULL,"
    "status TEXT NOT NULL,"
    "title TEXT NOT NULL,"
    "detail TEXT NOT NULL DEFAULT '',"
    "tool_name TEXT,"
    "evidence_ids TEXT NOT NULL DEFAULT '[]',"
    "payload TEXT NOT NULL DEFAULT '{}',"
    "created_at TEXT NOT NULL,"
    "UNIQUE(trace_id, sequence))",
    "CREATE INDEX IF NOT EXISTS idx_reasoning_events_trace "
    "ON reasoning_events(trace_id, sequence)",
    "CREATE TABLE IF NOT EXISTS reasoning_evidence ("
    "id TEXT PRIMARY KEY,"
    "trace_id TEXT NOT NULL,"
    "event_id TEXT,"
    "source_id TEXT,"
    "chunk_id TEXT,"
    "page INTEGER,"
    "evidence_type TEXT NOT NULL,"
    "snapshot TEXT NOT NULL,"
    "content_hash TEXT NOT NULL,"
    "version TEXT,"
    "created_at TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS idx_reasoning_evidence_trace "
    "ON reasoning_evidence(trace_id)",
)


def _loads(raw: Optional[str], default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class ReasoningRepository:
    """推理轨迹 / 事件 / 证据的数据库读写入口（不暴露 ORM 细节）。"""

    def __init__(self, db_path: Optional[Path] = None):
        self._db_path = db_path

    def _resolve_path(self) -> Path:
        return self._db_path if self._db_path is not None else chat_history._DB_PATH

    def _connect(self) -> sqlite3.Connection:
        path = self._resolve_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=5)
        conn.row_factory = sqlite3.Row
        for stmt in _SCHEMA_SQL:
            conn.execute(stmt)
        # 兼容 V2 旧库：推理耗时字段为增量列，缺失时自动补齐
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(reasoning_traces)")}
        if "duration_ms" not in cols:
            conn.execute("ALTER TABLE reasoning_traces ADD COLUMN duration_ms INTEGER")
        conn.commit()
        return conn

    # ---------- 写入 ----------
    def create_trace(self, *, trace_id: str, conversation_id: str,
                     message_id: str, question: str,
                     protocol_version: str, started_at: str,
                     status: str = "running") -> Dict[str, Any]:
        trace = {
            "trace_id": trace_id,
            "conversation_id": conversation_id,
            "message_id": message_id,
            "question": question,
            "status": status,
            "protocol_version": protocol_version,
            "started_at": started_at,
            "completed_at": None,
        }
        with _LOCK:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO reasoning_traces(id, conversation_id, message_id, "
                    "question, status, protocol_version, started_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (trace_id, conversation_id, message_id, question, status,
                     protocol_version, started_at),
                )
                conn.commit()
            finally:
                conn.close()
        return trace

    def append_event(self, event: Dict[str, Any]) -> None:
        with _LOCK:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO reasoning_events(id, trace_id, sequence, event_type, "
                    "stage, status, title, detail, tool_name, evidence_ids, payload, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (event["id"], event["trace_id"], int(event["sequence"]),
                     event["event_type"], event["stage"], event["status"],
                     event["title"], event.get("detail", ""),
                     event.get("tool_name"),
                     _dumps(event.get("evidence_ids", [])),
                     _dumps(event.get("payload", {})),
                     event["created_at"]),
                )
                conn.commit()
            finally:
                conn.close()

    def update_event(self, event: Dict[str, Any]) -> None:
        with _LOCK:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE reasoning_events SET event_type=?, stage=?, status=?, "
                    "title=?, detail=?, tool_name=?, evidence_ids=?, payload=? "
                    "WHERE id=?",
                    (event["event_type"], event["stage"], event["status"],
                     event["title"], event.get("detail", ""),
                     event.get("tool_name"),
                     _dumps(event.get("evidence_ids", [])),
                     _dumps(event.get("payload", {})),
                     event["id"]),
                )
                conn.commit()
            finally:
                conn.close()

    def link_evidence(self, event_id: str, evidence_ids: List[str]) -> None:
        if not evidence_ids:
            return
        with _LOCK:
            conn = self._connect()
            try:
                conn.executemany(
                    "UPDATE reasoning_evidence SET event_id=? "
                    "WHERE id=? AND event_id IS NULL",
                    [(event_id, eid) for eid in evidence_ids],
                )
                conn.commit()
            finally:
                conn.close()

    def append_evidence(self, evidence: Dict[str, Any]) -> None:
        with _LOCK:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO reasoning_evidence(id, trace_id, event_id, source_id, "
                    "chunk_id, page, evidence_type, snapshot, content_hash, version, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (evidence["id"], evidence["trace_id"], evidence.get("event_id"),
                     evidence.get("source_id"), evidence.get("chunk_id"),
                     evidence.get("page"), evidence["evidence_type"],
                     _dumps(evidence["snapshot"]), evidence["content_hash"],
                     evidence.get("version"), evidence["created_at"]),
                )
                conn.commit()
            finally:
                conn.close()

    def finish_trace(self, trace_id: str, status: str,
                     completed_at: str,
                     duration_ms: Optional[int] = None) -> None:
        with _LOCK:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE reasoning_traces SET status=?, completed_at=?, "
                    "duration_ms=? WHERE id=?",
                    (status, completed_at, duration_ms, trace_id),
                )
                conn.commit()
            finally:
                conn.close()

    def delete_by_conversation(self, conversation_id: str) -> None:
        """删除会话时级联清理其全部推理轨迹、事件与证据。"""
        with _LOCK:
            conn = self._connect()
            try:
                conn.execute(
                    "DELETE FROM reasoning_evidence WHERE trace_id IN "
                    "(SELECT id FROM reasoning_traces WHERE conversation_id=?)",
                    (conversation_id,),
                )
                conn.execute(
                    "DELETE FROM reasoning_events WHERE trace_id IN "
                    "(SELECT id FROM reasoning_traces WHERE conversation_id=?)",
                    (conversation_id,),
                )
                conn.execute(
                    "DELETE FROM reasoning_traces WHERE conversation_id=?",
                    (conversation_id,),
                )
                conn.commit()
            finally:
                conn.close()

    # ---------- 读取 ----------
    def get_trace(self, trace_id: str) -> Optional[Dict[str, Any]]:
        if not trace_id:
            return None
        with _LOCK:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM reasoning_traces WHERE id=?", (trace_id,)
                ).fetchone()
                if row is None:
                    return None
                events = conn.execute(
                    "SELECT * FROM reasoning_events WHERE trace_id=? ORDER BY sequence ASC",
                    (trace_id,),
                ).fetchall()
                evidence = conn.execute(
                    "SELECT * FROM reasoning_evidence WHERE trace_id=? "
                    "ORDER BY created_at ASC, id ASC",
                    (trace_id,),
                ).fetchall()
            finally:
                conn.close()
        return self._build_trace(row, events, evidence)

    def get_trace_by_message(self, message_id: str) -> Optional[Dict[str, Any]]:
        if not message_id:
            return None
        with _LOCK:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT * FROM reasoning_traces WHERE message_id=?", (message_id,)
                ).fetchone()
                if row is None:
                    return None
                trace_id = row["id"]
                events = conn.execute(
                    "SELECT * FROM reasoning_events WHERE trace_id=? ORDER BY sequence ASC",
                    (trace_id,),
                ).fetchall()
                evidence = conn.execute(
                    "SELECT * FROM reasoning_evidence WHERE trace_id=? "
                    "ORDER BY created_at ASC, id ASC",
                    (trace_id,),
                ).fetchall()
            finally:
                conn.close()
        return self._build_trace(row, events, evidence)

    @staticmethod
    def _build_trace(row: sqlite3.Row, events: List[sqlite3.Row],
                     evidence: List[sqlite3.Row]) -> Dict[str, Any]:
        return {
            "trace_id": row["id"],
            "conversation_id": row["conversation_id"],
            "message_id": row["message_id"],
            "question": row["question"],
            "status": row["status"],
            "protocol_version": row["protocol_version"],
            "started_at": row["started_at"],
            "completed_at": row["completed_at"],
            "duration_ms": row["duration_ms"],
            "events": [
                {
                    "id": e["id"],
                    "trace_id": e["trace_id"],
                    "sequence": e["sequence"],
                    "event_type": e["event_type"],
                    "stage": e["stage"],
                    "status": e["status"],
                    "title": e["title"],
                    "detail": e["detail"],
                    "tool_name": e["tool_name"],
                    "evidence_ids": _loads(e["evidence_ids"], []),
                    "payload": _loads(e["payload"], {}),
                    "created_at": e["created_at"],
                }
                for e in events
            ],
            "evidence": [
                {
                    "id": v["id"],
                    "trace_id": v["trace_id"],
                    "event_id": v["event_id"],
                    "source_id": v["source_id"],
                    "chunk_id": v["chunk_id"],
                    "page": v["page"],
                    "evidence_type": v["evidence_type"],
                    "snapshot": _loads(v["snapshot"], {}),
                    "content_hash": v["content_hash"],
                    "version": v["version"],
                    "created_at": v["created_at"],
                }
                for v in evidence
            ],
        }
