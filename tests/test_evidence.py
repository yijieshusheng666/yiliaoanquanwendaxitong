"""证据级引用溯源与原文精准定位测试。

覆盖：TXT 偏移/行号、PDF 页码与坐标、重复文本消歧、PDF 不一致回退 TXT、
三表同步与幂等、引用校验（不静默丢弃无效引用）、历史元数据保存/恢复、
证据/文档 API 的身份校验、版本哈希校验与路径安全。
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.api.server as server  # noqa: E402
import app.config as config  # noqa: E402
import app.core.chat_history as ch  # noqa: E402
from app.core.citation_guard import validate_citations  # noqa: E402
from app.core.ingestion import chunk_document, split_sections  # noqa: E402
from app.core.retrieval import _to_documents  # noqa: E402
from app.evidence import store  # noqa: E402
from app.evidence.parser import (extract_pdf_info, locate_chunks_in_pdf,  # noqa: E402
                                 normalize_text, parse_txt_chunks)
from app.evidence.resolver import (EvidenceNotFound, build_answer_citations,  # noqa: E402
                                   enrich_evidence_source, resolve_document_content,
                                   resolve_evidence_detail)
from app.medical.evidence_engine import build_evidence_item  # noqa: E402


def _make_pdf(path: Path, lines):
    """用 PyMuPDF 生成测试 PDF（每行单独一个 span，便于验证坐标）。"""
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
def evidence_env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    texts = data / "texts"
    pdfs = data / "pdfs"
    texts.mkdir(parents=True)
    pdfs.mkdir(parents=True)
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "TEXT_DIR", texts)
    monkeypatch.setattr(config, "PDF_DIR", pdfs)
    monkeypatch.setattr(ch, "_DB_PATH", tmp_path / "evidence.db")
    return data, texts, pdfs


TXT_REPEAT = (
    "TestDrug\n"
    "==============\n"
    "【Dosage】Take one tablet daily.\n"
    "【Precautions】Do not exceed two tablets.\n"
    "【Storage】Keep sealed.\n"
)


def _write_doc(texts: Path, pdfs: Path, stem: str, txt: str, pdf_lines=None):
    (texts / f"{stem}.txt").write_text(txt, encoding="utf-8")
    if pdf_lines is not None:
        _make_pdf(pdfs / f"{stem}.pdf", pdf_lines)


# ---------------------------------------------------------------
# 1. TXT 解析：偏移/行号与 ingestion 完全一致，重复文本按位置消歧
# ---------------------------------------------------------------
def test_txt_parser_matches_ingestion_offsets_and_lines():
    raw = TXT_REPEAT
    chunks = parse_txt_chunks(raw, "TestDrug")
    expected = chunk_document("TestDrug", split_sections(raw))
    assert [(c["section_title"], c["content"]) for c in chunks] == [
        (c["section"], c["text"]) for c in expected
    ]
    for chunk in chunks:
        assert chunk["location_available"] is True
        span = raw[chunk["start_offset"]:chunk["end_offset"]]
        assert normalize_text(span) == normalize_text(chunk["content"])
    # 行号：Dosage 第 3 行、Precautions 第 4 行、Storage 第 5 行
    assert [c["line_start"] for c in chunks] == [3, 4, 5]
    # 偏移指向固定原文中的确切位置
    first = chunks[0]
    assert raw[first["start_offset"]:first["end_offset"]] == "Take one tablet daily."


def test_repeated_same_sentence_in_two_sections_disambiguates_offsets():
    raw = (
        "RepDrug\n"
        "====\n"
        "【注意事项】肝功能不全患者应慎用本品。\n"
        "【特殊人群用药】肝功能不全患者应慎用本品。\n"
    )
    chunks = parse_txt_chunks(raw, "RepDrug")
    assert len(chunks) == 2
    a, b = chunks
    assert a["content"] == b["content"]
    assert a["start_offset"] < b["start_offset"]
    assert a["line_start"] == 3 and b["line_start"] == 4
    assert raw[a["start_offset"]:a["end_offset"]] == a["content"]
    assert raw[b["start_offset"]:b["end_offset"]] == b["content"]


# ---------------------------------------------------------------
# 2. 同步三表 + PDF 页码/坐标 + 重复文本消歧
# ---------------------------------------------------------------
def test_sync_locates_pdf_pages_and_boxes(evidence_env):
    data, texts, pdfs = evidence_env
    # 同一句 Take one tablet daily. 在 PDF 中出现两次：分块顺序应映射到第一处
    _write_doc(
        texts, pdfs, "TestDrug", TXT_REPEAT,
        pdf_lines=[
            "TestDrug",
            "【Dosage】Take one tablet daily.",
            "【Precautions】Do not exceed two tablets.",
            "Take one tablet daily. Repeat on page line.",
            "【Storage】Keep sealed.",
        ],
    )
    summary = store.sync_documents()
    assert summary["documents"] == 1 and summary["updated"] == 1
    assert summary["chunks"] == 3

    # 幂等：内容未变化时不重建
    again = store.sync_documents()
    assert again["updated"] == 0 and again["skipped"] == 1

    doc = store.get_document(store.get_chunk_location(
        store.find_chunk_id("TestDrug", "Dosage", "Take one tablet daily."))["document_id"])
    assert doc["document_format"] == "pdf"
    assert doc["name"] == "TestDrug.pdf"
    assert doc["file_hash"].startswith("sha256:")
    assert doc["total_pages"] == 1

    # _to_documents 元数据含关联标识；经证据库补全后得到稳定 evidence_id 与坐标
    meta = _to_documents([{"drug": "TestDrug", "section": "Dosage",
                           "text": "Take one tablet daily."}])[0].metadata
    assert meta["chunk_id"].startswith("chunk_")
    assert meta["evidence_id"] == f"ev_{meta['chunk_id']}"
    assert meta["document_id"].startswith("doc_")

    source = build_evidence_item(drug="TestDrug", section="Dosage",
                                 text="Take one tablet daily.", chunk_id=meta["chunk_id"])
    assert source["evidence_id"] == meta["evidence_id"]
    assert source["document_id"] == doc["id"]
    assert source["document_name"] == "TestDrug.pdf"
    assert source["document_format"] == "pdf"
    assert source["document_hash"] == doc["file_hash"]
    assert source["page_number"] == 1
    assert source["location_available"] is True
    assert len(source["bounding_boxes"]) >= 1
    box = source["bounding_boxes"][0]
    assert box["page"] == 1 and box["width"] > 0 and box["height"] > 0
    assert source["document_url"] == f"/api/documents/{doc['id']}/file"

    detail = resolve_evidence_detail(source["evidence_id"])
    assert detail["location_available"] is True
    assert detail["location"]["page_number"] == 1
    assert detail["location"]["bounding_boxes"] == source["bounding_boxes"]
    assert detail["content"] == "Take one tablet daily."
    # 重复文本：第一处（Dosage）的 bbox y 应小于第二处
    info = extract_pdf_info(pdfs / "TestDrug.pdf")
    assert info is not None
    second = locate_chunks_in_pdf(
        info, [{"content": "Take one tablet daily."}, {"content": "Repeat on page line."}])
    assert second[0]["boxes"][0]["y"] < second[1]["boxes"][0]["y"]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_pdf_boxes_cover_only_matched_characters_in_display_coordinates(tmp_path, rotation):
    import fitz

    path = tmp_path / "rotated.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text((95, 150), "Prefix: target words. Suffix")
        page.set_cropbox(fitz.Rect(15, 30, 580, 700))
        page.set_rotation(rotation)
        doc.save(path)

    result = locate_chunks_in_pdf(extract_pdf_info(path), [{"content": "target words."}])
    box, = result[0]["boxes"]
    with fitz.open(path) as doc:
        page = doc[0]
        expected = page.search_for("target words.")[0] * page.rotation_matrix
        assert (box["page_width"], box["page_height"]) == (page.rect.width, page.rect.height)
        assert (box["x"], box["y"], box["width"], box["height"]) == pytest.approx(
            (expected.x0, expected.y0, expected.width, expected.height), abs=0.01)


def test_pdf_cross_page_range_cannot_reuse_an_earlier_match(tmp_path):
    import fitz

    path = tmp_path / "two_pages.pdf"
    with fitz.open() as doc:
        for text in ("Heading: start", "end. Other text."):
            doc.new_page().insert_text((72, 100), text)
        doc.save(path)
    info = extract_pdf_info(path)
    chunks = [{"content": "start end."}]
    result = locate_chunks_in_pdf(info, chunks)
    assert [box["page"] for box in result[0]["boxes"]] == [1, 2]
    assert locate_chunks_in_pdf(info, chunks * 2) is None


def test_sync_refreshes_stale_pdf_boxes_without_changing_document(evidence_env):
    _, texts, pdfs = evidence_env
    _write_doc(texts, pdfs, "Example", "【A】target", pdf_lines=["Header target footer"])
    store.sync_documents()
    chunk_id = store.find_chunk_id("Example", "A", "target")
    original = store.get_chunk_location(chunk_id)
    conn = store._connect()
    try:
        conn.execute("UPDATE chunk_locations SET bbox_json='{}' WHERE chunk_id=?", (chunk_id,))
        conn.commit()
    finally:
        conn.close()
    assert store.sync_documents()["updated"] == 1
    refreshed = store.get_chunk_location(chunk_id)
    assert refreshed["bbox"] == original["bbox"]
    assert refreshed["file_hash"] == original["file_hash"]
    assert store.sync_documents()["skipped"] == 1


def test_pdf_mismatch_or_missing_falls_back_to_txt_honestly(evidence_env):
    data, texts, pdfs = evidence_env
    _write_doc(texts, pdfs, "OldPdfDrug", TXT_REPEAT,
               pdf_lines=["OldPdfDrug", "【Dosage】Completely different old text."])
    _write_doc(texts, pdfs, "NoPdfDrug", TXT_REPEAT, pdf_lines=None)
    _write_doc(texts, pdfs, "BlankPdfDrug", TXT_REPEAT, pdf_lines=None)
    _make_pdf(pdfs / "BlankPdfDrug.pdf", [])  # 无文字层（类似扫描件）
    store.sync_documents()

    for stem in ("OldPdfDrug", "NoPdfDrug", "BlankPdfDrug"):
        doc_id = store.find_chunk_id(stem, "Dosage", "Take one tablet daily.")
        assert doc_id
        row = store.get_chunk_location(doc_id)
        assert row["document_format"] == "txt"
        assert row["chunk_page"] is None
        assert row["txt_start"] is not None and row["txt_end"] > row["txt_start"]
        assert row["loc_line_start"] == 3 and row["chunk_line_start"] == 3
        source = build_evidence_item(drug=stem, section="Dosage",
                                     text="Take one tablet daily.")
        assert source["document_format"] == "txt"
        assert source["page_number"] is None
        assert source["location_available"] is True
        assert source["line_start"] == 3
        detail = resolve_evidence_detail(source["evidence_id"])
        assert detail["document"]["format"] == "txt"
        assert detail["location"]["line_start"] == 3
        assert detail["location_available"] is True
        assert detail["bounding_boxes"] == []


# ---------------------------------------------------------------
# 3. 引用构建与校验：无效引用不静默删除，不伪装“已核验”
# ---------------------------------------------------------------
CIT_TXT = (
    "测试药\n"
    "====\n"
    "【用法用量】成人一次一片。\n"
    "【注意事项】肝功能不全者慎用。\n"
)


def test_answer_citations_bind_evidence_and_mark_unverified(evidence_env):
    _write_doc(evidence_env[1], evidence_env[2], "测试药", CIT_TXT, pdf_lines=None)
    store.sync_documents()
    src = build_evidence_item(drug="测试药", section="用法用量",
                              text="成人一次一片。")
    assert src["evidence_id"].startswith("ev_chunk_")
    assert src["location_available"] is True
    assert src["line_start"] == 3

    good_answer = "测试药成人一次一片[1]。"
    result = validate_citations(good_answer, [src])
    assert result["ok"] is True
    cits = build_answer_citations(good_answer, [src], result)
    assert len(cits) == 1
    assert cits[0]["number"] == 1
    assert cits[0]["evidence_ids"] == [src["evidence_id"]]
    assert cits[0]["verified"] is True and cits[0]["status"] == "verified"
    assert cits[0]["evidence_level"] == "direct"

    # 越界引用：不删除，明确标记 invalid / verified=False
    bad_answer = "测试药成人一次一片[1]，另见 [3]。"
    result2 = validate_citations(bad_answer, [src])
    assert result2["ok"] is False and result2["out_of_range"] == [3]
    cits2 = build_answer_citations(bad_answer, [src], result2)
    invalid = [c for c in cits2 if c["number"] == 3]
    assert invalid and invalid[0]["verified"] is False
    assert invalid[0]["status"] == "invalid" and invalid[0]["evidence_ids"] == []
    assert invalid[0]["evidence_level"] == "none"
    # 原句中的 [3] 不会被删除，citation.ok 保持 False
    assert "[3]" in bad_answer and result2["ok"] is False

    # 药名未锚定：未通过核验，但保留证据 ID 供人工核对
    weak = build_answer_citations("建议按 [1] 处理。", [src])
    assert weak[0]["verified"] is False and weak[0]["status"] == "unverified"
    assert weak[0]["evidence_ids"] == [src["evidence_id"]]
    assert weak[0]["reason"]


# ---------------------------------------------------------------
# 4. 历史消息 metadata 持久化（保持旧返回结构兼容）
# ---------------------------------------------------------------
def test_history_metadata_roundtrip_keeps_old_shapes(evidence_env):
    owner = "anon_evidence_owner_0001"
    cid = ch.create_conversation(owner)
    ch.append(cid, "user", "怎么吃？", owner=owner)
    meta = {
        "sources": [{"drug": "TestDrug", "section": "Dosage", "text": "..."}],
        "citation": {"ok": True, "cited": [1]},
        "citations": [{"citation_id": "cite_1", "number": 1, "evidence_ids": ["ev_chunk_x"],
                       "verified": True}],
    }
    ch.append(cid, "assistant", "回答[1]", message_id="m-meta-1", owner=owner, metadata=meta)

    assert ch.get_messages(cid) == [
        {"role": "user", "content": "怎么吃？"},
        {"role": "assistant", "content": "回答[1]"},
    ]
    assert ch.get_messages(cid, with_ids=True) == [
        {"role": "user", "content": "怎么吃？", "message_id": None},
        {"role": "assistant", "content": "回答[1]", "message_id": "m-meta-1"},
    ]
    rows = ch.get_messages(cid, with_ids=True, with_meta=True)
    assert rows[0]["metadata"] is None
    assert rows[1]["metadata"] == meta


def test_legacy_messages_table_migration_adds_metadata_json(evidence_env):
    import sqlite3
    conn = sqlite3.connect(str(ch._DB_PATH))
    conn.execute(
        "CREATE TABLE conversations ("
        "id TEXT PRIMARY KEY, title TEXT NOT NULL, "
        "created_at REAL NOT NULL, updated_at REAL NOT NULL)")
    conn.execute(
        "CREATE TABLE messages ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, "
        "role TEXT NOT NULL, content TEXT NOT NULL, created_at REAL NOT NULL)")
    conn.execute("INSERT INTO conversations VALUES ('s_legacy_meta', '旧', 1.0, 1.0)")
    conn.execute(
        "INSERT INTO messages(conversation_id, role, content, created_at) "
        "VALUES ('s_legacy_meta', 'assistant', '旧回答', 1.0)")
    conn.commit()
    conn.close()
    rows = ch.get_messages("s_legacy_meta", with_ids=True, with_meta=True)
    assert rows == [{"role": "assistant", "content": "旧回答",
                     "message_id": None, "metadata": None}]
    ch.append("s_legacy_meta", "assistant", "新回答", metadata={"citations": []})
    assert ch.get_messages("s_legacy_meta", with_ids=True, with_meta=True)[-1]["metadata"] == {
        "citations": []}


# ---------------------------------------------------------------
# 5. 证据 / 文档 API：身份、版本哈希、路径安全
# ---------------------------------------------------------------
def test_evidence_and_document_api_security(evidence_env):
    data, texts, pdfs = evidence_env
    _write_doc(texts, pdfs, "TestDrug", TXT_REPEAT,
               pdf_lines=["TestDrug", "【Dosage】Take one tablet daily.",
                          "【Precautions】Do not exceed two tablets.",
                          "【Storage】Keep sealed."])
    # 一份纯 TXT 文档用于验证文件被替换后返回 409
    _write_doc(texts, pdfs, "TxtDrug", TXT_REPEAT, pdf_lines=None)
    store.sync_documents()

    src = build_evidence_item(drug="TestDrug", section="Dosage",
                              text="Take one tablet daily.")
    doc_id = src["document_id"]
    txt_src = build_evidence_item(drug="TxtDrug", section="Dosage",
                                  text="Take one tablet daily.")

    # 无任何身份凭据：不能读取证据与文档（每次用全新客户端，避免中间件下发的 Cookie 复用）
    for path in (f"/api/evidence/{src['evidence_id']}",
                 f"/api/documents/{doc_id}/file",
                 f"/api/documents/{doc_id}/content"):
        fresh = TestClient(server.app)
        assert fresh.get(path).status_code == 401, path

    client = TestClient(server.app)
    headers = {"X-Anon-Id": "evidence_browser_0001"}
    r = client.get(f"/api/evidence/{src['evidence_id']}", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["document"]["id"] == doc_id
    assert body["document"]["format"] == "pdf"
    assert body["location"]["page_number"] == 1
    assert body["bounding_boxes"]
    assert body["document_url"] == f"/api/documents/{doc_id}/file"

    # 版本一致性：调用方携带生成答案时的哈希，与当前版本不一致时拒绝（409）
    r = client.get(
        f"/api/evidence/{src['evidence_id']}?expected_hash=sha256:oldversion",
        headers=headers)
    assert r.status_code == 409 and r.json()["code"] == "version_hash_mismatch"
    r = client.get(
        f"/api/evidence/{src['evidence_id']}",
        params={"expected_hash": src["document_hash"]},
        headers=headers)
    assert r.status_code == 200

    r = client.get(f"/api/documents/{doc_id}/content", headers=headers)
    assert r.status_code == 200 and r.json()["format"] == "pdf"
    assert "Take one tablet daily." in r.json()["content"]

    r = client.get(f"/api/documents/{doc_id}/file", headers=headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.content.startswith(b"%PDF")

    # 详情与原文是两次独立请求。两者之间换版时不能把旧坐标套到新文件上。
    for endpoint in ("file", "content"):
        path = f"/api/documents/{doc_id}/{endpoint}"
        stale = client.get(path, params={"expected_hash": "sha256:old"}, headers=headers)
        assert stale.status_code == 409 and stale.json()["code"] == "version_hash_mismatch"
        current = client.get(path, params={"expected_hash": src["document_hash"]}, headers=headers)
        assert current.status_code == 200

    # 纯 TXT 文档：内容与文件接口返回原始文本（与磁盘文件逐字节一致）
    expected_raw = (texts / "TxtDrug.txt").read_bytes().decode("utf-8")
    r = client.get(f"/api/documents/{txt_src['document_id']}/content", headers=headers)
    assert r.status_code == 200 and r.json()["format"] == "txt"
    assert r.json()["content"] == expected_raw
    r = client.get(f"/api/documents/{txt_src['document_id']}/file", headers=headers)
    assert r.status_code == 200 and r.content.decode("utf-8") == expected_raw

    # 路径安全：不接受前端传路径；编码穿越与非法 ID 一律 404
    for path in (
        "/api/documents/..%2F..%2Fetc%2Fpasswd/file",
        "/api/documents/..%2F..%2Fetc%2Fpasswd/content",
        "/api/documents/not-a-doc-id/file",
        "/api/documents/doc_ffffffffffff/file",
        "/api/evidence/ev_chunk_deadbeef00",
        "/api/evidence/..%2Ffile",
    ):
        assert client.get(path, headers=headers).status_code == 404, path

    # 版本一致性：文档文件被替换后，证据/内容/文件接口都必须拒绝（409）
    (texts / "TxtDrug.txt").write_text(TXT_REPEAT + "【新增】被替换过的内容\n", encoding="utf-8")
    r = client.get(f"/api/evidence/{txt_src['evidence_id']}", headers=headers)
    assert r.status_code == 409 and r.json()["code"] == "hash_mismatch"
    assert client.get(f"/api/documents/{txt_src['document_id']}/file", headers=headers).status_code == 409
    assert client.get(f"/api/documents/{txt_src['document_id']}/content", headers=headers).status_code == 409


def test_evidence_store_never_resolves_outside_data_dir(evidence_env):
    data, texts, pdfs = evidence_env
    outside = data.parent / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    doc = {
        "id": "doc_aaaaaaaaaaaa",
        "file_path": "../secret.txt",
        "document_format": "txt",
        "file_hash": "sha256:x",
    }
    with pytest.raises(store.DocumentIntegrityError) as exc:
        store.read_verified_document(doc)
    assert exc.value.code == "path_invalid"
    with pytest.raises(EvidenceNotFound):
        resolve_evidence_detail("ev_chunk_bad")
    with pytest.raises(Exception):
        resolve_document_content("not-a-valid-id")


# ---------------------------------------------------------------
# 6. SSE 保存来源/引用元数据，历史接口可恢复
# ---------------------------------------------------------------
def test_sse_persists_evidence_metadata_and_history_restores(evidence_env, monkeypatch):
    data, texts, pdfs = evidence_env
    _write_doc(texts, pdfs, "测试药", CIT_TXT, pdf_lines=None)
    store.sync_documents()

    owner_anon = "anon_sse_evidence_0001"
    cid = ch.create_conversation(owner_anon)

    async def fake_answer_stream(question, history, **_kwargs):
        src = build_evidence_item(drug="测试药", section="用法用量",
                                  text="成人一次一片。")
        answer = "测试药成人一次一片[1]。"
        citation = validate_citations(answer, [src])
        citations = build_answer_citations(answer, [src], citation)
        yield {"type": "sources", "sources": [src], "citation": citation,
               "citations": citations, "message_id": "m-sse-evidence-1"}
        yield {"type": "done", "answer": answer, "sources": [src],
               "citation": citation, "citations": citations,
               "message_id": "m-sse-evidence-1", "path": "rag", "mode": "offline"}

    monkeypatch.setattr(server, "answer_stream", fake_answer_stream)

    async def drain():
        resp = server._sse("怎么吃？", [], cid, owner=owner_anon)
        return [chunk async for chunk in resp.body_iterator]

    chunks = asyncio.run(drain())
    events = []
    for line in "".join(c if isinstance(c, str) else c.decode("utf-8") for c in chunks).splitlines():
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    done = next(e for e in events if e["type"] == "done")
    assert done["citations"][0]["verified"] is True
    assert done["citations"][0]["evidence_ids"] == [done["sources"][0]["evidence_id"]]

    rows = ch.get_messages(cid, with_ids=True, with_meta=True)
    assistant = rows[-1]
    assert assistant["message_id"] == "m-sse-evidence-1"
    assert assistant["metadata"]["sources"][0]["evidence_id"] == done["sources"][0]["evidence_id"]
    assert assistant["metadata"]["citations"] == done["citations"]
    assert assistant["metadata"]["citation"]["ok"] is True
    # 旧调用结构保持兼容（不带 metadata 键）
    assert "metadata" not in ch.get_messages(cid, with_ids=True)[-1]

    client = TestClient(server.app)
    headers = {"X-Anon-Id": owner_anon.removeprefix("anon_")}
    r = client.get(f"/api/history?session_id={cid}", headers=headers)
    assert r.status_code == 200
    history = r.json()["history"]
    assert history[-1]["metadata"]["sources"][0]["evidence_id"] == done["sources"][0]["evidence_id"]
    assert history[-1]["metadata"]["citations"] == done["citations"]
