"""知识记录元数据模型（P1-04 来源治理）。"""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class KnowledgeMetadata(BaseModel):
    source_id: str
    document_id: str
    title: str
    organization: str = ""
    source_type: str = "official_label"
    source_url: Optional[str] = None
    publication_date: Optional[str] = None
    version: Optional[str] = None
    collected_at: str = ""
    applicable_population: List[str] = Field(default_factory=list)
    evidence_level: str = "high"
    review_status: str = "pending"  # pending / approved / rejected
    reviewer_id: Optional[str] = None
    is_demo: bool = False
