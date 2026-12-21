"""推理事件记录器：统一管理事件序号、状态更新、证据关联与持久化降级。

设计要点：
1. 每次问答创建一条 trace（绑定 conversation_id + 助手消息 message_id）；
2. 事件带全局递增 sequence，running → completed/failed 通过 update 原地更新同一事件
   （保证顺序可恢复、前端按 sequence 替换而不产生重复条目）；
3. 证据快照单独入表，事件只保留 evidence_ids；
4. 持久化失败绝不影响问答：记录错误日志、标记审计记录不完整（persisted=False），
   事件仍通过 SSE 实时输出，但绝不伪装成已保存。
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.reasoning.repository import ReasoningRepository
from app.core.reasoning.schemas import (
    COMPLETED,
    EVENT_STAGE,
    EVENT_TOOL,
    FAILED,
    PROTOCOL_VERSION,
    RUNNING,
    ReasoningEvent,
    utcnow_iso,
)
from app.core.reasoning.stages import STAGES

logger = logging.getLogger("med_safety.reasoning")

_EVIDENCE_PUBLIC_FIELDS = (
    "id", "source_id", "chunk_id", "page", "evidence_type",
    "snapshot", "content_hash", "version", "created_at",
)


class ReasoningRecorder:
    def __init__(
        self,
        conversation_id: str = "",
        message_id: Optional[str] = None,
        question: str = "",
        *,
        repository: Optional[ReasoningRepository] = None,
    ):
        self.trace_id = str(uuid.uuid4())
        self.message_id = message_id or str(uuid.uuid4())
        self.conversation_id = conversation_id or ""
        self.question = question or ""
        self.repository = repository or ReasoningRepository()
        self.sequence = 0
        self.closed = False
        self.has_failed = False
        # 单调时钟计时：避免系统时间调整造成耗时错误
        self.started_monotonic = time.monotonic()
        self.duration_ms: Optional[int] = None
        # 没有会话归属（评测脚本/直接调用）时不落库，只输出实时事件
        self.persistence_enabled = bool(self.conversation_id)
        self.persistence_ok = True
        self.persistence_error = ""
        self._events: Dict[str, Dict[str, Any]] = {}
        self._evidence: Dict[str, Dict[str, Any]] = {}
        self._evidence_by_hash: Dict[str, str] = {}
        self._version_loaded = False
        self._index_version: Optional[str] = None

        if self.persistence_enabled:
            try:
                self.repository.create_trace(
                    trace_id=self.trace_id,
                    conversation_id=self.conversation_id,
                    message_id=self.message_id,
                    question=self.question,
                    protocol_version=PROTOCOL_VERSION,
                    started_at=utcnow_iso(),
                    status=RUNNING,
                )
            except Exception as exc:  # noqa: BLE001 - 记录失败不得中断问答
                self._degrade("create_trace", exc)

    # ---------- 状态 ----------
    @property
    def persisted(self) -> bool:
        """真实持久化成功才为 True；未落库或写入失败一律 False。"""
        return self.persistence_enabled and self.persistence_ok

    def _degrade(self, action: str, exc: Exception) -> None:
        if self.persistence_ok:
            self.persistence_error = f"{action}: {exc}"
            logger.error(
                "推理轨迹持久化失败（%s），降级为仅实时事件、不落库: %s",
                action, exc,
            )
        self.persistence_ok = False

    def _safe(self, action: str, fn, *args, **kwargs) -> None:
        if not self.persistence_enabled or not self.persistence_ok:
            return
        try:
            fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self._degrade(action, exc)

    def _current_index_version(self) -> Optional[str]:
        if not self._version_loaded:
            self._version_loaded = True
            try:
                from app.core.index_versioning import current_version
                cur = current_version()
                self._index_version = cur.get("name") if cur else None
            except Exception:  # noqa: BLE001 - 版本信息缺失不影响快照
                self._index_version = None
        return self._index_version

    # ---------- 事件 ----------
    def emit(
        self,
        stage: str,
        status: str,
        detail: str = "",
        *,
        title: Optional[str] = None,
        event_type: str = EVENT_STAGE,
        tool_name: Optional[str] = None,
        evidence_ids: Optional[List[str]] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """追加一条新事件并返回可直接 SSE 发送的字典。"""
        self.sequence += 1
        event = ReasoningEvent(
            id=str(uuid.uuid4()),
            trace_id=self.trace_id,
            message_id=self.message_id,
            sequence=self.sequence,
            event_type=event_type or EVENT_STAGE,
            stage=stage,
            status=status,
            title=title or STAGES.get(stage, stage),
            detail=detail or "",
            tool_name=tool_name,
            evidence_ids=list(evidence_ids or []),
            payload=dict(payload or {}),
            created_at=datetime.now(timezone.utc),
        ).model_dump(mode="json")
        self._events[event["id"]] = event
        if status == FAILED:
            self.has_failed = True
        self._safe("append_event", self.repository.append_event, event)
        if event["evidence_ids"]:
            self._safe("link_evidence", self.repository.link_evidence,
                       event["id"], event["evidence_ids"])
        return self._to_wire(event)

    def update(
        self,
        event_id: str,
        *,
        status: Optional[str] = None,
        detail: Optional[str] = None,
        title: Optional[str] = None,
        evidence_ids: Optional[List[str]] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """更新已存在事件（同一 sequence），用于 running→completed/failed 等状态流转。"""
        event = self._events.get(event_id)
        if event is None:
            # 事件丢失时兜底新建，绝不抛出异常打断医疗问答
            return self.emit(
                "analysis", status or COMPLETED, detail or "",
                title=title, payload=payload, evidence_ids=evidence_ids,
            )
        if status is not None:
            event["status"] = status
            if status == FAILED:
                self.has_failed = True
        if detail is not None:
            event["detail"] = detail
        if title is not None:
            event["title"] = title
        if evidence_ids is not None:
            event["evidence_ids"] = list(evidence_ids)
        if payload is not None:
            event["payload"] = dict(payload)
        self._safe("update_event", self.repository.update_event, event)
        if event.get("evidence_ids"):
            self._safe("link_evidence", self.repository.link_evidence,
                       event_id, event["evidence_ids"])
        return self._to_wire(event)

    # ---------- 工具调用 ----------
    def record_tool_start(
        self,
        tool_name: str,
        detail: str = "",
        *,
        title: Optional[str] = None,
        stage: str = "tool",
    ) -> Dict[str, Any]:
        """记录工具开始（同一次调用复用同一事件，结束时原地更新）。"""
        return self.emit(
            stage=stage,
            status=RUNNING,
            detail=detail or f"正在执行工具：{tool_name}",
            title=title or "医学工具调用",
            event_type=EVENT_TOOL,
            tool_name=tool_name,
        )

    def record_tool_complete(
        self,
        event_id: str,
        tool_name: str,
        detail: str = "",
        evidence_ids=None,
        failed: bool = False,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """更新工具调用状态（running → completed / failed），不新开时间线位置。"""
        ids = list(evidence_ids or [])
        data: Dict[str, Any] = {
            "tool_status": "failed" if failed else "completed",
            "evidence_count": len(ids),
        }
        if payload:
            data.update(payload)
        return self.update(
            event_id,
            status=FAILED if failed else COMPLETED,
            detail=detail,
            evidence_ids=ids,
            payload=data,
        )

    # ---------- 证据 ----------
    def record_evidence(
        self,
        *,
        evidence_type: str,
        source_id: str,
        snapshot: Dict[str, Any],
        chunk_id: Optional[str] = None,
        page: Optional[int] = None,
    ) -> str:
        """记录一条证据快照并返回 evidence_id（同内容在本次轨迹内去重复用）。"""
        canonical = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        content_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        existing = self._evidence_by_hash.get(content_hash)
        if existing:
            return existing

        evidence_id = "ev_" + uuid.uuid4().hex[:16]
        record = {
            "id": evidence_id,
            "trace_id": self.trace_id,
            "event_id": None,
            "source_id": source_id or "",
            "chunk_id": chunk_id,
            "page": page,
            "evidence_type": evidence_type,
            "snapshot": snapshot,
            "content_hash": content_hash,
            "version": self._current_index_version(),
            "created_at": utcnow_iso(),
        }
        self._evidence[evidence_id] = record
        self._evidence_by_hash[content_hash] = evidence_id
        self._safe("append_evidence", self.repository.append_evidence, record)
        return evidence_id

    # ---------- 结束 ----------
    def fail_running(self, detail: Optional[str] = None) -> List[Dict[str, Any]]:
        """异常终止时把所有仍处于 running 的事件落为 failed，返回更新后的事件。"""
        updates: List[Dict[str, Any]] = []
        for event in list(self._events.values()):
            if event["status"] != RUNNING:
                continue
            event["status"] = FAILED
            if detail is not None:
                event["detail"] = detail
            self.has_failed = True
            self._safe("update_event", self.repository.update_event, event)
            updates.append(self._to_wire(event))
        return updates

    def finish(self, status: str = COMPLETED) -> bool:
        """结束轨迹；失败时把仍处于 running 的事件一并落为 failed。"""
        if self.closed:
            return self.persisted
        if status == FAILED:
            self.fail_running()
        self.duration_ms = round(
            (time.monotonic() - self.started_monotonic) * 1000)
        self._safe("finish_trace", self.repository.finish_trace,
                   self.trace_id, status, utcnow_iso(), self.duration_ms)
        self.closed = True
        return self.persisted

    # ---------- 序列化 ----------
    def _evidence_public(self, evidence_id: str) -> Optional[Dict[str, Any]]:
        record = self._evidence.get(evidence_id)
        if record is None:
            return None
        return {k: record.get(k) for k in _EVIDENCE_PUBLIC_FIELDS}

    def _to_wire(self, event: Dict[str, Any]) -> Dict[str, Any]:
        wire = dict(event)
        wire["type"] = "reasoning"
        wire["evidence"] = [
            item for item in (self._evidence_public(eid)
                              for eid in event.get("evidence_ids", []))
            if item is not None
        ]
        return wire
