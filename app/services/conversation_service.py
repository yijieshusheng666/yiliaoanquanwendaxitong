"""会话业务服务：复用现有 chat_history 存储，只做归属校验封装。"""
from __future__ import annotations

from typing import List, Optional

from app.core.chat_history import (
    append,
    create_conversation,
    delete_conversation,
    get_conversation_owner,
    get_messages,
    list_conversations,
)


def create(user_id: str) -> str:
    if not user_id:
        raise ValueError("用户身份不能为空")
    return create_conversation(user_id)


def list_by_user(user_id: str) -> List[dict]:
    if not user_id:
        return []
    return list_conversations(user_id)


def get_detail(session_id: str, user_id: str) -> Optional[List[dict]]:
    owner = get_conversation_owner(session_id)
    if not user_id or owner != user_id:
        return None
    return get_messages(session_id, with_ids=True)


def remove(session_id: str, user_id: str) -> bool:
    if not user_id:
        return False
    return delete_conversation(session_id, user_id)


def append_message(session_id: str, role: str, content: str, user_id: str,
                   message_id: str = "", metadata: Optional[dict] = None) -> bool:
    if not user_id:
        return False
    return append(
        session_id, role, content,
        message_id=message_id or None,
        owner=user_id,
        metadata=metadata,
    )
