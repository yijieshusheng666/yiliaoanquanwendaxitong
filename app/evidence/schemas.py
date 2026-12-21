"""统一证据数据结构（方案第三节）。

- EvidenceLocation：原文字符范围（左闭右开）、行号、PDF 页码与坐标；
- EvidenceItem：证据级来源对象，兼容现有 sources 的 drug/section/text 字段；
- AnswerCitation：答案论断与证据的绑定关系。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class EvidenceLocation(BaseModel):
    page_number: Optional[int] = None
    # 原文字符范围，左闭右开
    start_offset: Optional[int] = None
    end_offset: Optional[int] = None
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    # PDF 页面中的文本坐标（单位：PDF point，原点左上角；随页面尺寸缩放）
    bounding_boxes: List[Dict[str, Any]] = Field(default_factory=list)
    document_format: str = "txt"
    available: bool = False
    message: Optional[str] = None


class EvidenceDocument(BaseModel):
    id: str
    name: str
    version: Optional[str] = None
    hash: Optional[str] = None
    format: str = "txt"
    total_pages: Optional[int] = None
    total_lines: Optional[int] = None
    drug: Optional[str] = None


class EvidenceItem(BaseModel):
    evidence_id: str
    document_id: str = ""
    document_name: str = ""
    source_type: str = "official_label"
    organization: Optional[str] = None
    document_version: Optional[str] = None
    document_hash: Optional[str] = None
    chunk_id: str
    section_title: Optional[str] = None
    content: str
    location: EvidenceLocation = Field(default_factory=EvidenceLocation)
    relevance_score: Optional[float] = None
    evidence_level: Optional[str] = None


class AnswerCitation(BaseModel):
    citation_id: str
    number: int
    evidence_ids: List[str] = Field(default_factory=list)
    claim: Optional[str] = None
    verified: bool = False
    status: str = "unverified"
    evidence_level: str = "none"
    reason: Optional[str] = None
