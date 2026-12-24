"""证据解析与引用构建（方案第四节 4/5、第六节）。

- enrich_evidence_source：把检索到的来源对象补全为证据级对象（稳定 evidence_id、
  文档版本/哈希、章节、页码/行号、字符偏移、PDF 坐标、原文访问 URL）；
- build_answer_citations：把答案中的 [n] 引用编号绑定到后端控制的证据 ID，
  并逐条标注 verified —— 无效引用如实标为未核验，不静默删除；
- resolve_evidence_detail / resolve_document_content / resolve_document_file：
  受控的原文查询（只从数据库取相对路径，校验哈希/版本/证据归属）。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from app.core.citation_guard import validate_citations
from app.core.evidence_ids import (chunk_id_from_evidence_id,
                                   evidence_id_for_chunk,
                                   is_valid_document_id)
from app.evidence import store
from app.evidence.parser import normalize_text
from app.knowledge.source_registry import classify_document, source_profile

_CITE_RE = re.compile(r"\[(\d+)\]")
_SENTENCE_SPLIT_RE = re.compile(r"[。\n；;!?！？]")


class EvidenceNotFound(LookupError):
    """证据不存在（或 evidence_id 格式非法）。"""


class DocumentNotFound(LookupError):
    """文档不存在（或 document_id 格式非法）。"""


def _location_from_row(row: dict) -> dict:
    """从数据库行构造统一 EvidenceLocation 字典。"""
    fmt = row.get("document_format") or "txt"
    lines_start = row.get("chunk_line_start") or row.get("loc_line_start")
    lines_end = row.get("chunk_line_end") or row.get("loc_line_end")
    if fmt == "pdf" and row.get("chunk_line_start"):
        lines_start, lines_end = row.get("chunk_line_start"), row.get("chunk_line_end")
    available = True
    message: Optional[str] = None
    boxes: List[dict] = []
    page_number = row.get("loc_page") or row.get("chunk_page")
    start_offset = row.get("loc_start")
    end_offset = row.get("loc_end")
    if fmt == "pdf":
        bbox = row.get("bbox") or {}
        boxes = bbox.get("boxes") or []
        if page_number is None or not boxes:
            available = False
            message = "暂无法精准定位原文"
        if available:
            message = None
    else:
        start_offset = row.get("txt_start")
        end_offset = row.get("txt_end")
        if start_offset is None or end_offset is None:
            available = False
            message = "暂无法精准定位原文"
    return {
        "page_number": page_number,
        "start_offset": start_offset,
        "end_offset": end_offset,
        "line_start": lines_start,
        "line_end": lines_end,
        "bounding_boxes": boxes,
        "document_format": fmt,
        "available": available,
        "message": message,
    }


def enrich_evidence_source(source: Dict[str, Any]) -> Dict[str, Any]:
    """补全证据定位信息；查不到定位时如实标 location_available=False（不伪造）。"""
    base_chunk_id = str(source.get("chunk_id") or "")
    source.setdefault("evidence_id", evidence_id_for_chunk(base_chunk_id)
                      if base_chunk_id else "")
    source.setdefault("document_name", None)
    source.setdefault("document_version", None)
    source.setdefault("document_hash", None)
    source.setdefault("document_format", None)
    source.setdefault("section_title", source.get("section") or "")
    source.setdefault("page_number", None)
    source.setdefault("start_offset", None)
    source.setdefault("end_offset", None)
    source.setdefault("line_start", None)
    source.setdefault("line_end", None)
    source.setdefault("bounding_boxes", [])
    source.setdefault("location_available", False)
    source.setdefault("document_url", None)
    source.setdefault("content_url", None)
    source.setdefault("title", source.get("drug") or source.get("title") or "")

    stype = str(source.get("source_type") or "")
    if stype == "ddi_database":
        return source
    drug = str(source.get("drug") or "")
    section = str(source.get("section") or "")
    text = str(source.get("text") or source.get("content") or "")
    row: Optional[dict] = None
    try:
        if base_chunk_id:
            row = store.get_chunk_location(base_chunk_id)
        if row is None and drug:
            found = store.find_chunk_id(drug, section, text)
            if found:
                row = store.get_chunk_location(found)
    except Exception:  # noqa: BLE001 - 证据库不可用时不影响问答，只降级为无定位
        row = None

    if row is not None:
        loc = _location_from_row(row)
        doc_id = row["document_id"]
        chunk_id = row["chunk_id"]
        source.update({
            "evidence_id": evidence_id_for_chunk(chunk_id),
            "chunk_id": chunk_id,
            "document_id": doc_id,
            "document_name": row.get("document_name") or source.get("title"),
            "document_version": row.get("version"),
            "document_hash": row.get("file_hash"),
            "document_format": loc["document_format"],
            "section": row.get("section_title") or section,
            "section_title": row.get("section_title") or section,
            "content": row.get("content") or text,
            "text": row.get("content") or text,
            "page_number": loc["page_number"],
            "start_offset": loc["start_offset"],
            "end_offset": loc["end_offset"],
            "line_start": loc["line_start"],
            "line_end": loc["line_end"],
            "bounding_boxes": loc["bounding_boxes"],
            "location_available": bool(loc["available"]),
            "document_url": f"/api/documents/{doc_id}/file",
            "content_url": f"/api/documents/{doc_id}/content",
        })
        if not source.get("snippet"):
            source["snippet"] = (row.get("content") or "")[:300]
    return source


# ---------------------------------------------------------------
# 引用构建：答案 [n] -> 后端证据 ID
# ---------------------------------------------------------------
def build_answer_citations(answer: str, sources: List[dict],
                           citation_result: Optional[dict] = None) -> List[dict]:
    """按答案中每个带引用的句子构建 AnswerCitation 列表。

    只认可后端 sources 中的编号；越界编号标记 invalid，校验未通过标记 unverified，
    绝不静默丢弃无效引用后仍宣称“已核验”。
    """
    sources = sources or []
    result = citation_result or validate_citations(answer, sources)
    out_of_range = set(result.get("out_of_range") or [])
    missing_anchor = set(result.get("missing_anchor") or [])
    unsupported = set(result.get("unsupported") or [])
    warnings = result.get("warnings") or []
    sources_empty = bool(result.get("sources_empty"))

    citations: List[dict] = []
    seq = 0
    for piece in _SENTENCE_SPLIT_RE.split(answer or ""):
        nums: List[int] = []
        for raw_num in _CITE_RE.findall(piece):
            n = int(raw_num)
            if n not in nums:
                nums.append(n)
        if not nums:
            continue
        claim = piece.strip()
        for n in nums:
            seq += 1
            source = sources[n - 1] if 1 <= n <= len(sources) else None
            if source is None:
                citations.append({
                    "citation_id": f"cite_{seq}",
                    "number": n,
                    "evidence_ids": [],
                    "claim": claim[:400],
                    "verified": False,
                    "status": "invalid",
                    "evidence_level": "none",
                    "reason": (
                        "缺少可引用的来源" if sources_empty
                        else f"引用编号 [{n}] 超出证据范围"
                    ),
                })
                continue
            evidence_id = str(source.get("evidence_id") or "")
            invalid = (n in out_of_range or n in missing_anchor
                       or n in unsupported or sources_empty
                       or not source.get("verified", True))
            reason = ""
            if n in out_of_range:
                reason = f"引用编号 [{n}] 超出证据范围"
            elif n in missing_anchor:
                reason = f"引用 [{n}] 无法锚定到对应药品来源"
            elif n in unsupported:
                reason = next(
                    (w for w in warnings if f"[{n}]" in str(w)),
                    f"引用 [{n}] 与来源原文缺乏可核实支持")
            elif sources_empty:
                reason = "缺少可引用的来源"
            elif not source.get("verified", True):
                reason = f"来源 [{n}] 未经核验"
            citations.append({
                "citation_id": f"cite_{seq}",
                "number": n,
                "evidence_ids": [evidence_id] if evidence_id else [],
                "claim": claim[:400],
                "verified": not invalid,
                "status": "verified" if not invalid else "unverified",
                "evidence_level": "direct" if not invalid else "indirect",
                "reason": reason or None,
            })
    return citations


# ---------------------------------------------------------------
# 证据详情 / 文档内容 / 原始文件（受控访问）
# ---------------------------------------------------------------
def _pdf_boxes(row: dict) -> List[dict]:
    bbox = row.get("bbox") or {}
    return list(bbox.get("boxes") or [])


def _check_version(doc: dict, expected_hash: str) -> None:
    if expected_hash and expected_hash != doc["file_hash"]:
        raise store.DocumentIntegrityError(
            "说明书版本已更新，与生成答案时使用的版本不一致",
            code="version_hash_mismatch",
        )


def resolve_evidence_detail(evidence_id: str, expected_hash: str = "") -> dict:
    """GET /api/evidence/{evidence_id} 的响应体。

    校验：evidence_id 格式 → 分块/证据存在 → 若调用方声明生成答案时的文档哈希，
    必须与当前入库版本一致（否则 409 version_hash_mismatch，防止历史答案被指向
    新版本同名文件）→ 文档存在且文件哈希与入库版本一致。
    哈希不一致抛出 DocumentIntegrityError（路由转 409），不假装定位成功。
    """
    chunk_id = chunk_id_from_evidence_id(evidence_id)
    if not chunk_id:
        raise EvidenceNotFound("证据不存在")
    row = store.get_chunk_location(chunk_id)
    if row is None:
        raise EvidenceNotFound("证据不存在")
    doc = {
        "id": row["document_id"],
        "name": row["document_name"],
        "version": row.get("version"),
        "file_hash": row.get("file_hash"),
        "document_format": row.get("document_format"),
        "total_pages": row.get("total_pages"),
        "total_lines": row.get("total_lines"),
        "drug": row.get("drug"),
        "file_path": row.get("file_path"),
        "text_path": row.get("text_path"),
        "text_hash": row.get("text_hash"),
    }
    _check_version(doc, expected_hash)
    path, raw_text = store.read_verified_document(doc)
    loc = _location_from_row(row)
    content = row.get("content") or ""

    # TXT：额外在已校验原文上复核字符偏移，偏移对不上就如实标记不可精准定位
    if loc["document_format"] != "pdf":
        start, end = loc.get("start_offset"), loc.get("end_offset")
        if (start is None or end is None or start < 0 or end > len(raw_text)
                or normalize_text(raw_text[start:end]) != normalize_text(content)):
            loc["available"] = False
            loc["message"] = "暂无法精准定位原文"
    else:
        boxes = _pdf_boxes(row)
        loc["bounding_boxes"] = boxes
        if not boxes or loc.get("page_number") is None:
            loc["available"] = False
            loc["message"] = "暂无法精准定位原文"

    if not loc["available"] and not loc.get("message"):
        loc["message"] = "暂无法精准定位原文"

    from app.knowledge.source_registry import leaflet_source
    url = leaflet_source(row.get("drug") or "", row.get("file_hash") or "")
    profile = classify_document(row.get("drug") or "", row.get("section_title") or "")
    source_type = "third_party_leaflet" if url else profile["source_type"]
    return {
        "evidence_id": evidence_id,
        "chunk_id": row["chunk_id"],
        "document": {
            "id": doc["id"],
            "name": doc["name"],
            "version": doc["version"],
            "hash": doc["file_hash"],
            "format": doc["document_format"] or "txt",
            "total_pages": doc["total_pages"],
            "total_lines": doc["total_lines"],
            "drug": doc["drug"],
        },
        "source_type": source_type,
        "source_url": url,
        "evidence_level": source_profile(source_type).get("evidence_level"),
        "section_title": row.get("section_title") or "",
        "content": content,
        "location": loc,
        "bounding_boxes": loc["bounding_boxes"],
        "location_available": bool(loc["available"]),
        "location_message": loc.get("message"),
        "document_url": f"/api/documents/{doc['id']}/file",
        "content_url": f"/api/documents/{doc['id']}/content",
    }


def resolve_document_record(document_id: str, expected_hash: str = "") -> dict:
    if not is_valid_document_id(document_id):
        raise DocumentNotFound("文档不存在")
    doc = store.get_document(document_id)
    if doc is None:
        raise DocumentNotFound("文档不存在")
    _check_version(doc, expected_hash)
    return doc


def resolve_document_content(document_id: str, expected_hash: str = "") -> dict:
    """GET /api/documents/{document_id}/content：校验哈希后返回原文文本。"""
    doc = resolve_document_record(document_id, expected_hash)
    _, text = store.read_verified_document(doc)
    fmt = doc.get("document_format") or "txt"
    payload = {
        "document": {
            "id": doc["id"],
            "name": doc["name"],
            "version": doc.get("version"),
            "hash": doc.get("file_hash"),
            "format": fmt,
            "total_pages": doc.get("total_pages"),
            "total_lines": doc.get("total_lines"),
            "drug": doc.get("drug"),
        },
        "format": fmt,
        "content": text,
        "total_lines": len(text.splitlines()),
        "document_url": f"/api/documents/{doc['id']}/file",
    }
    if fmt == "pdf":
        payload["pages"] = [
            {"page_number": i + 1, "text": page}
            for i, page in enumerate(text.split("\f"))
        ]
    return payload


def resolve_document_file(document_id: str, expected_hash: str = "") -> tuple:
    """GET /api/documents/{document_id}/file：返回 (路径, 文档记录)。"""
    doc = resolve_document_record(document_id, expected_hash)
    path, _ = store.read_verified_document(doc)
    return path, doc
