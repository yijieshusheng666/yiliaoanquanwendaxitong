"""统一医疗问答响应与证据数据结构（P1-02 / P1-03）。"""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    source_id: str
    document_id: str = ""
    title: str
    source_type: str
    organization: Optional[str] = None
    version: Optional[str] = None
    url: Optional[str] = None
    snippet: str = ""
    evidence_level: str = "medium"
    status: str = "verified"
    drug: str = ""
    section: str = ""


class SupportedClaim(BaseModel):
    claim: str
    source_ids: List[str] = Field(default_factory=list)
    support_status: Literal[
        "supported", "partially_supported", "unsupported", "conflicted"
    ] = "unsupported"


class MedicalAnswer(BaseModel):
    answer: str
    risk_level: Literal["low", "medium", "high", "emergency"] = "low"
    emergency: bool = False
    evidence: List[EvidenceItem] = Field(default_factory=list)
    disclaimer: str = ""
    insufficient_evidence: bool = False
