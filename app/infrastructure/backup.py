"""SQLite 备份工具（P2-09）：使用 SQLite Online Backup API，运行中也可安全备份。"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Union


def backup_sqlite(src: Union[str, Path], dst: Union[str, Path]) -> Path:
    """把 src 数据库热备份到 dst，返回目标路径。"""
    src_path = Path(src)
    dst_path = Path(dst)
    if not src_path.exists():
        raise FileNotFoundError(f"源数据库不存在：{src_path}")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(str(src_path))
    target = sqlite3.connect(str(dst_path))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    return dst_path
