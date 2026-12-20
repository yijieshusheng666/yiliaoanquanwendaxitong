"""访问者身份标识：管理员按 user_id，普通用户按浏览器匿名 id 隔离。"""
from __future__ import annotations

import re
import secrets
from typing import Optional, Tuple

_ANON_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")
ANON_PREFIX = "anon_"

# P1-06：游客匿名身份通过 HttpOnly Cookie 维护（旧客户端 X-Anon-Id 头继续兼容）
ANONYMOUS_COOKIE = "anonymous_session"
ANONYMOUS_COOKIE_MAX_AGE = 7 * 24 * 3600


def identity_of(user: Optional[dict], anon_id: str = "") -> Optional[str]:
    """返回会话归属标识：管理员用 user_id，普通用户用浏览器匿名 id。

    ★ 返回 None 而不是空串 ★
    chat_history 的过滤是``WHERE user_id IS ?`` / ``anonymous_id IS ?``。SQLite 里
    ``IS NULL`` 只匹配真正的 NULL，**不会**匹配空字符串''。
    所以「无归属」必须用 None（→ NULL），若用 '' 会让所有无标识的请求
    互相看到对方的会话——那等于把旧的公共空间换了个名字，泄露依旧。
    """
    if user:
        return str(user["id"])
    anon_id = (anon_id or "").strip()
    # 格式非法（含中文/超长/含 SQL 元字符）时按「无归属」处理，不给任何共享空间
    return f"{ANON_PREFIX}{anon_id}" if _ANON_RE.match(anon_id) else None


def new_anonymous_id() -> str:
    """使用密码学安全随机数生成游客匿名身份（43 字符 URL-safe token）。"""
    return secrets.token_urlsafe(32)


def resolve_anonymous_id(cookie_value: str = "",
                         header_value: str = "") -> Tuple[str, bool]:
    """解析游客匿名身份，返回 (anonymous_id, 是否需要写回 Cookie)。

    优先级：兼容头 X-Anon-Id（旧客户端/测试）> Cookie > 新生成。
    匿名 id 以 HttpOnly Cookie 持久化，避免 localStorage 被 XSS 读取。
    """
    header_value = (header_value or "").strip()
    cookie_value = cookie_value or ""
    if _ANON_RE.match(header_value):
        return header_value, cookie_value != header_value
    if _ANON_RE.match(cookie_value):
        return cookie_value, False
    return new_anonymous_id(), True
