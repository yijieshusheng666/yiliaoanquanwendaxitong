"""独立业务库连接。

该库与现有会话/推理/审计存储隔离，避免未经核验就改动原表结构。
测试可通过环境变量或 monkeypatch ``DB_PATH`` 使用隔离数据库。
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import BASE_DIR

DB_PATH = Path(os.getenv("MEDSAFE_PRODUCT_DB", str(BASE_DIR / "outputs" / "product.db")))


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
