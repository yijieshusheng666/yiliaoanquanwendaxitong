"""统一证据收集器与证据对象构造（P1-03 / P1-04）。

所有安全入口（RAG、Agent、离线模板、DDI）都构造带唯一 source_id 的证据对象，
由 EvidenceCollector 统一去重并分配全局引用编号，避免多次工具调用各自从 [1] 开始。
"""
from __future__ import annotations

import hashlib
from typing import Any, Dict, Iterable, List, Optional

from app.knowledge.source_registry import classify_document, source_profile


def _hash_text(text: str) -> str:
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:12]


def build_evidence_item(
    *,
    drug: str,
    section: str = "",
    text: str,
    title: Optional[str] = None,
    source_type: Optional[str] = None,
    organization: Optional[str] = None,
    version: Optional[str] = None,
    chunk_id: Optional[str] = None,
    source_id: Optional[str] = None,
    evidence_level: Optional[str] = None,
    verified: bool = True,
    url: Optional[str] = None,
) -> Dict[str, Any]:
    """构造带唯一 source_id 的证据/来源对象（兼容旧字段 drug/section/text）。"""
    profile = (
        source_profile(source_type) if source_type
        else classify_document(drug or title or "", section)
    )
    stype = source_type or profile.get("source_type", "official_label")
    level = evidence_level or profile.get("evidence_level", "medium")
    org = organization or profile.get("organization", "")
    doc_title = title or (
        "药物相互作用数据库" if stype == "ddi_database" else f"{drug}说明书"
    )
    chunk = chunk_id or ("chunk_" + _hash_text(f"{drug}|{section}|{text}"))
    sid = source_id or (
        f"{stype}::{drug or doc_title}::{section or 'general'}::{chunk}"
    )
    snippet = (text or "").strip()
    item: Dict[str, Any] = {
        "source_id": sid,
        "document_id": f"{stype}:{drug or doc_title}",
        "title": doc_title,
        "source_type": stype,
        "organization": org,
        "version": version,
        "url": url,
        "chunk_id": chunk,
        "content": text or "",
        "snippet": snippet[:300],
        "evidence_level": level,
        "verified": bool(verified),
        # 兼容原有来源展示 / 引用锚定逻辑
        "drug": drug or doc_title,
        "section": section,
        "text": text or "",
        # 证据级引用字段（方案第三节；定位信息由 evidence 定位库补全）
        "evidence_id": "ev_" + chunk,
        "document_name": None,
        "document_version": None,
        "document_hash": None,
        "document_format": None,
        "section_title": section,
        "page_number": None,
        "start_offset": None,
        "end_offset": None,
        "line_start": None,
        "line_end": None,
        "bounding_boxes": [],
        "location_available": False,
        "document_url": None,
        "content_url": None,
    }
    # 补全原文定位（SQLite 定位库未就绪 / 非说明书来源时保持无定位，不伪造）
    try:
        from app.evidence.resolver import enrich_evidence_source
        enrich_evidence_source(item)
    except Exception:  # noqa: BLE001 - 定位补全失败不影响问答与引用校验
        pass
    if source_id is None:
        # 定位成功时 chunk_id 可能替换为库中规范 ID，统一重算 source_id 保持稳定
        item["source_id"] = (
            f"{stype}::{drug or doc_title}::{section or 'general'}::"
            f"{item.get('chunk_id') or chunk}"
        )
    return item


def assign_citation_numbers(evidence: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    """为证据列表分配全局引用编号（1 起）。"""
    return {item["source_id"]: index for index, item in enumerate(evidence, 1)}


class EvidenceCollector:
    """去重收集证据并统一编号。"""

    def __init__(self) -> None:
        self._items: Dict[str, Dict[str, Any]] = {}
        self._order: List[str] = []

    def add(self, evidence: Dict[str, Any]) -> Dict[str, Any]:
        source_id = evidence.get("source_id")
        if not source_id:
            raise ValueError("evidence 缺少 source_id")
        if source_id not in self._items:
            self._items[source_id] = evidence
            self._order.append(source_id)
        return self._items[source_id]

    def add_many(self, evidence_list: Iterable[Dict[str, Any]]) -> None:
        for item in evidence_list:
            self.add(item)

    def get_all(self) -> List[Dict[str, Any]]:
        return [self._items[sid] for sid in self._order]

    def numbers(self) -> Dict[str, int]:
        return assign_citation_numbers(self.get_all())

    def __len__(self) -> int:
        return len(self._order)
