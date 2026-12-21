"""推理轨迹事件的数据结构、状态常量与协议版本。

状态语义：
- running   执行中
- completed 已执行并完成
- warning   已执行但存在告警（如引用校验未通过）
- failed    执行失败
- skipped   未执行（未执行的检查绝不能显示为已通过）
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

PROTOCOL_VERSION = "v2"

RUNNING = "running"
COMPLETED = "completed"
WARNING = "warning"
FAILED = "failed"
SKIPPED = "skipped"

# 终态：不再变化的阶段/工具结果（前端用于统计进度）
TERMINAL_STATUSES = (COMPLETED, WARNING, FAILED, SKIPPED)

# 统一状态集合（后端校验与前端类型保持一致）
REASONING_STATUSES = {RUNNING, COMPLETED, WARNING, FAILED, SKIPPED}

# 事件类型
EVENT_STAGE = "stage"
EVENT_TOOL = "tool"
EVENT_EVIDENCE = "evidence"
EVENT_SAFETY = "safety"
EVENT_VERIFICATION = "verification"
EVENT_ERROR = "error"

# 统一事件类型集合（沿用 V2 已落库的事件类型，兼容历史轨迹）
REASONING_EVENT_TYPES = {
    EVENT_STAGE,
    EVENT_TOOL,
    EVENT_EVIDENCE,
    EVENT_SAFETY,
    EVENT_VERIFICATION,
    EVENT_ERROR,
}


def utcnow_iso() -> str:
    """统一使用带时区的 ISO 时间字符串（与前端 Date 可直接解析）。"""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class ReasoningEvent(BaseModel):
    """单条推理事件。

    持久化时拆分为独立事件行（不做「整段 JSON 存储」），
    证据正文不放在 payload 中，只保留 evidence_ids 关联 reasoning_evidence。
    """

    id: str
    trace_id: str
    message_id: str
    sequence: int
    event_type: str = EVENT_STAGE
    stage: str
    status: str
    title: str
    detail: str = ""
    tool_name: Optional[str] = None
    evidence_ids: List[str] = Field(default_factory=list)
    payload: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
