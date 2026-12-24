"""SQLite 证据定位存储（方案第四节 3）。

与会话历史共用同一个 SQLite 文件（``chat_history._DB_PATH``，即
``outputs/chat_history.db``），建立三张表：

- medical_documents：文档级元数据（受控相对路径、sha256、版本、格式、页数/行数）
- document_chunks：检索分块与它在固定原文中的位置
- chunk_locations：分块在原文中的具体位置（TXT 字符偏移/行号，PDF 页码/坐标）

Chroma 只保留基础检索元数据；完整定位从 SQLite 按 chunk_id 查询。
数据库里只保存相对 DATA_DIR 的受控路径，接口永远不接收前端传入的文件路径。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Dict, List, Optional

from app import config as app_config
from app.core import chat_history
from app.core.evidence_ids import evidence_id_for_chunk
from app.core.logging_setup import get_logger
from app.evidence import parser as evidence_parser

logger = get_logger("med_safety.evidence.store")
_SYNC_LOCK = threading.Lock()
_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY: set = set()

_SCHEMA_SQL = (
    """
    CREATE TABLE IF NOT EXISTS medical_documents (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        file_path TEXT NOT NULL,
        file_hash TEXT NOT NULL,
        version TEXT,
        document_format TEXT,
        total_pages INTEGER,
        total_lines INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
        drug TEXT,
        text_path TEXT,
        text_hash TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS document_chunks (
        id TEXT PRIMARY KEY,
        document_id TEXT NOT NULL,
        page_number INTEGER,
        section_title TEXT,
        content TEXT NOT NULL,
        start_offset INTEGER,
        end_offset INTEGER,
        line_start INTEGER,
        line_end INTEGER,
        chunk_index INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(document_id) REFERENCES medical_documents(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunk_locations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chunk_id TEXT NOT NULL,
        page_number INTEGER,
        bbox_json TEXT,
        raw_text TEXT,
        normalized_text TEXT,
        start_offset INTEGER,
        end_offset INTEGER,
        line_start INTEGER,
        line_end INTEGER,
        FOREIGN KEY(chunk_id) REFERENCES document_chunks(id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chunks_document ON document_chunks(document_id)",
    "CREATE INDEX IF NOT EXISTS idx_locations_chunk ON chunk_locations(chunk_id)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_lookup "
    "ON document_chunks(document_id, section_title)",
)


class EvidenceStoreError(RuntimeError):
    """证据存储访问异常。"""


class DocumentIntegrityError(EvidenceStoreError):
    """说明书文件缺失、路径越界或哈希与入库版本不一致。"""

    def __init__(self, message: str, code: str = "document_changed"):
        super().__init__(message)
        self.code = code


def db_path() -> Path:
    """证据库与会话历史共用同一 SQLite 文件（测试 monkeypatch ch._DB_PATH 可自动隔离）。"""
    return Path(chat_history._DB_PATH)


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    key = str(path)
    if key not in _SCHEMA_READY:
        with _SCHEMA_LOCK:
            if key not in _SCHEMA_READY:
                for sql in _SCHEMA_SQL:
                    conn.execute(sql)
                _ensure_document_columns(conn)
                conn.commit()
                _SCHEMA_READY.add(key)
    return conn


def _ensure_document_columns(conn: sqlite3.Connection) -> None:
    """旧库升级：补齐后加的列（幂等）。"""
    existing = {r[1] for r in conn.execute("PRAGMA table_info(medical_documents)").fetchall()}
    additions = {
        "drug": "TEXT",
        "text_path": "TEXT",
        "text_hash": "TEXT",
        "updated_at": "TEXT",
    }
    for col, ddl in additions.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE medical_documents ADD COLUMN {col} {ddl}")


def _row_to_doc(row: sqlite3.Row) -> dict:
    return {k: row[k] for k in row.keys()}


def _find_pdf_map(pdf_dir: Path) -> Dict[str, Path]:
    result: Dict[str, Path] = {}
    if not pdf_dir.exists():
        return result
    for pdf in sorted(pdf_dir.rglob("*.pdf")):
        result.setdefault(pdf.stem, pdf)
    return result


def sync_documents(text_dir: Optional[Path] = None,
                   pdf_dir: Optional[Path] = None,
                   data_dir: Optional[Path] = None,
                   force: bool = False) -> dict:
    """幂等同步原文定位库（启动时调用；文件未变化则跳过）。

    对每份 TXT 说明书：
    - 计算 TXT/PDF 哈希；与库中记录一致则跳过；
    - 变化/新增：重新解析分块与位置，整体替换该文档的分块与定位；
    - 库中已不存在的文档同步删除（级联删除分块与定位）。
    """
    text_dir = Path(text_dir or app_config.TEXT_DIR)
    pdf_dir = Path(pdf_dir or app_config.PDF_DIR)
    data_dir = Path(data_dir or app_config.DATA_DIR)
    if not text_dir.exists():
        return {"documents": 0, "chunks": 0, "updated": 0, "removed": 0, "skipped": 0}

    pdf_map = _find_pdf_map(pdf_dir)
    txt_files = sorted(text_dir.glob("*.txt"))
    summary = {"documents": 0, "chunks": 0, "updated": 0, "removed": 0, "skipped": 0}

    with _SYNC_LOCK:
        conn = _connect()
        try:
            existing = {
                r["id"]: _row_to_doc(r)
                for r in conn.execute("SELECT * FROM medical_documents").fetchall()
            }
            seen_ids = set()
            for txt_path in txt_files:
                record = evidence_parser.parse_document_files(
                    txt_path, pdf_map.get(txt_path.stem), data_dir)
                doc_id = record["document_id"]
                seen_ids.add(doc_id)
                old = existing.get(doc_id)
                if (not force and old is not None
                        and old.get("file_hash") == record["file_hash"]
                        and old.get("text_hash") == record["text_hash"]):
                    # 文件未变时，定位算法升级或旧坐标缺失仍须刷新。
                    saved = conn.execute(
                        "SELECT c.id, l.page_number, l.start_offset, l.end_offset, l.bbox_json "
                        "FROM document_chunks c JOIN chunk_locations l ON l.chunk_id=c.id "
                        "WHERE c.document_id=? ORDER BY c.chunk_index", (doc_id,)).fetchall()
                    chunks = record["chunks"]
                    if len(saved) == len(chunks) and all(
                        tuple(row) == (chunk["chunk_id"], chunk["page_number"],
                                       chunk["loc_start_offset"], chunk["loc_end_offset"],
                                       chunk["bbox_json"])
                        for row, chunk in zip(saved, chunks)
                    ):
                        summary["skipped"] += 1
                        summary["documents"] += 1
                        summary["chunks"] += len(chunks)
                        continue

                conn.execute("BEGIN IMMEDIATE")
                if old is not None:
                    conn.execute("DELETE FROM document_chunks WHERE document_id=?", (doc_id,))
                    conn.execute("DELETE FROM medical_documents WHERE id=?", (doc_id,))
                conn.execute(
                    "INSERT INTO medical_documents("
                    "id, name, file_path, file_hash, version, document_format, "
                    "total_pages, total_lines, drug, text_path, text_hash, updated_at"
                    ") VALUES (?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)",
                    (
                        doc_id, record["name"], record["file_path"], record["file_hash"],
                        record["version"], record["document_format"],
                        record["total_pages"], record["total_lines"],
                        record["drug"], record["text_path"], record["text_hash"],
                    ),
                )
                for index, chunk in enumerate(record["chunks"]):
                    conn.execute(
                        "INSERT INTO document_chunks("
                        "id, document_id, page_number, section_title, content, "
                        "start_offset, end_offset, line_start, line_end, chunk_index"
                        ") VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (
                            chunk["chunk_id"], doc_id, chunk["page_number"],
                            chunk["section_title"], chunk["content"],
                            chunk["txt_start_offset"], chunk["txt_end_offset"],
                            chunk["line_start"], chunk["line_end"], index,
                        ),
                    )
                    conn.execute(
                        "INSERT INTO chunk_locations("
                        "chunk_id, page_number, bbox_json, raw_text, normalized_text, "
                        "start_offset, end_offset, line_start, line_end"
                        ") VALUES (?,?,?,?,?,?,?,?,?)",
                        (
                            chunk["chunk_id"], chunk["page_number"], chunk["bbox_json"],
                            chunk["raw_text"], chunk["normalized_text"],
                            chunk["loc_start_offset"], chunk["loc_end_offset"],
                            chunk["line_start"], chunk["line_end"],
                        ),
                    )
                conn.commit()
                summary["updated"] += 1
                summary["documents"] += 1
                summary["chunks"] += len(record["chunks"])

            stale = [doc_id for doc_id in existing if doc_id not in seen_ids]
            if stale:
                conn.execute("BEGIN IMMEDIATE")
                for doc_id in stale:
                    conn.execute("DELETE FROM medical_documents WHERE id=?", (doc_id,))
                conn.commit()
                summary["removed"] = len(stale)
            if summary["updated"] or summary["removed"]:
                logger.info("证据定位库同步完成: %s", summary)
        except Exception:
            try:
                conn.rollback()
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()
    return summary


def _existing_db() -> bool:
    return db_path().exists()


def get_document(document_id: str) -> Optional[dict]:
    if not document_id or not _existing_db():
        return None
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM medical_documents WHERE id=?", (document_id,)).fetchone()
        return _row_to_doc(row) if row else None
    finally:
        conn.close()


def get_chunk_location(chunk_id: str) -> Optional[dict]:
    """按 chunk_id 查询分块 + 文档 + 定位信息。"""
    if not chunk_id or not _existing_db():
        return None
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT c.id AS chunk_id, c.document_id, c.page_number AS chunk_page, "
            "       c.section_title, c.content, c.start_offset AS txt_start, "
            "       c.end_offset AS txt_end, c.line_start AS chunk_line_start, "
            "       c.line_end AS chunk_line_end, "
            "       d.name AS document_name, d.file_path, d.file_hash, d.version, "
            "       d.document_format, d.total_pages, d.total_lines, d.drug, "
            "       d.text_path, d.text_hash, "
            "       l.page_number AS loc_page, l.bbox_json, l.start_offset AS loc_start, "
            "       l.end_offset AS loc_end, l.line_start AS loc_line_start, "
            "       l.line_end AS loc_line_end "
            "FROM document_chunks c "
            "JOIN medical_documents d ON d.id = c.document_id "
            "LEFT JOIN chunk_locations l ON l.chunk_id = c.id "
            "WHERE c.id = ? ORDER BY l.id ASC LIMIT 1",
            (chunk_id,),
        ).fetchone()
        if not row:
            return None
        item = _row_to_doc(row)
        if item.get("bbox_json"):
            try:
                item["bbox"] = json.loads(item["bbox_json"])
            except (TypeError, ValueError):
                item["bbox"] = None
        else:
            item["bbox"] = None
        return item
    finally:
        conn.close()


def find_chunk_id(drug: str, section: str, text: str) -> Optional[str]:
    """按检索元数据（drug/section/text）反查分块 ID（兼容旧向量索引无 chunk_id）。"""
    if not drug or not _existing_db():
        return None
    doc_id = evidence_parser.document_id_for_drug(drug)
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT id FROM document_chunks "
            "WHERE document_id=? AND section_title=? AND content=? "
            "ORDER BY chunk_index ASC LIMIT 1",
            (doc_id, section or "", text or ""),
        ).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def resolve_document_path(doc: dict, use_text: bool = False) -> Path:
    """把库中相对路径解析为受控绝对路径，拒绝任何越界路径。"""
    rel = doc.get("text_path") if use_text else doc.get("file_path")
    if not rel:
        raise DocumentIntegrityError("文档路径缺失", code="path_missing")
    data_dir = Path(app_config.DATA_DIR).resolve()
    candidate = (data_dir / rel).resolve()
    try:
        candidate.relative_to(data_dir)
    except ValueError as exc:
        raise DocumentIntegrityError("文档路径越界，已拒绝访问", code="path_invalid") from exc
    allowed_roots = [
        Path(app_config.TEXT_DIR).resolve(),
        Path(app_config.PDF_DIR).resolve(),
    ]
    if not any(_is_within(candidate, root) for root in allowed_roots):
        raise DocumentIntegrityError("文档路径不在受控知识库目录内", code="path_invalid")
    if candidate.suffix.lower() not in (".txt", ".pdf"):
        raise DocumentIntegrityError("不支持的原始文档类型", code="path_invalid")
    return candidate


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def read_verified_document(doc: dict) -> tuple[Path, str]:
    """校验原始文档存在且哈希与入库时一致，返回 (路径, 原文文本)。

    TXT 文档返回原文字符串；PDF 文档返回提取出的逐页文本（页面以换页符分隔）。
    文件缺失、哈希变化均抛出 DocumentIntegrityError（调用方返回 409）。
    """
    path = resolve_document_path(doc)
    if not path.is_file():
        raise DocumentIntegrityError("说明书原始文件不存在", code="file_missing")
    data = path.read_bytes()
    actual = evidence_parser._sha256_bytes(data)
    if actual != doc.get("file_hash"):
        raise DocumentIntegrityError(
            "说明书文件已更新或被替换，与生成答案时的版本不一致", code="hash_mismatch")
    if doc.get("document_format") == "pdf" or path.suffix.lower() == ".pdf":
        info = evidence_parser.extract_pdf_info(path)
        if info is None:
            raise DocumentIntegrityError("PDF 无法提取文本，暂不能定位原文", code="unreadable")
        return path, "\f".join(info["pages"])
    return path, data.decode("utf-8")


def evidence_id_of_chunk(chunk_id: str) -> str:
    return evidence_id_for_chunk(chunk_id)
