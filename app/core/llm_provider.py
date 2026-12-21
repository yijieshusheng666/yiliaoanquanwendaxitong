"""大模型提供器：OpenAI 兼容接口（智谱 GLM / DeepSeek / 通义千问等通用）。

★ 为什么需要「降级链」★
------------------------
智谱的 flash 系列在高并发时会返回 429（错误码 1305「该模型当前访问量过大」）。
实测 `glm-4.7-flash` 的限流比 `glm-4.5-flash` 紧得多——刚切换过去时
连续请求基本都拿不到结果。

如果只配一个模型，用户提问就是直接报错到前端。
所以这里做成**主模型重试 + 自动降级到备用模型**：
    LLM_MODEL  -> 重试 N 次（指数退避）->
    LLM_MODEL_FALLBACK -> 再重试 ->
    都失败才抛错
这样既用上了新模型，又不会因为它的限流把功能打死。
"""
from __future__ import annotations

import asyncio
from typing import AsyncGenerator, List, Optional

from app.config import (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL,
                        LLM_MODEL_FALLBACK, LLM_RETRY_TIMES, LLM_TEMPERATURE,
                        LLM_TIMEOUT, MAX_TOKENS)

# 需要重试的错误：限流与瞬时故障。其余错误（鉴权、参数）重试无意义。
_RETRYABLE_MARKERS = (
    "429", "1305", "1302", "访问量过大", "速率限制", "rate limit",
    "timeout", "timed out", "502", "503", "504", "connection",
)


def _active_custom():
    """当前生效的自定义模型；读取失败时静默回落 .env 配置。"""
    try:
        from app.core.custom_models import get_active
        return get_active()
    except Exception:  # noqa: BLE001 - 配置损坏不应阻断问答
        return None


def model_chain() -> List[str]:
    """按优先级返回模型列表（主模型在前，备用在后）。

    激活了自定义模型时只走该模型：用户自己的接口没有可用的备用配置，
    混入 .env 的备用模型会把问题悄悄路由到别的服务，反而更不可预期。
    """
    active = _active_custom()
    if active:
        return [active["model"]]
    chain = [LLM_MODEL] if LLM_MODEL else []
    if LLM_MODEL_FALLBACK and LLM_MODEL_FALLBACK != LLM_MODEL:
        chain.append(LLM_MODEL_FALLBACK)
    return chain


def _build_custom_llm(active: dict, timeout: int):
    """自定义模型适配：OpenAI 兼容协议直连，其余协议走 LiteLLM。"""
    from app.core.custom_models import chat_model_id, resolve_base, resolve_protocol

    protocol = resolve_protocol(active.get("protocol"), active.get("base_url"),
                                active.get("model"))
    base_url = resolve_base(protocol, active.get("base_url"))

    # OpenAI 兼容网关（含智谱 GLM / OpenRouter 等）直接用 ChatOpenAI，
    # 不依赖 LiteLLM；此前统一走 ChatLiteLLM 导致未安装 litellm 时 Agent 直接报错。
    if protocol in ("openai", "openrouter"):
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=active["model"],
            api_key=active.get("api_key") or None,
            base_url=base_url or None,
            temperature=LLM_TEMPERATURE,
            max_tokens=MAX_TOKENS,
            timeout=timeout,
            streaming=True,
            max_retries=0,
        )

    from langchain_community.chat_models import ChatLiteLLM

    model_kwargs = {}
    if protocol == "azure" and active.get("api_version"):
        model_kwargs["api_version"] = active["api_version"]

    return ChatLiteLLM(
        model=chat_model_id(protocol, active["model"]),
        api_key=active.get("api_key") or None,
        api_base=base_url or None,
        temperature=LLM_TEMPERATURE,
        max_tokens=MAX_TOKENS,
        request_timeout=timeout,
        streaming=True,
        max_retries=0,
        model_kwargs=model_kwargs,
    )


def build_llm(model: Optional[str] = None):
    active = _active_custom()
    if active and (not model or model == active.get("model")):
        return _build_custom_llm(active, int(active.get("timeout") or LLM_TIMEOUT))

    from langchain_openai import ChatOpenAI

    chosen = model or LLM_MODEL
    return ChatOpenAI(
        model=chosen,
        api_key=LLM_API_KEY,
        base_url=LLM_BASE_URL,
        temperature=LLM_TEMPERATURE,
        max_tokens=MAX_TOKENS,
        # 默认模型保持原有超时：45s 留足长回答，又比原始 60s 紧。
        timeout=LLM_TIMEOUT,
        streaming=True,
        # 关闭 SDK 内部重试：降级重试由本模块负责，避免两层叠加。
        max_retries=0,
    )


def get_llm(model: Optional[str] = None):
    """创建聊天模型：自定义模型走 LiteLLM，默认模型走 ChatOpenAI。

    兼容旧调用点（`build_retrieval_qa` 等处直接 get_llm()），
    它们不需要降级逻辑，保持原样即可。
    """
    return build_llm(model)


def build_llm_for_id(model_id: str):
    """按自定义模型 id 创建 LLM（问答页模型选择框选中某个已添加模型时使用）。"""
    from app.core import custom_models

    config = custom_models.get_model(model_id)
    if not config:
        raise RuntimeError("所选模型不存在或已被删除")
    return _build_custom_llm(
        config, int(config.get("timeout") or LLM_TIMEOUT))


def is_retryable(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(m.lower() in text for m in _RETRYABLE_MARKERS)


async def astream_with_fallback(messages, *,
                                temperature: Optional[float] = None,
                                model_id: str = ""
                                ) -> AsyncGenerator[str, None]:
    """流式调用，主模型失败时自动降级到备用模型。

    model_id 非空时强制使用用户在当前问答中选择的自定义模型（不做跨模型降级）。
    只在**还没吐出任何 token 之前**降级——一旦已经开始流式输出，
    再换模型会出现前后文风突变半截拼接，比直接报错更糟。
    """
    if model_id:
        chain: List[Optional[str]] = [None]
    else:
        chain = model_chain()
    if not chain:
        raise RuntimeError("未配置 LLM_MODEL")

    last_exc: Optional[Exception] = None
    for mi, model in enumerate(chain):
        llm = build_llm_for_id(model_id) if model_id else build_llm(model)
        if temperature is not None:
            llm = llm.bind(temperature=temperature)

        attempts = LLM_RETRY_TIMES + 1
        for attempt in range(attempts):
            produced = False
            try:
                async for chunk in llm.astream(messages):
                    # 只 yield 文本内容，不要把 AIMessageChunk 整个抛给调用方——
                    # 上层是拿它做字符串拼接的，传对象会 TypeError。
                    tok = getattr(chunk, "content", chunk)
                    if tok:
                        produced = True
                        yield tok
                return  # 正常结束
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if produced:
                    # 已经输出过内容，不能中途换模型，直接抛出由上层处理
                    raise
                if not is_retryable(exc) or attempt == attempts - 1:
                    break  # 换下一个模型
                # 指数退避：1s, 2s（避免把限流窗口撞得更死）
                await asyncio.sleep(2 ** attempt)

    raise last_exc if last_exc else RuntimeError("大模型调用失败")


def describe_models() -> str:
    """给人看的模型配置描述（日志/健康检查用）。"""
    chain = model_chain()
    if not chain:
        return "未配置"
    if _active_custom():
        return f"{chain[0]}（自定义）"
    if len(chain) == 1:
        return chain[0]
    return f"{chain[0]}（备用：{'、'.join(chain[1:])}）"
