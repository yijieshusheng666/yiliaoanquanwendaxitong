"""原文解析与定位映射（方案第四节 1）。

- TXT：保持与 ``app.core.ingestion.split_sections/chunk_document`` 完全一致的
  章节切分与超长切分文本，同时计算每个分块在固定原文中的字符偏移（左闭右开）
  与行号；
- PDF：优先用 PyMuPDF(fitz) 提取每页文字与字符坐标。只有当一个文档的全部分块
  都能在 PDF 规范化全文中按顺序精确匹配时，才把 PDF 作为展示原文（页码 + 坐标），
  否则回退到 TXT 原文（行号 + 字符偏移）——绝不把与检索文本不一致的旧版 PDF
  当作证据原文展示。
- 扫描件/无文字层 PDF 无法提取文字，同样回退 TXT；OCR 属后续扩展（P2）。

定位数据在入库阶段一次性计算并落库，不在用户点击引用时临时搜索。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.ingestion import (SECTION_RE, SKIP_SECTIONS, _split_long,
                                document_id_for_drug, make_chunk_id)

_WS_RE = re.compile(r"\s+")
_LINE_ENDINGS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"


def normalize_text(text: str) -> str:
    """去除全部空白，用于跨换行/断行的原文比对（只用于校验，不改变展示文本）。"""
    return _WS_RE.sub("", text or "")


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _split_lines_with_offsets(raw: str) -> Tuple[List[str], List[int]]:
    """返回 (lines, line_starts)：lines 与 raw.splitlines() 一致，line_starts 为行首偏移。"""
    lines = raw.splitlines()
    starts: List[int] = []
    cursor = 0
    for line in lines:
        idx = raw.find(line, cursor) if line else cursor
        if idx < 0:
            idx = cursor
        starts.append(idx)
        cursor = idx + len(line)
        # 只越过当前行的一个换行符（\r\n 视为一个换行）
        if raw.startswith("\r\n", cursor):
            cursor += 2
        elif cursor < len(raw) and raw[cursor] in _LINE_ENDINGS:
            cursor += 1
    return lines, starts


def _line_number(line_starts: List[int], offset: int) -> int:
    """偏移量所在行号（1 起）。"""
    if not line_starts:
        return 1
    lo, hi = 0, len(line_starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if line_starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


def _parse_txt_sections(raw: str) -> List[dict]:
    """复刻 split_sections 的章节切分，同时记录每段正文的 raw 偏移映射。"""
    if not SECTION_RE.search(raw):
        stripped = raw.strip()
        if not stripped:
            return []
        start = raw.find(stripped)
        if start < 0:
            start = 0
        return [{
            "section": "说明书全文",
            "segments": [(stripped, start)],
        }]

    lines, line_starts = _split_lines_with_offsets(raw)
    sections: List[dict] = []
    current: Optional[str] = None
    segments: List[Tuple[str, int]] = []

    def flush() -> None:
        nonlocal current, segments
        if current is None:
            segments = []
            return
        joined = "".join(piece for piece, _ in segments)
        if joined.strip():
            sections.append({"section": current, "segments": list(segments)})
        current, segments = None, []

    for i, line in enumerate(lines):
        m = SECTION_RE.search(line)
        if m:
            flush()
            current = m.group(1)
            segments = [(line[m.end():], line_starts[i] + m.end())]
        elif current is not None:
            segments.append((line, line_starts[i]))
    flush()
    return sections


def _section_chunks(section: str, segments: List[Tuple[str, int]],
                    line_starts: List[int]) -> List[dict]:
    """把一个章节按 chunk_document 的规则切成 chunk，并计算精确 raw 偏移与行号。"""
    joined = "".join(piece for piece, _ in segments)
    if not joined.strip():
        return []
    # joined 每个字符对应的 raw 偏移
    char_offsets: List[int] = []
    for piece, raw_start in segments:
        char_offsets.extend(range(raw_start, raw_start + len(piece)))
    stripped = joined.strip()
    lead = len(joined) - len(joined.lstrip())
    chunks: List[dict] = []
    cursor = 0
    for piece in _split_long(stripped):
        text = piece.strip()
        if not text:
            continue
        loc = stripped.find(text, cursor)
        if loc < 0:
            loc = stripped.find(text)
        if loc >= 0 and char_offsets:
            js = min(lead + loc, len(char_offsets) - 1)
            je = min(lead + loc + len(text), len(char_offsets))
            start_raw = char_offsets[js]
            end_raw = char_offsets[je - 1] + 1 if je > js else start_raw + len(text)
            cursor = loc + len(text)
        else:  # 兜底：理论上不会走到（_split_long 输出必为 stripped 的子串）
            start_raw = char_offsets[0] if char_offsets else 0
            end_raw = start_raw + len(text)
        chunks.append({
            "section": section,
            "text": text,
            "start_offset": start_raw,
            "end_offset": end_raw,
            "line_start": _line_number(line_starts, start_raw),
            "line_end": _line_number(line_starts, max(start_raw, end_raw - 1)),
        })
    return chunks


def parse_txt_chunks(raw: str, drug: str) -> List[dict]:
    """解析 TXT 原文 → 带位置的分块列表（顺序/文本与 iter_all_chunks 一致）。"""
    lines, line_starts = _split_lines_with_offsets(raw)
    seen: Dict[str, int] = {}
    chunks: List[dict] = []
    for sec in _parse_txt_sections(raw):
        section = sec["section"]
        if section in SKIP_SECTIONS:
            continue
        for item in _section_chunks(section, sec["segments"], line_starts):
            span_text = raw[item["start_offset"]:item["end_offset"]]
            available = normalize_text(span_text) == normalize_text(item["text"])
            chunks.append({
                "chunk_id": make_chunk_id(drug, section, item["text"], seen),
                "section_title": section,
                "content": item["text"],
                "start_offset": item["start_offset"],
                "end_offset": item["end_offset"],
                "line_start": item["line_start"],
                "line_end": item["line_end"],
                "location_available": available,
            })
    return chunks


def extract_pdf_info(pdf_path: Path) -> Optional[dict]:
    """提取 PDF 文字，保留去除空白后每个字符在显示页面上的坐标。"""
    try:
        import fitz  # PyMuPDF
    except Exception:  # noqa: BLE001 - 未安装 PyMuPDF 时回退 TXT 定位
        return None
    try:
        doc = fitz.open(str(pdf_path))
    except Exception:  # noqa: BLE001
        return None
    try:
        pages_raw: List[str] = []
        spans: List[dict] = []
        char_spans: List[int] = []
        norm_parts: List[str] = []
        for page_index, page in enumerate(doc):
            page_no = page_index + 1
            rect = page.rect
            raw_lines: List[str] = []
            rotation = page.rotation_matrix if page.rotation else None
            flags = fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_PRESERVE_IMAGES
            for block in page.get_text("rawdict", flags=flags).get("blocks", []) or []:
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []) or []:
                    line_text = ""
                    for span in line.get("spans", []) or []:
                        chars = span.get("chars", [])
                        text = "".join(ch["c"] for ch in chars)
                        line_text += text
                        ntext = normalize_text(text)
                        if not ntext:
                            continue
                        # PyMuPDF 的文字坐标基于未旋转页面，page.rect 和 PDF.js
                        # 的默认视口则已经应用了 /Rotate。只在此处做一次转换。
                        bounds = []
                        for ch in chars:
                            value = normalize_text(ch["c"])
                            if not value:
                                continue
                            bbox = ch["bbox"]
                            if rotation is not None:
                                bbox = tuple(fitz.Rect(bbox) * rotation)
                            bounds.extend([bbox] * len(value))
                        spans.append({
                            "page": page_no,
                            "start": len(char_spans),
                            "bounds": bounds,
                            "page_width": float(rect.width),
                            "page_height": float(rect.height),
                        })
                        norm_parts.append(ntext)
                        char_spans.extend([len(spans) - 1] * len(ntext))
                    if line_text.strip():
                        raw_lines.append(line_text)
            pages_raw.append("\n".join(raw_lines))
        if not spans:
            return None
        return {
            "normalized_text": "".join(norm_parts),
            "char_spans": char_spans,
            "spans": spans,
            "pages": pages_raw,
            "total_pages": len(pages_raw),
        }
    finally:
        doc.close()


def locate_chunks_in_pdf(pdf_info: dict, chunks: List[dict]) -> Optional[List[dict]]:
    """把全部分块按顺序映射到 PDF 规范化全文与 span 坐标。

    全部命中才返回位置列表；任一未命中返回 None（该文档改用 TXT 原文定位）。
    """
    norm_full = pdf_info.get("normalized_text", "")
    char_spans: List[int] = pdf_info.get("char_spans", [])
    spans: List[dict] = pdf_info.get("spans", [])
    if not norm_full or not spans:
        return None

    locations: List[dict] = []
    cursor = 0
    for chunk in chunks:
        nc = normalize_text(chunk["content"])
        if not nc:
            return None
        pos = norm_full.find(nc, cursor)
        # 不能回到已消费的段落复用同一句话，否则会把后面的引用标到前一节。
        if pos < 0:
            return None
        end = pos + len(nc)
        cursor = end
        boxes = []
        for idx in dict.fromkeys(char_spans[pos:end]):
            sp = spans[idx]
            # 一个 span 可能还包含标题或相邻分块。只合并交集中的字符框。
            start = sp["start"]
            bounds = sp["bounds"][max(0, pos - start):end - start]
            left, top, right, bottom = zip(*bounds)
            x0, y0 = max(0, min(left)), max(0, min(top))
            x1, y1 = min(sp["page_width"], max(right)), min(sp["page_height"], max(bottom))
            if x1 <= x0 or y1 <= y0:
                return None
            boxes.append({
                "page": sp["page"],
                "x": round(x0, 2),
                "y": round(y0, 2),
                "width": round(max(0.0, x1 - x0), 2),
                "height": round(max(0.0, y1 - y0), 2),
                "page_width": round(sp["page_width"], 2),
                "page_height": round(sp["page_height"], 2),
            })
        if not boxes:
            return None
        locations.append({
            "page_number": boxes[0]["page"],
            "boxes": boxes,
            "start_offset": pos,
            "end_offset": end,
            "raw_text": chunk["content"],
            "normalized_text": nc,
        })
    return locations


def _rel_path(path: Path, data_dir: Path) -> str:
    try:
        return path.resolve().relative_to(data_dir.resolve()).as_posix()
    except ValueError:
        return path.name


def parse_document_files(txt_path: Path, pdf_path: Optional[Path],
                         data_dir: Path) -> dict:
    """解析一份说明书（TXT 权威文本 + 可选 PDF 原始文件），产出落库记录。"""
    raw_bytes = txt_path.read_bytes()
    raw = raw_bytes.decode("utf-8")
    drug = txt_path.stem
    document_id = document_id_for_drug(drug)
    chunks = parse_txt_chunks(raw, drug)

    pri_path: Path = txt_path
    doc_format = "txt"
    total_pages: Optional[int] = None
    total_lines: Optional[int] = len(raw.splitlines())
    pdf_locations: Optional[List[dict]] = None
    pdf_info: Optional[dict] = None

    if pdf_path is not None and pdf_path.exists() and chunks:
        pdf_info = extract_pdf_info(pdf_path)
        if pdf_info is not None:
            pdf_locations = locate_chunks_in_pdf(pdf_info, chunks)
            if pdf_locations is not None:
                pri_path = pdf_path
                doc_format = "pdf"
                total_pages = pdf_info["total_pages"]

    file_bytes = pri_path.read_bytes()
    file_hash = _sha256_bytes(file_bytes)
    text_hash = _sha256_bytes(raw_bytes)
    digest = file_hash.split(":", 1)[-1][:12]

    records: List[dict] = []
    for index, chunk in enumerate(chunks):
        if doc_format == "pdf" and pdf_locations is not None:
            loc = pdf_locations[index]
            page_number = loc["page_number"]
            bbox_json = json.dumps({
                "coordinate_system": "pdf_points_top_left",
                "boxes": loc["boxes"],
            }, ensure_ascii=False)
            loc_start = loc["start_offset"]
            loc_end = loc["end_offset"]
            raw_text = loc["raw_text"]
            normalized_text = loc["normalized_text"]
        else:
            page_number = None
            bbox_json = None
            loc_start = chunk["start_offset"]
            loc_end = chunk["end_offset"]
            raw_text = chunk["content"]
            normalized_text = normalize_text(chunk["content"])
        records.append({
            "chunk_id": chunk["chunk_id"],
            "section_title": chunk["section_title"],
            "content": chunk["content"],
            "txt_start_offset": chunk["start_offset"],
            "txt_end_offset": chunk["end_offset"],
            "line_start": chunk["line_start"],
            "line_end": chunk["line_end"],
            "page_number": page_number,
            "bbox_json": bbox_json,
            "loc_start_offset": loc_start,
            "loc_end_offset": loc_end,
            "raw_text": raw_text,
            "normalized_text": normalized_text,
            "location_available": bool(chunk["location_available"]),
        })

    return {
        "document_id": document_id,
        "drug": drug,
        "name": pri_path.name,
        "file_path": _rel_path(pri_path, data_dir),
        "text_path": _rel_path(txt_path, data_dir),
        "file_hash": file_hash,
        "text_hash": text_hash,
        "version": f"sha256:{digest}",
        "document_format": doc_format,
        "total_pages": total_pages,
        "total_lines": total_lines,
        "chunks": records,
    }
