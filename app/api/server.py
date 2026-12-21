"""FastAPI 后端：SSE 流式问答 + Swagger 文档 + 反馈接口。

启动：uvicorn app.api.server:app --host 0.0.0.0 --port 8000
文档：http://localhost:8000/docs
"""
from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from http.cookies import SimpleCookie
from typing import List, Literal, Optional

from fastapi import Depends, FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from app.config import (BASE_DIR, CORS_ORIGINS, HISTORY_TURNS,
                        MAX_HISTORY_MESSAGE_LENGTH, MAX_HISTORY_MESSAGES,
                        MAX_QUESTION_CHARS, TEXT_DIR)
from app import __version__
from app.api.admin_routes import router as admin_router
from app.api.evidence_routes import router as evidence_router
from app.api.knowledge_routes import router as knowledge_router
from app.api.product_routes import router as product_router
from app.api.reasoning import router as reasoning_router
from app.api.user_routes import get_optional_user, router as user_router
from app.core import audit as audit_core
from app.core.chat_attachments import (AttachmentError,
                                       format_attachment_context,
                                       parse_attachments)
from app.core.chat_history import (append, create_conversation,
                                   delete_conversation, get_conversation_owner,
                                   get_messages, list_conversations)
from app.core.dual_form import render_dual_form
from app.core.feedback import record_feedback, summary as feedback_summary
from app.core.guardrails import check_emergency
from app.core.identity import (ANONYMOUS_COOKIE, ANONYMOUS_COOKIE_MAX_AGE,
                               identity_of as _identity_of,
                               resolve_anonymous_id)
from app.core.interaction_db import get_interaction_db
from app.core.logging_setup import get_logger, setup_logging
from app.core.reasoning.repository import ReasoningRepository
from app.core.service import _events_to_result, answer_stream
from app.infrastructure.rate_limit import (check_rate_limit, chat_limit,
                                           feedback_limit)
from app.medical import emergency_guard
from app.medical.orchestrator import process_question as orchestrate_question

logger = get_logger("med_safety.api")
_FRONTEND_DIST = BASE_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """启动检查（P1-08）：只检查配置/数据/索引，绝不自动生成或覆盖知识库。"""
    setup_logging()
    logger.info("医疗安全问答系统 API 启动中...")

    # 增量业务库迁移只建表，不写入知识库/演示数据；失败则拒绝启动。
    try:
        from app.db.migrate import migrate
        applied = migrate()
        if applied:
            logger.info("业务库已应用迁移: %s", ", ".join(applied))
    except Exception as exc:  # noqa: BLE001
        logger.error("业务库迁移失败: %s", exc)
        raise

    # 管理员不再自动创建：只检查是否已通过独立命令初始化
    try:
        from app.core import auth as auth_core
        if auth_core.has_admin():
            logger.info("管理员账号已初始化")
        else:
            logger.warning(
                "管理员尚未初始化：管理后台不可登录。"
                "请设置 ADMIN_BOOTSTRAP_ALLOWED=true 后运行 "
                "python -m app.cli.bootstrap_admin（初始化后立即关闭该开关）")
    except Exception as exc:  # noqa: BLE001
        logger.error("管理员状态检查失败: %s", exc)

    from app.core.index_versioning import index_is_ready
    if not TEXT_DIR.exists() or not list(TEXT_DIR.glob("*.txt")):
        logger.error("知识文档缺失（%s 为空）：请先运行 python -m app.cli.init_demo_data "
                     "或 python -m app.cli.import_knowledge 导入正式知识", TEXT_DIR)
        raise RuntimeError("知识文档未就绪，拒绝启动并自动生成演示数据")
    if not index_is_ready():
        logger.error("向量索引缺失：服务启动不自动构建/覆盖索引。请先运行 "
                     "python -m app.cli.init_demo_data 或在管理后台显式重建索引")
        raise RuntimeError("向量索引未就绪，请先初始化知识库索引")
    demo_marker = BASE_DIR / "data" / "DEMO_DATA.json"
    if demo_marker.exists():
        logger.warning("当前知识库为演示数据（%s），不得作为正式临床知识库发布",
                       demo_marker)
    # 证据级引用：启动时幂等同步原文定位库（文件未变化会跳过；失败不阻断问答）
    try:
        from app.evidence.store import sync_documents
        summary = sync_documents()
        logger.info("证据定位库就绪: %s", summary)
    except Exception as exc:  # noqa: BLE001
        logger.error("证据定位库同步失败（引用定位降级为不可用）: %s", exc)
    # 产品库文档目录：写入 TXT/PDF 分块的稳定 ID、页码与偏移（失败不阻断问答）
    try:
        from app.services.knowledge_service import sync_knowledge_catalog
        catalog = sync_knowledge_catalog()
        logger.info("知识中心文档目录就绪: %s", catalog)
    except Exception as exc:  # noqa: BLE001
        logger.error("知识中心文档目录同步失败（文档列表降级为不可用）: %s", exc)
    yield


app = FastAPI(
    title="医疗安全问答系统 API",
    description=(
        "基于 RAG + Agent 架构的用药安全问答系统。\n\n"
        "安全护栏：检测到急症关键词（胸痛/昏迷/自杀等）时直接返回「拨打 120」固定提示。\n"
        "相互作用查询：识别「A 和 B 能一起吃吗」类问题，由 ReAct Agent 查询结构化 CSV 风险数据。\n"
        "每条回答自动附带免责声明。\n\n"
        "流式接口：POST /api/chat，stream=true 时以 SSE（text/event-stream）返回。"
    ),
    version=__version__,
    lifespan=lifespan,
)

app.include_router(user_router)
app.include_router(admin_router)
app.include_router(reasoning_router)
app.include_router(evidence_router)
app.include_router(product_router)
app.include_router(knowledge_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,  # 白名单，禁止通配符（可通过 CORS_ORIGINS 配置）
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnonymousIdentityMiddleware:
    """P1-06：游客匿名身份持久化到 HttpOnly Cookie（兼容旧 X-Anon-Id 头）。

    使用纯 ASGI 中间件而不是 BaseHTTPMiddleware：后者会在流式响应与
    同步阻塞调用之间缓存 SSE 分块，导致推理过程无法实时推送到前端。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        cookie_value = request.cookies.get(ANONYMOUS_COOKIE, "")
        header_value = request.headers.get("X-Anon-Id", "")
        anon, should_set = resolve_anonymous_id(cookie_value, header_value)
        scope.setdefault("state", {})["anonymous_id"] = anon

        if should_set or cookie_value != anon:
            secure = (
                scope.get("scheme") == "https"
                or request.headers.get("x-forwarded-proto", "").lower() == "https"
            )
            cookie = SimpleCookie()
            cookie[ANONYMOUS_COOKIE] = anon
            morsel = cookie[ANONYMOUS_COOKIE]
            morsel["httponly"] = True
            morsel["samesite"] = "lax"
            morsel["path"] = "/"
            morsel["max-age"] = str(ANONYMOUS_COOKIE_MAX_AGE)
            if secure:
                morsel["secure"] = True
            cookie_header = morsel.OutputString().encode("latin-1")

            async def send_with_cookie(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers", []))
                    headers.append((b"set-cookie", cookie_header))
                    message = {**message, "headers": headers}
                await send(message)

            await self.app(scope, receive, send_with_cookie)
            return
        await self.app(scope, receive, send)


app.add_middleware(AnonymousIdentityMiddleware)


def _request_anon_id(request: Request, x_anon_id: str = "") -> str:
    return getattr(request.state, "anonymous_id", "") or (x_anon_id or "")


def _client_ip(request: Request) -> str:
    return (request.client.host if request.client else "unknown") or "unknown"


def _rate_limited(retry_after: int) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": "请求过于频繁，请稍后再试"},
        headers={"Retry-After": str(max(1, retry_after))},
    )


# ---------------------------------------------------------------
# 请求模型
# ---------------------------------------------------------------
class ChatRequest(BaseModel):
    question: str = Field(default="", max_length=MAX_QUESTION_CHARS)
    history: List[dict] = Field(default_factory=list)
    stream: bool = True
    session_id: str = ""  # 显式会话 ID；缺省时不落盘历史
    model_id: str = Field(default="", max_length=64)  # 问答页模型选择框选中的自定义模型 id
    mode: Literal["quick", "professional"] = "quick"  # 执行模式，不影响安全护栏


class FeedbackRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    answer: str = ""
    rating: Literal[1, -1]  # 只允许点赞 / 点踩
    session_id: str = ""


class RenderRequest(BaseModel):
    """F6 双形态渲染请求。

    只传已有答案与引用，服务端做纯渲染层变换：
    不检索、不调模型，因此切换形态零延迟零成本（需求 5.2F6 要求）。
    """
    answer: str
    sources: Optional[List[dict]] = None
    risk_level: str = ""


# ---------------------------------------------------------------
# 会话 ID：显式传参（前端从 localStorage 生成稳定 ID，刷新不变）
# 为空时不落盘历史，仅用请求自带的 history（兼容无会话的 curl 调用）
# ---------------------------------------------------------------
_SID_RE = re.compile(r"^[A-Za-z0-9_]{4,64}$")


def _valid_sid(sid: str) -> str:
    # 前端 localStorage 生成形如 s_xxxxx（字母+数字+下划线），仅放行安全字符
    return sid if sid and _SID_RE.match(sid) else ""


# ---------------------------------------------------------------
# 访问者身份
# ---------------------------------------------------------------
# 普通用户免登录，因此需要一个浏览器侧的稳定标识来隔离会话。
# 前端首次访问时生成 UUID 存 localStorage，之后每次请求通过 X-Anon-Id 带上。
# 身份解析逻辑与推理历史查询接口共用（见 app/core/identity.py）。
# ---------------------------------------------------------------
# SSE 工具
# ---------------------------------------------------------------
_DEFAULT_ATTACHMENT_QUESTION = "请分析我上传的资料。"
_HISTORY_ATTACHMENT_MARKER = "\n【附件】"


def _stored_user_content(question: str, filenames: List[str]) -> str:
    """历史消息只记录附件名称（不保存附件正文/原文件）。"""
    names = [n for n in (filenames or []) if n]
    if not names:
        return question
    return f"{question}{_HISTORY_ATTACHMENT_MARKER}{'、'.join(names)}"


def _sanitize_client_history(raw) -> List[dict]:
    """P2-05：无会话 ID 时只接受客户端 user 历史，拒绝伪造的 assistant 历史。"""
    cleaned: List[dict] = []
    if not isinstance(raw, list):
        return cleaned
    for item in raw:
        if not isinstance(item, dict) or item.get("role") != "user":
            continue
        content = str(item.get("content", ""))[:MAX_HISTORY_MESSAGE_LENGTH]
        if content.strip():
            cleaned.append({"role": "user", "content": content})
    return cleaned[-MAX_HISTORY_MESSAGES:]


def _answer_metadata(ev: dict) -> dict:
    """从 sources / done 事件提取需要随助手消息持久化的证据引用信息。"""
    meta: dict = {}
    if ev.get("sources"):
        meta["sources"] = ev.get("sources")
    if ev.get("citation") is not None:
        meta["citation"] = ev.get("citation")
    if ev.get("citations"):
        meta["citations"] = ev.get("citations")
    return meta


def _sse(question: str, history: List[dict], sid: str = "",
         attachment_context: str = "", owner: str = "", model_id: str = "",
         mode: str = "quick"):
    async def gen():
        text = ""
        done_message_id = ""
        assistant_meta: dict = {}
        async for ev in answer_stream(
                question, history, conversation_id=sid,
                attachment_context=attachment_context,
                model_id=model_id, mode=mode):
            etype = ev.get("type")
            if etype == "emergency":
                # 护栏回复不是 token 流，必须单独取，否则急症回答不落盘
                text = ev.get("content", "")
            elif etype == "token":
                text += ev.get("content", "")
            elif etype == "done":
                done_message_id = str(ev.get("message_id") or "")
                if not text:
                    # 仅 token 全空时兜底（如流式途中报错）：避免用错误文案覆盖已有片段
                    text = ev.get("answer", "")
                # 以 done 事件的最终引用信息为准（错误/护栏路径 sources 为空）
                meta = _answer_metadata(ev)
                if meta:
                    assistant_meta = meta
                elif ev.get("path") in ("error", "guardrail"):
                    assistant_meta = {}
            elif etype == "sources":
                meta = _answer_metadata(ev)
                if meta:
                    assistant_meta = meta
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        # 流式结束后落盘助手回复，并绑定推理轨迹使用的 message_id
        if sid and text:
            kwargs = {}
            if done_message_id:
                kwargs["message_id"] = done_message_id
            if owner:
                kwargs["owner"] = owner
            if assistant_meta:
                kwargs["metadata"] = assistant_meta
            append(sid, "assistant", text, **kwargs)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------
# 路由
# ---------------------------------------------------------------
@app.get("/")
async def root():
    index_file = _FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"service": "医疗安全问答系统", "docs": "/docs", "health": "/api/health"}


@app.get("/api/health")
async def health():
    from app.core.retrieval import get_knowledge_base
    try:
        count = get_knowledge_base().count()
        return {"status": "ok", "vector_docs": count}
    except Exception as exc:
        return JSONResponse(status_code=503,
                            content={"status": "error", "detail": str(exc)})


@app.post("/api/chat")
async def chat(request: Request,
               user: Optional[dict] = Depends(get_optional_user),
               x_anon_id: str = Header(default="")):
    """问答接口：兼容 JSON 与 multipart/form-data（可携带当前对话临时附件）。

    - JSON：{"question", "history", "stream", "session_id"}（原有客户端/评测脚本不变）
    - multipart：同名字段 + 多个 ``files``（PDF/DOCX/TXT/JPG/PNG，
      最多 5 个、单文件 ≤ 10MB、总计 ≤ 30MB，仅注入本次问题上下文，不入知识库）

    会话历史以 SQLite 为准：请求前落盘用户问题，从库中取最近 N 轮上下文，
    回答完成后落盘助手回复；前端传入稳定的 session_id（localStorage 生成）即可跨刷新恢复。
    附件正文不落盘，历史只保留用户问题与附件名称。

    归属校验：会话必须属于当前访问者的身份标识，否则 403。
    身份标识 = 管理员登录则为 user_id，否则为浏览器匿名 id（``X-Anon-Id``）。
    匿名 id 让每个浏览器拥有独立会话空间——**普通用户之间互不可见**。
    """
    # 0. 身份与限流（在解析表单/附件前执行，避免被刷请求消耗资源）
    uid = _identity_of(user, _request_anon_id(request, x_anon_id))
    rate_key = uid or f"ip:{_client_ip(request)}"
    allowed, retry = check_rate_limit(f"chat:{rate_key}", chat_limit())
    if not allowed:
        return _rate_limited(retry)

    # 1. 读取请求参数（multipart 仅取字段与 UploadFile，暂不解析文件内容）
    content_type = request.headers.get("content-type", "")
    uploaded_files = []
    if "multipart/form-data" in content_type:
        try:
            form = await request.form()
        except Exception as exc:  # noqa: BLE001
            return JSONResponse(status_code=400,
                                content={"detail": f"表单解析失败：{exc}"})
        question = str(form.get("question", "") or "").strip()
        session_id = str(form.get("session_id", "") or "")
        stream = str(form.get("stream", "true")).lower() in ("true", "1", "yes")
        model_id = str(form.get("model_id", "") or "").strip()[:64]
        mode = str(form.get("mode", "quick") or "quick").strip()
        try:
            history = json.loads(str(form.get("history", "[]") or "[]"))
        except json.JSONDecodeError:
            return JSONResponse(status_code=400,
                                content={"detail": "history 格式错误"})
        if not isinstance(history, list) or not all(
                isinstance(item, dict) for item in history):
            return JSONResponse(status_code=400,
                                content={"detail": "history 格式错误"})
        uploaded_files = [item for item in form.getlist("files")
                          if hasattr(item, "read")]
    else:
        try:
            payload = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse(status_code=400,
                                content={"detail": "请求体格式错误"})
        try:
            req = ChatRequest(**payload)
        except ValidationError as exc:
            msg = exc.errors()[0].get("msg", "") if exc.errors() else ""
            return JSONResponse(status_code=400,
                                content={"detail": f"请求参数错误：{msg}"})
        question = req.question.strip()
        session_id = req.session_id
        stream = req.stream
        history = req.history
        model_id = req.model_id.strip()
        mode = req.mode

    if mode not in ("quick", "professional"):
        return JSONResponse(status_code=400,
                            content={"detail": "不支持的问答模式"})

    # 2. 校验问题：只上传附件不写文字时使用默认提问
    if not question and not uploaded_files:
        return JSONResponse(status_code=400,
                            content={"detail": "question 不能为空"})
    display_question = question or _DEFAULT_ATTACHMENT_QUESTION
    if len(display_question) > MAX_QUESTION_CHARS:
        return JSONResponse(status_code=400, content={
            "detail": f"question 长度不能超过 {MAX_QUESTION_CHARS} 字符"})
    attachment_names = [
        str(getattr(f, "filename", "") or "").strip()
        for f in uploaded_files
        if getattr(f, "filename", "")
    ]

    # 3. 校验会话归属；有会话 ID 时历史以服务端数据库为准，
    #    无会话 ID 时只接受客户端 user 历史（拒绝伪造的 assistant 历史）
    sid = _valid_sid(session_id)
    if sid:
        owner = get_conversation_owner(sid)
        # ★必须显式挡掉「双方都无归属」★
        # Python 里 None != None 为 False，若只写 owner != uid，
        # 任何无标识请求都能读/写任何无归属会话（等于没做隔离）。
        if uid is None or owner is None or owner != uid:
            return JSONResponse(status_code=403,
                                content={"detail": "无权访问该会话"})
        history = get_messages(sid, turns=HISTORY_TURNS)
    else:
        history = _sanitize_client_history(history)

    # 3.5 校验问答页模型选择：指定了 model_id 必须对应已添加的自定义模型
    selected_model_id = ""
    if model_id:
        from app.core import custom_models
        if custom_models.get_model(model_id) is None:
            return JSONResponse(status_code=400,
                                content={"detail": "所选模型不存在或已被删除"})
        selected_model_id = model_id

    # 4. 急症问题跳过附件解析：直接由服务层急症护栏拦截，不浪费 OCR/解析资源
    attachment_context = ""
    if uploaded_files and not check_emergency(display_question):
        try:
            parsed = await parse_attachments(uploaded_files)
        except AttachmentError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except Exception as exc:  # noqa: BLE001
            logger.exception("附件解析异常")
            return JSONResponse(status_code=400,
                                content={"detail": f"附件解析失败：{exc}"})
        attachment_context = format_attachment_context(parsed)
        logger.info("附件解析完成: %s", [
            {"name": p.filename, "status": p.status, "chars": len(p.text)}
            for p in parsed
        ])
    elif uploaded_files:
        logger.info("急症问题携带附件，跳过附件解析: %s", display_question[:60])

    # 5. 落盘用户问题（附件只记录名称，不保存正文/原文件）并调用问答服务
    if sid:
        append(sid, "user",
               _stored_user_content(display_question, attachment_names),
               owner=uid)

    if user:
        audit_core.record("chat", display_question[:200],
                          user_id=str(user["id"]), username=user["username"])

    if stream:
        return _sse(display_question, history, sid,
                    attachment_context=attachment_context, owner=uid or "",
                    model_id=selected_model_id, mode=mode)

    events = []
    async for ev in answer_stream(display_question, history,
                                  conversation_id=sid,
                                  attachment_context=attachment_context,
                                  model_id=selected_model_id, mode=mode):
        events.append(ev)
    answer = _events_to_result(events)
    if sid and isinstance(answer, dict):
        text = answer.get("answer") or "".join(
            ev.get("content", "") for ev in events if ev.get("type") == "token")
        done_ev = next((e for e in events if e.get("type") == "done"), {})
        done_mid = str(done_ev.get("message_id") or "")
        if text:
            kwargs = {}
            if done_mid:
                kwargs["message_id"] = done_mid
            if uid:
                kwargs["owner"] = uid
            meta = _answer_metadata(done_ev)
            if not meta:
                src_ev = next(
                    (e for e in events if e.get("type") == "sources"), {})
                meta = _answer_metadata(src_ev)
            if meta:
                kwargs["metadata"] = meta
            append(sid, "assistant", text, **kwargs)
    return answer


@app.get("/api/conversations")
async def conversations(request: Request,
                        user: Optional[dict] = Depends(get_optional_user),
                        x_anon_id: str = Header(default="")):
    """会话列表：仅返回当前访问者自己的会话（匿名身份由 HttpOnly Cookie 维护）。"""
    uid = _identity_of(user, _request_anon_id(request, x_anon_id))
    if uid is None:
        return {"conversations": []}
    return {"conversations": list_conversations(uid)}


@app.post("/api/conversations")
async def new_conversation(request: Request,
                           user: Optional[dict] = Depends(get_optional_user),
                           x_anon_id: str = Header(default="")):
    """新建会话（归属当前访问者），返回会话 ID。"""
    uid = _identity_of(user, _request_anon_id(request, x_anon_id))
    return {"session_id": create_conversation(uid)}


@app.delete("/api/conversations/{session_id}")
async def remove_conversation(session_id: str, request: Request,
                              user: Optional[dict] = Depends(get_optional_user),
                              x_anon_id: str = Header(default="")):
    """删除指定会话；仅归属匹配时删除（越权返回 404）。"""
    uid = _identity_of(user, _request_anon_id(request, x_anon_id))
    ok = delete_conversation(session_id, uid)
    if not ok:
        return JSONResponse(status_code=404,
                            content={"detail": "会话不存在或无权删除"})
    # 级联清理该会话的推理轨迹/事件/证据/急症状态（失败不影响删除结果，只记日志）
    try:
        ReasoningRepository().delete_by_conversation(session_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("删除会话推理记录失败: %s", exc)
    try:
        emergency_guard.clear(session_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("清除会话急症状态失败: %s", exc)
    return {"ok": True}


@app.get("/api/history")
async def history(request: Request, session_id: str = "", limit: int = 0,
                  user: Optional[dict] = Depends(get_optional_user),
                  x_anon_id: str = Header(default="")):
    """返回指定会话全部消息（供界面恢复；limit>0 时仅取最近 limit 轮）。
    仅允许读取归属本人的会话。"""
    sid = _valid_sid(session_id)
    if not sid:
        return {"session_id": "", "history": []}
    uid = _identity_of(user, _request_anon_id(request, x_anon_id))
    owner = get_conversation_owner(sid)
    # 同上：None != None 为 False，必须显式挡掉「双方都无归属」
    if uid is None or owner is None or owner != uid:
        return JSONResponse(status_code=403,
                            content={"detail": "无权访问该会话"})
    turns = min(limit, MAX_HISTORY_MESSAGES) if limit > 0 else None
    return {"session_id": sid,
            "history": get_messages(sid, turns, with_ids=True, with_meta=True)}


@app.post("/api/render")
async def render(req: RenderRequest):
    """F6 双形态渲染：把一段答案渲染为专业 / 通俗两种形态。

    ★ 只做渲染层变换，不触发检索、不调用模型 ★
    需求原文：切换开关置于答案卡右上角，切换不触发重新检索，仅改变渲染层。
    因此本接口是纯函数式的——相同入参必然得到相同输出，
    切换形态既不产生 LLM 费用也不增加延迟，且两形态来自同一份证据。
    """
    return render_dual_form(req.answer, req.sources or [], req.risk_level or "")


@app.post("/api/feedback")
async def feedback(req: FeedbackRequest, request: Request,
                   user: Optional[dict] = Depends(get_optional_user),
                   x_anon_id: str = Header(default="")):
    """记录用户点赞/点踩反馈到本地 JSON Lines 文件。"""
    identity = _identity_of(user, _request_anon_id(request, x_anon_id))
    allowed, retry = check_rate_limit(
        f"feedback:{identity or 'ip:' + _client_ip(request)}", feedback_limit())
    if not allowed:
        return _rate_limited(retry)
    uid = str(user["id"]) if user else None
    item = record_feedback(req.question, req.answer, req.rating,
                           session_id=req.session_id, source="web",
                           user_id=uid or "")
    # 点踩自动进入争议审核队列，供管理员复核并回流知识库
    if req.rating < 0:
        from app.core import review as review_core
        review_core.enqueue(req.question, req.answer,
                            session_id=req.session_id, user_id=uid or "")
    return {"ok": True, "record": item}


@app.get("/api/stats")
async def stats():
    """系统统计：文档数、反馈汇总、待审核争议数、模式。"""
    from app.config import ONLINE_MODE
    from app.core import review as review_core
    from app.core.retrieval import get_knowledge_base
    try:
        doc_count = get_knowledge_base().count()
    except Exception:
        doc_count = 0
    return {
        "vector_docs": doc_count,
        "interaction_pairs": len(get_interaction_db().rows),
        "feedback": feedback_summary(),
        "review": review_core.summary(),
        "mode": "online" if ONLINE_MODE else "offline",
    }


@app.get("/api/models")
async def available_chat_models():
    """问答页模型选择框的可选项：只暴露模型名等公开信息，不含接口地址/密钥。"""
    from app.core import custom_models

    listed = custom_models.list_models()
    return {
        "models": [
            {
                "id": m.get("id", ""),
                "model": m.get("model", ""),
                "protocol": m.get("protocol", "auto"),
                "active": bool(m.get("active")),
            }
            for m in listed.get("models", [])
            if m.get("id") and m.get("model")
        ],
        "active_id": listed.get("active_id"),
    }


@app.get("/api/drugs")
async def drugs(q: str = ""):
    """药品名列表（支持前缀过滤），供前端展示与交互查询使用。"""
    names = get_interaction_db().all_names()
    if q:
        names = [n for n in names if q in n]
    return {"drugs": names[:200], "total": len(names)}


# 非流式问答入口（P1-02）：与 /api/chat 共用同一医疗安全编排，不再直连 RetrievalQA
@app.get("/api/qa")
async def qa_retrieval(question: str):
    """非流式问答：经过统一医疗安全内核（急症护栏/引用校验/安全后置校验）。"""
    q = (question or "").strip()
    if not q:
        return JSONResponse(status_code=400, content={"detail": "question 不能为空"})
    if len(q) > MAX_QUESTION_CHARS:
        return JSONResponse(status_code=400, content={
            "detail": f"question 长度不能超过 {MAX_QUESTION_CHARS} 字符"})
    result = await orchestrate_question(q)
    return {
        "answer": result.get("answer", ""),
        "sources": result.get("sources", []),
        "path": result.get("path", ""),
        "mode": result.get("mode", ""),
        "emergency": bool(result.get("emergency")),
        "risk_level": result.get("risk_level", "low"),
        "insufficient_evidence": bool(result.get("insufficient_evidence")),
        "disclaimer": result.get("disclaimer", ""),
    }


# ---------------------------------------------------------------
# 前端静态资源（Docker 全栈单容器部署：FastAPI 直接托管 frontend/dist）
# ---------------------------------------------------------------
if (_FRONTEND_DIST / "index.html").exists():
    from fastapi.staticfiles import StaticFiles

    _assets = _FRONTEND_DIST / "assets"
    if _assets.exists():
        app.mount("/assets", StaticFiles(directory=str(_assets)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def frontend_spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        candidate = (_FRONTEND_DIST / full_path).resolve()
        try:
            candidate.relative_to(_FRONTEND_DIST.resolve())
        except ValueError:
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        if candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))


if __name__ == "__main__":
    import uvicorn
    from app.config import API_PORT
    uvicorn.run("app.api.server:app", host="0.0.0.0", port=API_PORT, reload=False)
