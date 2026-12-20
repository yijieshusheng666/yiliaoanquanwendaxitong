"""当前对话附件解析。

附件只在当前请求中使用，不写入知识库，不持久化原文件与正文。
支持：
- PDF：pypdf 提取文本（最多 100 页；扫描版 PDF 暂不支持 OCR）
- DOCX：python-docx 提取段落与表格
- TXT：自动识别常见中文编码
- JPG / JPEG / PNG：Tesseract OCR（需系统安装 tesseract 及 chi_sim 语言包）

限制：单文件 ≤ 10MB、最多 5 个、总大小 ≤ 30MB、单个附件文本 ≤ 20000 字符。
"""
from __future__ import annotations

import asyncio
import io
import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import List, Optional

MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_FILES = 5
MAX_TOTAL_SIZE = 30 * 1024 * 1024
MAX_TEXT_CHARS = 20000
MAX_PDF_PAGES = 100

ALLOWED_TYPES = {".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png"}
IMAGE_TYPES = {".jpg", ".jpeg", ".png"}
TYPE_LABELS = {
    ".pdf": "PDF",
    ".docx": "Word",
    ".txt": "TXT",
    ".jpg": "图片",
    ".jpeg": "图片",
    ".png": "图片",
}

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_TRUNCATE_NOTE = "\n…（内容过长，已截断）"


class AttachmentError(ValueError):
    """附件整体校验失败（数量/大小/类型），接口层转为 400。"""


@dataclass
class ParsedAttachment:
    filename: str
    file_type: str
    text: str
    status: str = "completed"  # completed / failed
    error: str = ""


def clean_text(text: str) -> str:
    """清洗提取文本：去控制字符、统一换行、压缩空行、限制最大长度。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub("", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    text = "\n".join(line.rstrip() for line in text.split("\n")).strip()
    if len(text) > MAX_TEXT_CHARS:
        keep = MAX_TEXT_CHARS - len(_TRUNCATE_NOTE)
        text = text[:keep].rstrip() + _TRUNCATE_NOTE
    return text


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    parts = []
    for page in list(reader.pages)[:MAX_PDF_PAGES]:
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - 单页解析失败不影响其他页
            text = ""
        if text.strip():
            parts.append(text.strip())
    return "\n\n".join(parts)


def _extract_docx(data: bytes) -> str:
    from docx import Document

    document = Document(io.BytesIO(data))
    parts: List[str] = []
    for paragraph in document.paragraphs:
        text = (paragraph.text or "").strip()
        if text:
            parts.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _extract_image(data: bytes) -> str:
    """图片 OCR：需要系统安装 Tesseract 程序及 chi_sim 中文语言包。"""
    try:
        import pytesseract
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "图片 OCR 需要安装 pytesseract 与 Pillow，请先执行 pip install -r requirements.txt"
        ) from exc

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        return pytesseract.image_to_string(image, lang="chi_sim+eng") or ""
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError(
            "图片 OCR 需要系统安装 Tesseract 程序（并配置 PATH），当前未检测到 tesseract 可执行文件"
        ) from exc
    except pytesseract.TesseractError as exc:
        message = str(exc)
        if "chi_sim" in message or "Failed loading language" in message:
            raise RuntimeError(
                "图片 OCR 缺少中文语言包 chi_sim，请安装 tesseract 中文语言包后重试"
            ) from exc
        raise RuntimeError(f"图片 OCR 识别失败：{message[:120]}") from exc
    except Exception as exc:  # noqa: BLE001 - 损坏图片等
        raise RuntimeError(f"图片解析失败：{type(exc).__name__}") from exc


def _extract_text(file_type: str, data: bytes) -> str:
    if file_type == ".txt":
        return _decode_text(data)
    if file_type == ".pdf":
        return _extract_pdf(data)
    if file_type == ".docx":
        return _extract_docx(data)
    if file_type in IMAGE_TYPES:
        return _extract_image(data)
    raise AttachmentError(f"不支持的文件类型：{file_type}")


def _empty_text_error(file_type: str) -> str:
    if file_type == ".pdf":
        return "未能从 PDF 中提取到文字（可能是扫描版 PDF，扫描件 OCR 暂不支持）"
    if file_type in IMAGE_TYPES:
        return "图片中未识别到文字，请确认图片清晰且包含可读文字"
    return "未能从文件中提取到有效文字"


async def parse_attachments(files) -> List[ParsedAttachment]:
    """校验并解析本次上传的附件。

    整体校验失败（数量/类型/大小超限）抛 AttachmentError；
    单个文件解析失败返回 status="failed" 的 ParsedAttachment（不阻断其他附件）。
    """
    files = [f for f in (files or []) if f is not None]
    if not files:
        return []
    if len(files) > MAX_FILES:
        raise AttachmentError(f"最多只能上传 {MAX_FILES} 个附件")

    pending = []
    total_size = 0
    for upload in files:
        name = (getattr(upload, "filename", "") or "").strip() or "未命名文件"
        file_type = PurePath(name).suffix.lower()
        if not file_type:
            file_type = ""
        if file_type not in ALLOWED_TYPES:
            raise AttachmentError(
                f"不支持的文件类型：{name}（仅支持 PDF、DOCX、TXT、JPG、PNG）"
            )
        try:
            data = await upload.read()
        finally:
            try:
                await upload.close()
            except Exception:  # noqa: BLE001
                pass
        size = len(data)
        if size > MAX_FILE_SIZE:
            raise AttachmentError(f"{name} 超过 10MB 限制")
        total_size += size
        if total_size > MAX_TOTAL_SIZE:
            raise AttachmentError("附件总大小不能超过 30MB")
        pending.append((name, file_type, data))

    parsed: List[ParsedAttachment] = []
    for name, file_type, data in pending:
        try:
            raw_text = await asyncio.to_thread(_extract_text, file_type, data)
            text = clean_text(raw_text)
        except AttachmentError:
            raise
        except Exception as exc:  # noqa: BLE001 - 单文件失败不阻断其他附件
            parsed.append(ParsedAttachment(
                filename=name, file_type=file_type, text="",
                status="failed", error=str(exc) or type(exc).__name__,
            ))
            continue
        if not text:
            parsed.append(ParsedAttachment(
                filename=name, file_type=file_type, text="",
                status="failed", error=_empty_text_error(file_type),
            ))
        else:
            parsed.append(ParsedAttachment(
                filename=name, file_type=file_type, text=text,
                status="completed",
            ))
    return parsed


def format_attachment_context(attachments: Optional[List[ParsedAttachment]]) -> str:
    """把解析后的附件格式化为提示词中的临时资料块（不写库、不进入知识库）。"""
    if not attachments:
        return ""
    blocks = []
    for index, att in enumerate(attachments, 1):
        label = TYPE_LABELS.get(att.file_type, att.file_type.lstrip(".").upper())
        if att.status == "completed" and att.text:
            blocks.append(f"[附件{index}] {att.filename}（{label}）\n{att.text}")
        else:
            blocks.append(
                f"[附件{index}] {att.filename}（{label}）\n"
                f"解析失败：{att.error or '未能提取有效文字'}"
            )
    return "\n\n".join(blocks)
