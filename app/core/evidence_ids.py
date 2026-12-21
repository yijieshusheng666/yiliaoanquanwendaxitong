"""证据 ID / 文档 ID 的格式校验（后端控制 ID，前端不能借 ID 传入任意路径）。"""
from __future__ import annotations

import re

_EVIDENCE_RE = re.compile(r"^ev_(chunk_[A-Za-z0-9_]{6,64})$")
_DOCUMENT_RE = re.compile(r"^doc_[a-f0-9]{12}$")


def evidence_id_for_chunk(chunk_id: str) -> str:
    return f"ev_{chunk_id}"


def chunk_id_from_evidence_id(evidence_id: str) -> str:
    m = _EVIDENCE_RE.match((evidence_id or "").strip())
    return m.group(1) if m else ""


def is_valid_document_id(document_id: str) -> bool:
    return bool(_DOCUMENT_RE.match((document_id or "").strip()))
