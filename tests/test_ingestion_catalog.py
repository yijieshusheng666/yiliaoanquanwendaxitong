from pathlib import Path

import pytest

from app.core.ingestion import (
    chunk_document,
    iter_all_chunks,
    split_sections,
)
from app.core.retrieval import _to_documents
from app.db import connection
from app.db.migrate import migrate
from app.evidence.parser import parse_txt_chunks
from app.services.knowledge_service import sync_knowledge_catalog

TXT = (
    "TestDrug\n"
    "==============\n"
    "【Dosage】Take one tablet daily.\n"
    "【Precautions】Do not exceed two tablets.\n"
)


def _make_pdf(path: Path, lines):
    import fitz

    path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=12)
        y += 24
    doc.save(str(path))
    doc.close()


@pytest.fixture()
def isolated_catalog(tmp_path, monkeypatch):
    data = tmp_path / "data"
    texts = data / "texts"
    pdfs = data / "pdfs"
    texts.mkdir(parents=True)
    pdfs.mkdir(parents=True)
    monkeypatch.setattr(connection, "DB_PATH", tmp_path / "product.db")
    migrate()
    return data, texts, pdfs


def test_ingestion_chunk_ids_match_evidence_parser():
    raw = (
        "RepDrug\n====\n"
        "【注意事项】肝功能不全患者应慎用本品。\n"
        "【特殊人群用药】肝功能不全患者应慎用本品。\n"
    )
    ingestion_chunks = chunk_document("RepDrug", split_sections(raw))
    parser_chunks = parse_txt_chunks(raw, "RepDrug")

    assert [c["chunk_id"] for c in ingestion_chunks] == [
        c["chunk_id"] for c in parser_chunks
    ]


def test_iter_all_chunks_and_chroma_metadata_include_pdf_page_and_ids(isolated_catalog):
    data, texts, pdfs = isolated_catalog
    (texts / "TestDrug.txt").write_text(TXT, encoding="utf-8")
    _make_pdf(
        pdfs / "TestDrug.pdf",
        [
            "TestDrug",
            "【Dosage】Take one tablet daily.",
            "【Precautions】Do not exceed two tablets.",
        ],
    )

    chunks = list(iter_all_chunks(texts, pdfs, data))
    assert len(chunks) == 2
    first = chunks[0]
    assert first["chunk_id"].startswith("chunk_")
    assert first["document_id"].startswith("doc_")
    assert first["page_number"] == 1
    assert first["start_offset"] is not None
    assert first["location_available"] is True

    docs = _to_documents(chunks)
    meta = docs[0].metadata
    assert meta["chunk_id"] == first["chunk_id"]
    assert meta["document_id"] == first["document_id"]
    assert meta["document_format"] == "pdf"
    assert meta["page_number"] == 1
    assert meta["start_offset"] == first["start_offset"]
    assert meta["document_version"] == first["document_version"]


def test_txt_fallback_does_not_fabricate_page_number(isolated_catalog):
    data, texts, pdfs = isolated_catalog
    (texts / "TxtDrug.txt").write_text(TXT, encoding="utf-8")

    chunks = list(iter_all_chunks(texts, pdfs, data))
    docs = _to_documents(chunks)
    meta = docs[0].metadata

    assert "page_number" not in meta
    assert meta["document_format"] == "txt"
    assert meta["line_start"] == 3
    assert meta["start_offset"] is not None


def test_sync_knowledge_catalog_writes_ids_pages_and_is_idempotent(isolated_catalog):
    data, texts, pdfs = isolated_catalog
    (texts / "TestDrug.txt").write_text(TXT, encoding="utf-8")
    _make_pdf(
        pdfs / "TestDrug.pdf",
        [
            "TestDrug",
            "【Dosage】Take one tablet daily.",
            "【Precautions】Do not exceed two tablets.",
        ],
    )

    first = sync_knowledge_catalog(texts, pdfs, data)
    assert first["updated"] == 1
    assert first["chunks"] == 2
    second = sync_knowledge_catalog(texts, pdfs, data)
    assert second["skipped"] == 1
    assert second["updated"] == 0

    with connection.get_connection() as conn:
        doc = conn.execute("SELECT * FROM documents").fetchone()
        version = conn.execute("SELECT * FROM document_versions").fetchone()
        rows = conn.execute(
            "SELECT * FROM document_chunks ORDER BY chunk_index"
        ).fetchall()

    assert doc["name"] == "TestDrug"
    assert doc["current_version_id"] == version["id"]
    assert version["page_count"] == 1
    assert len(rows) == 2
    assert all(row["id"].startswith("chunk_") for row in rows)
    assert all(row["page_number"] == 1 for row in rows)
    assert rows[0]["section_name"] == "Dosage"
    assert rows[0]["start_offset"] is not None
