"""说明书文本解析与语义分块。

分块规则：按【章节】切分（适应症/用法用量/禁忌/注意事项/药物相互作用/特殊人群用药…），
每个分块携带元数据 drug（药品名）与 section（章节名），供精准检索与溯源展示。
超长章节按句边界二次切分，保证单块长度可控。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from app.config import CHUNK_MAX_CHARS, TEXT_DIR

SECTION_RE = re.compile(r"【([^】]+)】")

# 无需进入知识库的章节（贮藏信息有用，保留）
SKIP_SECTIONS = {"药品名称", "规格"}


def document_id_for_drug(drug: str) -> str:
    """稳定文档 ID：同一药品的说明书在不同版本间保持同一 document_id。"""
    digest = hashlib.sha1((drug or "").strip().encode("utf-8")).hexdigest()[:12]
    return f"doc_{digest}"


def make_chunk_id(drug: str, section: str, text: str,
                  seen: Optional[Dict[str, int]] = None) -> str:
    """与证据库一致的稳定 chunk_id；同文档内重复文本追加序号消歧。"""
    base = "chunk_" + hashlib.sha1(
        f"{drug}|{section}|{text}".encode("utf-8")).hexdigest()[:12]
    if seen is None:
        return base
    count = seen.get(base, 0) + 1
    seen[base] = count
    return base if count == 1 else f"{base}_{count}"


def parse_txt(path: Path) -> List[Tuple[str, str]]:
    return split_sections(path.read_text(encoding="utf-8"))


def split_sections(raw: str) -> List[Tuple[str, str]]:
    """按【章节】标记切分，返回 [(章节名, 内容)]。"""
    if not SECTION_RE.search(raw):
        return [("说明书全文", raw.strip())]
    sections: List[Tuple[str, str]] = []
    current, buf = None, []
    for line in raw.splitlines():
        m = SECTION_RE.search(line)
        if m:
            if current and "".join(buf).strip():
                sections.append((current, "".join(buf).strip()))
            current, buf = m.group(1), [line[m.end():]]
        else:
            buf.append(line)
    if current and "".join(buf).strip():
        sections.append((current, "".join(buf).strip()))
    return sections


def _split_long(text: str, max_chars: int = CHUNK_MAX_CHARS) -> List[str]:
    """按句切分超长内容。"""
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[。；;])", text)
    chunks, buf = [], ""
    for s in sentences:
        if len(buf) + len(s) > max_chars and buf:
            chunks.append(buf)
            buf = s
        else:
            buf += s
    if buf:
        chunks.append(buf)
    return chunks or [text]


def chunk_document(drug: str, sections: List[Tuple[str, str]]) -> List[dict]:
    """药品说明书 -> 分块列表，每块携带 drug / section / 稳定 ID。"""
    chunks = []
    seen: Dict[str, int] = {}
    document_id = document_id_for_drug(drug)
    for section, content in sections:
        if section in SKIP_SECTIONS:
            continue
        for piece in _split_long(content):
            text = piece.strip()
            if not text:
                continue
            chunks.append({
                "drug": drug,
                "section": section,
                "text": text,
                "chunk_id": make_chunk_id(drug, section, text, seen),
                "document_id": document_id,
            })
    return chunks


def iter_all_chunks(text_dir: Optional[Path] = None,
                    pdf_dir: Optional[Path] = None,
                    data_dir: Optional[Path] = None) -> Iterator[dict]:
    """遍历知识库全部说明书文本并分块，附带稳定 ID 与 TXT/PDF 定位信息。

    权威输入为 data/texts/*.txt；若同名 PDF 存在且文字层与分块精确匹配，
    则页码/坐标采用 PDF，否则如实回退 TXT 行号与字符偏移。
    """
    from app import config as app_config
    from app.evidence.parser import parse_document_files

    text_dir = Path(text_dir or app_config.TEXT_DIR)
    pdf_dir = Path(pdf_dir or app_config.PDF_DIR)
    data_dir = Path(data_dir or app_config.DATA_DIR)
    manifest = data_dir / "import" / "leaflet_sources.json"
    sources = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    pdf_map: Dict[str, Path] = {}
    if pdf_dir.exists():
        for pdf in sorted(pdf_dir.rglob("*.pdf")):
            pdf_map.setdefault(pdf.stem, pdf)

    for txt in sorted(text_dir.glob("*.txt")):
        record = parse_document_files(txt, pdf_map.get(txt.stem), data_dir)
        source = sources.get(record["drug"], {})
        if source.get("sha256") != record["text_hash"].removeprefix("sha256:"):
            source = {}
        for index, chunk in enumerate(record["chunks"]):
            bbox = None
            if chunk.get("bbox_json"):
                try:
                    bbox = json.loads(chunk["bbox_json"])
                except (TypeError, ValueError):
                    bbox = None
            yield {
                "drug": record["drug"],
                "section": chunk["section_title"],
                "text": chunk["content"],
                "chunk_id": chunk["chunk_id"],
                "chunk_index": index,
                "document_id": record["document_id"],
                "document_version": record["version"],
                "document_name": record["name"],
                "document_format": record["document_format"],
                "page_number": chunk["page_number"],
                "start_offset": chunk["loc_start_offset"],
                "end_offset": chunk["loc_end_offset"],
                "txt_start_offset": chunk["txt_start_offset"],
                "txt_end_offset": chunk["txt_end_offset"],
                "line_start": chunk["line_start"],
                "line_end": chunk["line_end"],
                "bounding_boxes": bbox.get("boxes", []) if bbox else [],
                "location_available": bool(chunk["location_available"]),
                "source_hash": record["file_hash"],
                "source_url": source.get("source_url"),
            }


def count_documents(text_dir: Path = TEXT_DIR) -> int:
    return len(list(text_dir.glob("*.txt")))
