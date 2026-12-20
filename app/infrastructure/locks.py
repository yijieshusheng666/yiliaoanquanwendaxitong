"""跨进程互斥锁（P2-01）：基于原子创建的锁文件，兼容 Windows / Linux。

仅使用 asyncio.Lock 无法约束多进程（uvicorn --workers / 多容器共享卷），
因此索引重建使用本文件的 FileLock；同一进程内的线程同样互斥。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Optional

_THREAD_LOCKS: dict = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _thread_lock_for(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[key] = lock
        return lock


class LockTimeoutError(RuntimeError):
    pass


class FileLock:
    """可重入不要求，重复获取会等待；退出时自动释放并清理锁文件。"""

    def __init__(self, path: Path, timeout: float = 120.0,
                 stale_seconds: float = 600.0, poll: float = 0.05):
        self.path = Path(path)
        self.timeout = timeout
        self.stale_seconds = stale_seconds
        self.poll = poll
        self._thread_lock: Optional[threading.Lock] = None
        self._acquired = False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._thread_lock = _thread_lock_for(self.path)
        deadline = time.monotonic() + self.timeout
        if not self._thread_lock.acquire(timeout=self.timeout):
            raise LockTimeoutError(f"获取锁超时（进程内）：{self.path}")
        try:
            while True:
                try:
                    fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    try:
                        os.write(fd, f"{os.getpid()} {time.time():.3f}".encode("ascii"))
                    finally:
                        os.close(fd)
                    self._acquired = True
                    return
                except FileExistsError:
                    # 锁文件过期（持有进程异常退出）时清理后重试
                    try:
                        age = time.time() - self.path.stat().st_mtime
                        if age > self.stale_seconds:
                            self.path.unlink(missing_ok=True)
                            continue
                    except FileNotFoundError:
                        continue
                    if time.monotonic() >= deadline:
                        raise LockTimeoutError(f"获取锁超时（跨进程）：{self.path}")
                    time.sleep(self.poll)
        except Exception:
            self._thread_lock.release()
            raise

    def release(self) -> None:
        if self._acquired:
            try:
                self.path.unlink(missing_ok=True)
            finally:
                self._acquired = False
        if self._thread_lock is not None:
            try:
                self._thread_lock.release()
            finally:
                self._thread_lock = None

    def __enter__(self) -> "FileLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()
