"""知识库管理后台 API：文档增删查 + 索引版本治理（仅管理员）。

- 文档以 data/texts/*.txt 为权威输入（文件名=药品名，内容按【章节】结构化）；
- 上传/删除只改语料文件，不自动重建索引——由管理员显式触发 /api/admin/index/rebuild
  （构建耗时且需嵌入模型就绪，避免每次上传都卡顿）；
- 重建走版本化流程（chroma_v{n}），失败自动回滚；重建/回滚后均重置检索单例指向新版本。

鉴权：全部接口 require_admin（Bearer token，role=admin）。
"""
import os
import re
from pathlib import Path
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.config import TEXT_DIR
from app.core import audit as audit_core
from app.core import custom_models as custom_models_core
from app.core import review as review_core
from app.core.ingestion import chunk_document, parse_txt
from app.core.index_versioning import (current_version, index_is_ready,
                                       list_versions, resolve_index_dir, rollback)
from app.api.user_routes import require_admin
from app.infrastructure.rate_limit import check_rate_limit
from app.knowledge.validation import (DOC_TEMPLATE, REQUIRED_SECTIONS,
                                      SECTION_WHITELIST,
                                      analyze_doc_completeness,
                                      sanitize_document_name,
                                      validate_doc_content,
                                      validate_knowledge_document)


def _admin_rate_limit(request: Request, user: dict = Depends(require_admin)):
    """管理接口按管理员身份限流（P1-07）。"""
    allowed, retry = check_rate_limit(f"admin:{user['id']}", 120)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="管理接口请求过于频繁，请稍后再试",
            headers={"Retry-After": str(max(1, retry))},
        )


router = APIRouter(prefix="/api/admin", tags=["admin"],
                   dependencies=[Depends(_admin_rate_limit)])


def _sanitize_name(name: str) -> str:
    return sanitize_document_name(name)


def _txt_path(name: str) -> Path:
    return TEXT_DIR / f"{name}.txt"


def _atomic_write(path: Path, content: str) -> None:
    """先写临时文件再原子替换，避免写入中途失败破坏已有文档。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


class DocumentUpsert(BaseModel):
    name: str
    content: str


class DocumentOrganize(BaseModel):
    raw_text: str


class BatchItem(BaseModel):
    name: str
    content: str


class BatchImportReq(BaseModel):
    items: List[BatchItem]


class CustomModelPayload(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model: str
    protocol: str = "auto"
    api_version: str = ""
    provider: str = "custom"
    timeout: int = 45
    activate: bool = True


class CustomModelTestPayload(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model_id: str = ""
    protocol: str = "auto"
    model: str = ""
    api_version: str = ""


# ---------------------------------------------------------------
# 文档管理
# ---------------------------------------------------------------
@router.get("/documents")
async def documents(user: dict = Depends(require_admin)):
    items = []
    for p in sorted(TEXT_DIR.glob("*.txt")):
        st = p.stat()
        name = p.stem
        try:
            n_chunks = len(chunk_document(name, parse_txt(p)))
        except Exception:  # noqa: BLE001
            n_chunks = 0
        items.append({"name": name, "size": st.st_size,
                      "chunks": n_chunks, "updated_at": st.st_mtime})
    return {"documents": items, "total": len(items)}


@router.post("/documents")
async def upsert_document(req: DocumentUpsert, user: dict = Depends(require_admin)):
    name = _sanitize_name(req.name)
    if not name:
        return JSONResponse(status_code=400, content={
            "detail": "药品名不合法（1-64 位，仅中英文/数字/下划线/连字符）"})
    content = req.content or ""
    report = validate_knowledge_document(name, content)
    if not report["valid"]:
        return JSONResponse(status_code=400,
                            content={"detail": "；".join(report["errors"])})
    path = _txt_path(name)
    existed = path.exists()
    await run_in_threadpool(_atomic_write, path, content)
    audit_core.record("upsert_document", f"{'更新' if existed else '新增'}文档 {name}",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "name": name, "existed": existed,
            "warnings": report["warnings"],
            "hint": "索引尚未重建，请前往「索引管理」执行重建"}


@router.get("/documents/template")
async def document_template(user: dict = Depends(require_admin)):
    """标准模板元信息：前端「载入模板」按钮数据源，保证前后端约定单一来源。"""
    return {"template": DOC_TEMPLATE,
            "required": list(REQUIRED_SECTIONS),
            "allowed": sorted(SECTION_WHITELIST),
            "ddi_format": "药品名（风险：高/中/低）：描述，多条用「。；」分隔"}


@router.post("/documents/organize")
async def organize_document(req: DocumentOrganize, user: dict = Depends(require_admin)):
    """AI 智能整理：用 LLM 把说明书原文整理为标准模板文本。只返回整理结果，不落库。"""
    from app.config import ONLINE_MODE
    if not ONLINE_MODE:
        return JSONResponse(status_code=400,
                            content={"detail": "当前为离线模式，需配置 LLM_API_KEY 才可使用 AI 整理"})
    raw = (req.raw_text or "").strip()
    if not raw:
        return JSONResponse(status_code=400, content={"detail": "原文为空，请粘贴说明书文本"})
    from app.core.document_organizer import organize_to_template
    try:
        organized = await run_in_threadpool(organize_to_template, raw)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=400, content={"detail": f"AI 整理失败：{exc}"})
    return {"organized": organized}


@router.post("/documents/analyze")
async def analyze_document(req: DocumentOrganize, user: dict = Depends(require_admin)):
    """章节完整性分析：返回标准章节中缺失的必填/可选章节，供前端实时提醒。纯规则、不耗 LLM。"""
    return analyze_doc_completeness(req.raw_text or "")


@router.post("/documents/batch-import")
async def batch_import_documents(req: BatchImportReq, user: dict = Depends(require_admin)):
    """批量导入多份药品文档（P2-07）：统一校验、统一报告；存在失败时 ok=False，
    不把部分失败的数据误认为完整发布。"""
    results: list = [None] * len(req.items)
    seen: set = set()
    valid = []  # (index, name, content, report)
    for i, it in enumerate(req.items):
        name = _sanitize_name(it.name)
        if not name:
            results[i] = {"name": it.name, "ok": False,
                          "error": "药品名不合法，请重命名"}
            continue
        if name in seen:
            results[i] = {"name": name, "ok": False,
                          "error": "清单内重名，请修改其中一个名称"}
            continue
        content = (it.content or "").strip()
        report = validate_knowledge_document(name, content)
        if not report["valid"]:
            comp = report["completeness"]
            results[i] = {
                "name": name, "ok": False,
                "error": "；".join(report["errors"]),
                "missing_required": comp["missing_required"],
                "missing_optional": comp["missing_optional"],
            }
            continue
        seen.add(name)
        valid.append((i, name, content, report))
    imported = 0
    for i, name, content, report in valid:
        path = _txt_path(name)
        existed = path.exists()
        await run_in_threadpool(_atomic_write, path, content)
        audit_core.record("batch_import", f"批量导入药品 {name}",
                          user_id=str(user["id"]), username=user["username"])
        imported += 1
        results[i] = {"name": name, "ok": True, "existed": existed,
                      "missing_optional": report["completeness"]["missing_optional"],
                      "warnings": report["warnings"]}
    failed = len(req.items) - imported
    if imported:
        audit_core.record("batch_import", f"批量导入完成：成功 {imported} 份，失败 {failed} 份",
                          user_id=str(user["id"]), username=user["username"])
    return {"ok": failed == 0, "imported": imported, "failed": failed,
            "results": results}


@router.get("/documents/{name}")
async def document_preview(name: str, user: dict = Depends(require_admin)):
    sname = _sanitize_name(name)
    path = _txt_path(sname)
    if not sname or not path.exists():
        return JSONResponse(status_code=404, content={"detail": "文档不存在"})
    sections = parse_txt(path)
    n_chunks = len(chunk_document(sname, sections))
    return {"name": sname, "chunk_count": n_chunks,
            "sections": [{"section": s, "text": t} for s, t in sections]}


@router.delete("/documents/{name}")
async def delete_document(name: str, user: dict = Depends(require_admin)):
    sname = _sanitize_name(name)
    path = _txt_path(sname)
    if not sname or not path.exists():
        return JSONResponse(status_code=404, content={"detail": "文档不存在"})
    path.unlink()
    audit_core.record("delete_document", f"删除文档 {sname}",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "name": sname,
            "hint": "索引尚未重建，请前往「索引管理」执行重建"}


# ---------------------------------------------------------------
# 索引版本治理
# ---------------------------------------------------------------
@router.get("/index")
async def index_state(user: dict = Depends(require_admin)):
    return {"ready": index_is_ready(), "current": current_version(),
            "versions": list_versions(), "dir": str(resolve_index_dir())}


@router.post("/index/rebuild")
async def rebuild_index(user: dict = Depends(require_admin)):
    from app.core.retrieval import build_index, reset_knowledge_base
    try:
        n_chunks = await run_in_threadpool(build_index, True)
    except RuntimeError as exc:
        return JSONResponse(status_code=400, content={"detail": f"重建失败：{exc}"})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(status_code=500, content={"detail": f"重建失败：{exc}"})
    reset_knowledge_base()
    audit_core.record("rebuild_index", f"重建索引，{n_chunks} 个分块",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "chunk_count": n_chunks}


@router.post("/index/rollback")
async def rollback_index(user: dict = Depends(require_admin)):
    from app.core.retrieval import reset_knowledge_base
    target = rollback()
    if not target:
        return JSONResponse(status_code=400, content={"detail": "无历史版本可回滚"})
    reset_knowledge_base()
    audit_core.record("rollback_index", f"索引回滚到 {target}",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "current": target}


# ---------------------------------------------------------------
# 反馈闭环：争议问题审核 + 纠错知识回流
# ---------------------------------------------------------------
class ReviewResolve(BaseModel):
    status: str  # resolved | ignored
    note: str = ""
    drug: str = ""      # 回流：目标药品名（可选，仅 resolved 生效）
    content: str = ""   # 回流：纠错补充的知识内容（可选）


def _append_knowledge(drug: str, content: str, reviewed_by: str = "") -> bool:
    """把管理员纠错后的知识以【人工审核补充】章节追加到药品文档。

    幂等：同一内容块已存在时不再重复追加；写入使用临时文件 + 原子替换。
    """
    name = _sanitize_name(drug)
    content = (content or "").strip()[:50000]
    if not name or not content:
        return False
    path = _txt_path(name)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    block = f"\n【人工审核补充】\n{content}\n"
    if block in text:
        audit_core.record("knowledge_reflow_skipped",
                          f"纠错知识已存在，跳过重复回流 {name}", username=reviewed_by)
        return True
    _atomic_write(path, text + block)
    audit_core.record("knowledge_reflow", f"纠错知识回流到 {name}", username=reviewed_by)
    return True


@router.get("/reviews")
async def reviews(status: str = "", user: dict = Depends(require_admin)):
    return {"reviews": review_core.list_reviews(status),
            "summary": review_core.summary()}


@router.post("/reviews/{review_id}/resolve")
async def resolve_review(review_id: int, req: ReviewResolve,
                         user: dict = Depends(require_admin)):
    if req.status not in ("resolved", "ignored"):
        return JSONResponse(status_code=400,
                            content={"detail": "status 只能是 resolved 或 ignored"})
    ok = review_core.resolve(review_id, req.status, req.note, user["username"])
    if not ok:
        return JSONResponse(status_code=404, content={"detail": "审核项不存在或状态不允许"})
    reflowed = False
    already_applied = False
    hint = ""
    if req.status == "resolved" and (req.drug or "").strip() and (req.content or "").strip():
        can_apply, already_applied = review_core.claim_reflow(review_id)
        if already_applied:
            reflowed = True
            hint = "该审核项已完成回流（幂等，未重复写入知识文件）"
        elif can_apply:
            try:
                reflowed = _append_knowledge(req.drug, req.content, user["username"])
                if reflowed:
                    review_core.mark_reflow_applied(review_id)
                    hint = "已回流知识，请前往「索引管理」重建"
                else:
                    review_core.release_reflow(review_id)
            except Exception:
                review_core.release_reflow(review_id)
                raise
    audit_core.record("review", f"审核 {review_id} -> {req.status}" +
                      ("（幂等重复回流）" if already_applied else ""),
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "reflowed": reflowed,
            "already_applied": already_applied, "hint": hint}


# ---------------------------------------------------------------
# 自定义模型（OpenAI 兼容接口）
# ---------------------------------------------------------------
@router.get("/models")
async def list_custom_models(user: dict = Depends(require_admin)):
    """本地模型列表：API Key 只返回末四位提示，不回传明文。"""
    return custom_models_core.list_models()


@router.post("/models/test")
async def test_custom_model(req: CustomModelTestPayload,
                            user: dict = Depends(require_admin)):
    """测试 OpenAI 兼容接口并拉取 /models；只读，不落盘。"""
    try:
        return await run_in_threadpool(
            custom_models_core.test_connection, req.base_url, req.api_key, req.model_id,
            req.protocol, req.model, req.api_version)
    except custom_models_core.ModelError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})


@router.post("/models")
async def create_custom_model(req: CustomModelPayload,
                              user: dict = Depends(require_admin)):
    try:
        result = await run_in_threadpool(
            custom_models_core.add_model, req.base_url, req.api_key, req.model,
            req.protocol, req.api_version, req.provider, req.timeout, req.activate)
    except custom_models_core.ModelError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})
    audit_core.record("custom_model", f"新增模型 {req.model}",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "model": result}


@router.put("/models/{model_id}")
async def update_custom_model(model_id: str, req: CustomModelPayload,
                              user: dict = Depends(require_admin)):
    try:
        result = await run_in_threadpool(
            custom_models_core.update_model, model_id, req.base_url,
            req.api_key, req.model, req.protocol, req.api_version, req.timeout)
    except custom_models_core.ModelError as exc:
        return JSONResponse(status_code=400, content={"detail": str(exc)})
    audit_core.record("custom_model", f"更新模型 {req.model}",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "model": result}


@router.delete("/models/{model_id}")
async def remove_custom_model(model_id: str, user: dict = Depends(require_admin)):
    try:
        result = await run_in_threadpool(custom_models_core.delete_model, model_id)
    except custom_models_core.ModelError as exc:
        return JSONResponse(status_code=404, content={"detail": str(exc)})
    audit_core.record("custom_model", f"删除模型 {model_id}",
                      user_id=str(user["id"]), username=user["username"])
    return result


@router.post("/models/{model_id}/activate")
async def activate_custom_model(model_id: str, user: dict = Depends(require_admin)):
    try:
        result = await run_in_threadpool(custom_models_core.activate_model, model_id)
    except custom_models_core.ModelError as exc:
        return JSONResponse(status_code=404, content={"detail": str(exc)})
    audit_core.record("custom_model", f"切换当前模型 {model_id}",
                      user_id=str(user["id"]), username=user["username"])
    return result