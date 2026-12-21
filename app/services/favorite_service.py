"""收藏服务：数据存放在独立业务库，按用户身份隔离。"""
from __future__ import annotations

import time
import uuid
from typing import List, Optional

from app.db.connection import get_connection


def list_favorites(user_id: str) -> List[dict]:
    if not user_id:
        return []
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, message_id, title, content, created_at
            FROM favorites
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_favorite(user_id: str, message_id: str, title: str, content: str) -> dict:
    if not user_id or not message_id:
        raise ValueError("收藏参数不完整")
    favorite_id = uuid.uuid4().hex
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO favorites(id, user_id, message_id, title, content, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, message_id) DO UPDATE SET
                title = excluded.title,
                content = excluded.content
            """,
            (favorite_id, user_id, message_id, title or "", content or "", int(time.time())),
        )
        row = conn.execute(
            """
            SELECT id, message_id, title, content, created_at
            FROM favorites WHERE user_id = ? AND message_id = ?
            """,
            (user_id, message_id),
        ).fetchone()
    return dict(row)


def remove_favorite(user_id: str, message_id: str) -> bool:
    if not user_id or not message_id:
        return False
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM favorites WHERE user_id = ? AND message_id = ?",
            (user_id, message_id),
        )
        return cursor.rowcount > 0


def get_favorite(user_id: str, favorite_id: str) -> Optional[dict]:
    if not user_id or not favorite_id:
        return None
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, message_id, title, content, created_at
            FROM favorites WHERE user_id = ? AND id = ?
            """,
            (user_id, favorite_id),
        ).fetchone()
    return dict(row) if row else None
