"""请求滥用控制（P1-07）：进程内滑动窗口限流。

部署说明：多实例部署时需改用 Redis 等共享存储；单机/单容器内使用本模块即可。
限流维度由调用方传入 key（如 chat:<uid>、login:ip:<ip>、login:account:<name>）。
"""
from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from app.config import (CHAT_RATE_LIMIT_PER_MINUTE, FEEDBACK_RATE_LIMIT_PER_MINUTE,
                        LOGIN_RATE_LIMIT_PER_MINUTE, RATE_LIMIT_ENABLED)

_WINDOW_SECONDS = 60.0


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float = _WINDOW_SECONDS) -> Tuple[bool, int]:
        """记录一次请求。返回 (allowed, retry_after_seconds)。"""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= now - window:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1, math.ceil(bucket[0] + window - now))
                return False, retry
            bucket.append(now)
            return True, 0

    def check(self, key: str, limit: int, window: float = _WINDOW_SECONDS) -> Tuple[bool, int]:
        """只读检查（不计数），用于校验当前是否已超限。"""
        if limit <= 0:
            return True, 0
        now = time.monotonic()
        with self._lock:
            bucket = self._events.get(key)
            if not bucket:
                return True, 0
            while bucket and bucket[0] <= now - window:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1, math.ceil(bucket[0] + window - now))
                return False, retry
            return True, 0

    def reset(self, key: str = "") -> None:
        with self._lock:
            if key:
                self._events.pop(key, None)
            else:
                self._events.clear()


limiter = SlidingWindowLimiter()


def check_rate_limit(key: str, limit: int, window: float = _WINDOW_SECONDS,
                     *, enabled: bool | None = None) -> Tuple[bool, int]:
    active = RATE_LIMIT_ENABLED if enabled is None else enabled
    if not active:
        return True, 0
    return limiter.hit(key, limit, window)


def reset_rate_limits(key: str = "") -> None:
    limiter.reset(key)


def chat_limit() -> int:
    return CHAT_RATE_LIMIT_PER_MINUTE


def feedback_limit() -> int:
    return FEEDBACK_RATE_LIMIT_PER_MINUTE


def login_limit() -> int:
    return LOGIN_RATE_LIMIT_PER_MINUTE
