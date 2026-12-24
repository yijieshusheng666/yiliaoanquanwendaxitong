"""证据详情与原文文档访问接口（方案第四节 4）。

- GET /api/evidence/{evidence_id}
- GET /api/documents/{document_id}/content
- GET /api/documents/{document_id}/file

安全约束：
- 只接受后端生成的 evidence_id / document_id，绝不接受前端传入文件路径；
- 文档路径只来自 SQLite 中的受控相对路径，解析后必须位于知识库目录内；
- 每次访问都校验原始文件哈希与入库版本一致（文件被替换返回 409）；
- 需要有效的访问身份（管理员账号或浏览器匿名身份 Cookie）。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import FileResponse, JSONResponse

from app.api.user_routes import get_optional_user
from app.core.identity import ANONYMOUS_COOKIE, identity_of
from app.evidence import resolver, store

router = APIRouter(prefix="/api", tags=["evidence"])


def _require_identity(request: Request, user: Optional[dict],
                      x_anon_id: str = "") -> Optional[str]:
    """要求请求自带有效身份凭据（管理员 Bearer / X-Anon-Id / 匿名身份 Cookie）。

    不能依赖中间件临时生成的匿名身份：没有任何凭据的请求视为无权访问文档。
    """
    if user:
        return identity_of(user)
    header_identity = identity_of(None, x_anon_id or "")
    if header_identity:
        return header_identity
    cookie_value = request.cookies.get(ANONYMOUS_COOKIE, "")
    if cookie_value:
        return identity_of(None, cookie_value)
    return None


def _error(status: int, detail: str, code: str = "") -> JSONResponse:
    body = {"detail": detail}
    if code:
        body["code"] = code
    return JSONResponse(status_code=status, content=body)


@router.get("/evidence/{evidence_id}")
async def get_evidence(evidence_id: str, request: Request,
                       expected_hash: str = "",
                       user: Optional[dict] = Depends(get_optional_user),
                       x_anon_id: str = Header(default="")):
    """返回证据详情（文档版本/哈希、章节、页码/坐标或行号/偏移、原文访问地址）。

    expected_hash 可选：调用方携带生成答案时记录的文档哈希，服务端校验版本一致。
    """
    if _require_identity(request, user, x_anon_id) is None:
        return _error(401, "需要有效的访问身份")
    try:
        return resolver.resolve_evidence_detail(
            evidence_id, expected_hash=(expected_hash or "").strip()[:128])
    except resolver.EvidenceNotFound as exc:
        return _error(404, str(exc))
    except store.DocumentIntegrityError as exc:
        return _error(409, str(exc), exc.code)
    except Exception as exc:  # noqa: BLE001
        return _error(500, f"证据读取失败：{exc}")


@router.get("/documents/{document_id}/content")
async def get_document_content(document_id: str, request: Request,
                               expected_hash: str = "",
                               user: Optional[dict] = Depends(get_optional_user),
                               x_anon_id: str = Header(default="")):
    """返回校验过版本哈希的原文文本（TXT 全文或 PDF 逐页文字），供原文阅读器使用。"""
    if _require_identity(request, user, x_anon_id) is None:
        return _error(401, "需要有效的访问身份")
    try:
        return resolver.resolve_document_content(document_id, expected_hash.strip())
    except resolver.DocumentNotFound as exc:
        return _error(404, str(exc))
    except store.DocumentIntegrityError as exc:
        return _error(409, str(exc), exc.code)
    except Exception as exc:  # noqa: BLE001
        return _error(500, f"文档读取失败：{exc}")


@router.get("/documents/{document_id}/file")
async def get_document_file(document_id: str, request: Request,
                            expected_hash: str = "",
                            user: Optional[dict] = Depends(get_optional_user),
                            x_anon_id: str = Header(default="")):
    """受权限保护地提供原始说明书文件（PDF.js 阅读 / 下载原始文档）。"""
    if _require_identity(request, user, x_anon_id) is None:
        return _error(401, "需要有效的访问身份")
    try:
        path, doc = resolver.resolve_document_file(document_id, expected_hash.strip())
    except resolver.DocumentNotFound as exc:
        return _error(404, str(exc))
    except store.DocumentIntegrityError as exc:
        return _error(409, str(exc), exc.code)
    except Exception as exc:  # noqa: BLE001
        return _error(500, f"原始文档读取失败：{exc}")
    fmt = doc.get("document_format") or "txt"
    media_type = "application/pdf" if fmt == "pdf" else "text/plain; charset=utf-8"
    return FileResponse(
        str(path),
        media_type=media_type,
        filename=doc.get("name") or "document",
        headers={"Cache-Control": "private, no-store"},
    )
