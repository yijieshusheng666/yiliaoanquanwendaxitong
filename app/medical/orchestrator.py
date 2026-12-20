"""统一医疗问答编排入口（P1-02）。

/api/chat 与 /api/qa 等所有问答入口必须经由此处调用同一个 answer_stream，
保证急症护栏、引用校验、附件限制、安全后置校验在任何模式（在线/离线/Agent）下一致生效。
"""
from __future__ import annotations

from typing import Any, AsyncGenerator, Dict, List, Optional

from app.config import DISCLAIMER
from app.core.service import _events_to_result, answer_stream


async def process_question_stream(
    question: str,
    *,
    session_id: str = "",
    history: Optional[List[dict]] = None,
    online: Optional[bool] = None,
    attachment_context: str = "",
    user_context: Optional[Dict[str, Any]] = None,
) -> AsyncGenerator[dict, None]:
    # 兼容 process_question(question, session_id, user_context) 的调用形态：
    # 调用方上下文不是可信聊天历史，不注入模型
    if isinstance(history, dict) and user_context is None:
        user_context = history
        history = None
    async for ev in answer_stream(
        question, history, online=online, conversation_id=session_id,
        attachment_context=attachment_context,
    ):
        yield ev


async def process_question(
    question: str,
    session_id: str = "",
    history: Optional[List[dict]] = None,
    *,
    online: Optional[bool] = None,
    attachment_context: str = "",
    user_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """非流式聚合：返回统一结构（答案、证据、路径、急症状态等）。"""
    events = []
    async for ev in process_question_stream(
        question, session_id=session_id, history=history,
        online=online, attachment_context=attachment_context,
        user_context=user_context,
    ):
        events.append(ev)
    result = _events_to_result(events)
    emergency = bool(result.get("emergency"))
    result.setdefault("disclaimer", DISCLAIMER.strip())
    result["risk_level"] = "emergency" if emergency else (
        "high" if "高风险" in result.get("answer", "") else "low"
    )
    result["insufficient_evidence"] = any(
        e.get("type") == "done" and e.get("no_match") for e in events
    )
    return result
