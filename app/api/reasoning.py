"""历史推理轨迹查询 API（V2 历史回放）。

安全要求：必须校验会话归属，不能仅凭 trace_id / message_id 就让任意访问者
读取他人的医疗对话推理记录。归属规则与 /api/history 完全一致：
管理员按 user_id，普通用户按浏览器匿名身份（HttpOnly Cookie / X-Anon-Id 兼容）。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from app.api.user_routes import get_optional_user
from app.core.chat_history import get_conversation_owner
from app.core.identity import identity_of
from app.core.reasoning.repository import ReasoningRepository

router = APIRouter(prefix="/api/reasoning", tags=["reasoning"])


def _forbidden():
    return JSONResponse(status_code=403, content={"detail": "无权访问该推理记录"})


def _authorize(trace: Optional[dict], uid: Optional[str]):
    """校验轨迹归属；返回 None 表示通过，否则返回错误响应。"""
    if trace is None:
        return JSONResponse(status_code=404, content={"detail": "推理记录不存在"})
    owner = get_conversation_owner(trace.get("conversation_id", ""))
    if uid is None or owner is None or owner != uid:
        return _forbidden()
    return None


def _anon_of(request: Request, x_anon_id: str) -> str:
    return getattr(request.state, "anonymous_id", "") or (x_anon_id or "")


@router.get("/message/{message_id}")
async def get_reasoning_by_message(
    message_id: str, request: Request,
    user: Optional[dict] = Depends(get_optional_user),
    x_anon_id: str = Header(default=""),
):
    """按助手消息 ID 查询对应推理轨迹（历史会话恢复分析过程用）。"""
    uid = identity_of(user, _anon_of(request, x_anon_id))
    trace = ReasoningRepository().get_trace_by_message(message_id)
    denied = _authorize(trace, uid)
    if denied is not None:
        return denied
    return trace


@router.get("/{trace_id}")
async def get_reasoning_trace(
    trace_id: str, request: Request,
    user: Optional[dict] = Depends(get_optional_user),
    x_anon_id: str = Header(default=""),
):
    """按推理轨迹 ID 查询完整轨迹（含事件与证据快照）。"""
    uid = identity_of(user, _anon_of(request, x_anon_id))
    trace = ReasoningRepository().get_trace(trace_id)
    denied = _authorize(trace, uid)
    if denied is not None:
        return denied
    return trace
