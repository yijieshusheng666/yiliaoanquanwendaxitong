"""知识检索服务：复用现有 KnowledgeBase，不重建检索系统。"""
from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Dict, List, Optional

from app.core.ingestion import document_id_for_drug
from app.core.retrieval import get_knowledge_base
from app.db.connection import get_connection


def _stable_chunk_id(source: str, section: str, content: str) -> str:
    raw = f"{source}|{section}|{content}".encode("utf-8")
    return "chunk_" + hashlib.sha1(raw).hexdigest()[:12]


def search_documents(query: str, limit: int = 10) -> List[dict]:
    query = query.strip()
    if not query:
        return []
    limit = max(1, min(limit, 30))
    kb = get_knowledge_base()
    docs = kb.search(query, limit, browse=True)
    results: List[dict] = []
    for doc in docs:
        metadata = getattr(doc, "metadata", {}) or {}
        source = metadata.get("source") or metadata.get("drug") or ""
        section = metadata.get("section") or ""
        content = metadata.get("text") or getattr(doc, "page_content", "")
        # 旧向量索引只有药品名，按入库时相同的完整名称规则定位原文。
        document_id = metadata.get("document_id")
        if not document_id and metadata.get("drug"):
            document_id = document_id_for_drug(metadata["drug"])
        results.append({
            "id": metadata.get("chunk_id") or _stable_chunk_id(source, section, content),
            "title": metadata.get("drug") or source or "说明书分块",
            "section": section,
            "content": content,
            "score": metadata.get("score"),
            "source": source,
            "document_id": document_id,
            "document_version_id": metadata.get("document_version_id"),
            "source_hash": metadata.get("source_hash"),
            "source_type": metadata.get("source_type"),
            "source_url": metadata.get("source_url"),
            "page_number": metadata.get("page_number"),
            "start_offset": metadata.get("start_offset"),
            "end_offset": metadata.get("end_offset"),
        })
    return results


def list_documents(status: Optional[str] = "active", limit: int = 100) -> List[dict]:
    limit = max(1, min(limit, 100))
    with get_connection() as conn:
        if status is None:
            rows = conn.execute(
                "SELECT * FROM documents ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM documents WHERE status = ? ORDER BY updated_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
    return [dict(row) for row in rows]


def get_document(document_id: str) -> Optional[dict]:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
    return dict(row) if row else None


def list_document_versions(document_id: str) -> List[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM document_versions
            WHERE document_id = ?
            ORDER BY version_number DESC
            """,
            (document_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def sync_knowledge_catalog(text_dir: Optional[Path] = None,
                           pdf_dir: Optional[Path] = None,
                           data_dir: Optional[Path] = None,
                           force: bool = False) -> dict:
    """把 TXT/PDF 解析结果写入产品库 documents / document_versions / document_chunks。

    幂等：当前版本文件哈希与分块数一致时跳过。TXT 行号/偏移与 PDF 页码/坐标
    均来自 evidence/parser 的真实解析结果，旧格式缺失时保持空值，不伪造。
    """
    from app import config as app_config
    from app.db.migrate import migrate
    from app.evidence.parser import parse_document_files

    migrate()
    text_dir = Path(text_dir or app_config.TEXT_DIR)
    pdf_dir = Path(pdf_dir or app_config.PDF_DIR)
    data_dir = Path(data_dir or app_config.DATA_DIR)
    summary = {"documents": 0, "chunks": 0, "updated": 0, "skipped": 0, "missing": 0}
    if not text_dir.exists():
        return summary

    pdf_map: Dict[str, Path] = {}
    if pdf_dir.exists():
        for pdf in sorted(pdf_dir.rglob("*.pdf")):
            pdf_map.setdefault(pdf.stem, pdf)

    seen: set[str] = set()
    with get_connection() as conn:
        for txt_path in sorted(text_dir.glob("*.txt")):
            record = parse_document_files(txt_path, pdf_map.get(txt_path.stem), data_dir)
            doc_id = record["document_id"]
            seen.add(doc_id)
            summary["documents"] += 1
            existing = conn.execute(
                "SELECT current_version_id FROM documents WHERE id=?",
                (doc_id,),
            ).fetchone()
            current_version = None
            if existing and existing["current_version_id"]:
                current_version = conn.execute(
                    "SELECT id, file_hash FROM document_versions WHERE id=?",
                    (existing["current_version_id"],),
                ).fetchone()
            current_count = 0
            if current_version:
                current_count = conn.execute(
                    "SELECT COUNT(*) FROM document_chunks WHERE document_version_id=?",
                    (current_version["id"],),
                ).fetchone()[0]
            if (not force and current_version
                    and current_version["file_hash"] == record["file_hash"]
                    and current_count == len(record["chunks"])):
                summary["skipped"] += 1
                summary["chunks"] += current_count
                continue

            now = int(time.time())
            version_id = "ver_" + hashlib.sha1(
                record["file_hash"].encode("utf-8")).hexdigest()[:16]
            existing_version = conn.execute(
                "SELECT version_number FROM document_versions WHERE id=?",
                (version_id,),
            ).fetchone()
            if existing_version:
                version_number = int(existing_version["version_number"])
            else:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(version_number), 0) AS n "
                    "FROM document_versions WHERE document_id=?",
                    (doc_id,),
                ).fetchone()
                version_number = int(max_row["n"]) + 1

            conn.execute(
                """
                INSERT INTO documents(
                    id, name, description, category, status,
                    current_version_id, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    description=excluded.description,
                    status='active',
                    current_version_id=excluded.current_version_id,
                    updated_at=excluded.updated_at
                """,
                (
                    doc_id, record["drug"],
                    f"{record['document_format'].upper()} 说明书 · "
                    f"{len(record['chunks'])} 个分块",
                    "medical", "active", version_id, now, now,
                ),
            )
            conn.execute(
                """
                INSERT INTO document_versions(
                    id, document_id, version_number, file_path,
                    file_hash, page_count, created_at
                ) VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    file_path=excluded.file_path,
                    file_hash=excluded.file_hash,
                    page_count=excluded.page_count
                """,
                (
                    version_id, doc_id, version_number, record["file_path"],
                    record["file_hash"], int(record["total_pages"] or 0), now,
                ),
            )
            conn.execute(
                "DELETE FROM document_chunks WHERE document_version_id=?",
                (version_id,),
            )
            for index, chunk in enumerate(record["chunks"]):
                conn.execute(
                    """
                    INSERT INTO document_chunks(
                        id, document_version_id, chunk_index, content,
                        page_number, section_name, start_offset, end_offset,
                        created_at
                    ) VALUES (?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        chunk["chunk_id"], version_id, index, chunk["content"],
                        chunk["page_number"], chunk["section_title"],
                        chunk["loc_start_offset"], chunk["loc_end_offset"], now,
                    ),
                )
            summary["updated"] += 1
            summary["chunks"] += len(record["chunks"])

        for row in conn.execute(
                "SELECT id FROM documents WHERE status='active'").fetchall():
            if row["id"] not in seen:
                conn.execute(
                    "UPDATE documents SET status='missing', updated_at=? WHERE id=?",
                    (int(time.time()), row["id"]),
                )
                summary["missing"] += 1
    return summary
