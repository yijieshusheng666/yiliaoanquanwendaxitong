"""执行增量 SQL 迁移：python -m app.db.migrate"""
from __future__ import annotations

import time
from pathlib import Path

from app.db.connection import get_connection

MIGRATION_DIR = Path(__file__).parent / "migrations"


def migrate() -> list[str]:
    applied: list[str] = []
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at INTEGER NOT NULL
            )
            """
        )
        for file in sorted(MIGRATION_DIR.glob("*.sql")):
            version = file.stem
            exists = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = ?",
                (version,),
            ).fetchone()
            if exists:
                continue
            conn.executescript(file.read_text(encoding="utf-8"))
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, int(time.time())),
            )
            applied.append(version)
    return applied


if __name__ == "__main__":
    versions = migrate()
    print("已应用迁移：" + (", ".join(versions) if versions else "无（已是最新）"))
