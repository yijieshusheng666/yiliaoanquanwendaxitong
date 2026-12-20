"""自定义模型：本地保存多协议模型配置。

设计约束：
- 配置写在 outputs/models.json（仅本机），不改 .env；API Key 不回传前端明文。
- 只有一个全局生效模型（active_id）；没有自定义模型时，LLM 调用回退 .env 默认配置。
- 协议通过 LiteLLM 统一适配：OpenAI 兼容、Anthropic、Gemini、Ollama、OpenRouter、
  Azure OpenAI，以及任意带 LiteLLM provider 前缀的模型（custom）。
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from app.config import OUTPUT_DIR

MODELS_FILE = OUTPUT_DIR / "models.json"
_LOCK = threading.RLock()

PROTOCOLS = {"auto", "openai", "anthropic", "gemini", "ollama", "openrouter", "azure", "custom"}

DEFAULT_BASES = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "ollama": "http://127.0.0.1:11434",
    "openrouter": "https://openrouter.ai/api/v1",
}

# LiteLLM 支持的 provider 前缀。模型写成 "provider/model" 时可直接走对应协议。
LITELLM_PREFIXES = {
    "openai", "azure", "anthropic", "gemini", "ollama", "openrouter",
    "bedrock", "vertex_ai", "cohere", "replicate", "huggingface",
    "together_ai", "groq", "mistral", "deepseek", "dashscope",
    "zhipu", "moonshot", "xai", "siliconflow", "minimax", "perplexity",
}

_MODEL_PREFIX = {
    "openai": "openai/",
    "anthropic": "anthropic/",
    "gemini": "gemini/",
    "ollama": "ollama/",
    "openrouter": "openrouter/",
    "azure": "azure/",
}


class ModelError(RuntimeError):
    """可直接展示给用户的模型配置错误（不含密钥）。"""


def _empty() -> Dict[str, Any]:
    return {"models": [], "active_id": None}


def _load() -> Dict[str, Any]:
    with _LOCK:
        if not MODELS_FILE.exists():
            return _empty()
        try:
            data = json.loads(MODELS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return _empty()
        if not isinstance(data, dict):
            return _empty()
        data.setdefault("models", [])
        data.setdefault("active_id", None)
        if not isinstance(data["models"], list):
            data["models"] = []
        return data


def _save(data: Dict[str, Any]) -> None:
    with _LOCK:
        MODELS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = MODELS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, MODELS_FILE)
        try:
            os.chmod(MODELS_FILE, 0o600)
        except OSError:
            pass


def _mask(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    return "••••" + key[-4:] if len(key) > 4 else "••••"


def _public(item: Dict[str, Any], active_id: Optional[str]) -> Dict[str, Any]:
    key = (item.get("api_key") or "").strip()
    return {
        "id": item.get("id", ""),
        "model": item.get("model", ""),
        "base_url": item.get("base_url", ""),
        "protocol": item.get("protocol", "auto"),
        "api_version": item.get("api_version", ""),
        "provider": item.get("provider", "custom"),
        "timeout": int(item.get("timeout", 45) or 45),
        "key_hint": _mask(key),
        "key_set": bool(key),
        "created_at": item.get("created_at", 0),
        "active": item.get("id") == active_id,
    }


def list_models() -> Dict[str, Any]:
    data = _load()
    return {
        "models": [_public(m, data.get("active_id")) for m in data["models"]],
        "active_id": data.get("active_id"),
        "path": str(MODELS_FILE),
    }


def get_active() -> Optional[Dict[str, Any]]:
    """返回当前生效的模型配置（含密钥，仅供后端 LLM 调用）。"""
    data = _load()
    active_id = data.get("active_id")
    if not active_id:
        return None
    for item in data["models"]:
        if item.get("id") == active_id and item.get("model"):
            return dict(item)
    return None


def get_model(model_id: str) -> Optional[Dict[str, Any]]:
    """按 id 返回指定模型配置（含密钥，仅供后端按用户选择调用）。"""
    if not model_id:
        return None
    data = _load()
    for item in data.get("models", []):
        if item.get("id") == model_id and item.get("model"):
            return dict(item)
    return None


def normalize_base(url: str) -> str:
    base = (url or "").strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return base.rstrip("/")


def resolve_protocol(protocol: str, base_url: str = "", model: str = "") -> str:
    """确定实际协议；auto 时按 base_url / 模型前缀推断。"""
    value = (protocol or "auto").strip().lower()
    if value not in PROTOCOLS:
        value = "auto"
    if value != "auto":
        return value

    host = (urlparse(base_url or "").hostname or "").lower()
    name = (model or "").strip().lower()
    prefix = name.split("/", 1)[0] if "/" in name else ""

    if prefix in LITELLM_PREFIXES and prefix not in _MODEL_PREFIX:
        return "custom"
    if "anthropic" in host or prefix == "anthropic" or name.startswith("claude"):
        return "anthropic"
    if "generativelanguage" in host or "googleapis" in host or prefix == "gemini" or name.startswith("gemini"):
        return "gemini"
    if "openrouter" in host or prefix == "openrouter":
        return "openrouter"
    if "openai.azure" in host or "azure" in host or prefix == "azure":
        return "azure"
    if "ollama" in host or "11434" in host or prefix == "ollama":
        return "ollama"
    if prefix in LITELLM_PREFIXES:
        return "custom"
    return "openai"


def resolve_base(protocol: str, base_url: str = "") -> str:
    base = normalize_base(base_url)
    if base:
        return base
    return DEFAULT_BASES.get(protocol, "")


def chat_model_id(protocol: str, model: str) -> str:
    """转换为 LiteLLM 的 model 标识（provider/model）。"""
    name = (model or "").strip()
    if protocol == "custom":
        return name
    prefix = _MODEL_PREFIX.get(protocol, "")
    if not prefix:
        return name
    return name if name.startswith(prefix) else prefix + name


def _stored_key(model_id: str) -> str:
    if not model_id:
        return ""
    data = _load()
    for item in data["models"]:
        if item.get("id") == model_id:
            return item.get("api_key", "")
    return ""


def _is_masked_key(value: str) -> bool:
    """前端编辑回显的掩码占位（含 •）不等于真实密钥，不能覆盖已保存 Key。"""
    return "•" in (value or "")


def _safe_error(exc: Exception, key: str) -> str:
    text = f"{type(exc).__name__}：{str(exc)}"
    if key:
        text = text.replace(key, "***")
    return text[:200]


def _get_json(url: str, *, headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            response = client.get(url, headers=headers or {})
    except httpx.HTTPError as exc:
        raise ModelError(_safe_error(exc, "")) from exc
    if response.status_code >= 400:
        raise ModelError(f"HTTP {response.status_code}：{response.text[:120]}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ModelError("接口返回的不是 JSON") from exc
    return payload if isinstance(payload, dict) else {}


def _parse_models(payload: Dict[str, Any], *, strip_prefix: str = "") -> List[str]:
    items = payload.get("data") or payload.get("models") or []
    ids: List[str] = []
    for item in items:
        if isinstance(item, str):
            value = item
        elif isinstance(item, dict):
            value = str(item.get("id") or item.get("name") or "")
        else:
            value = ""
        if strip_prefix and value.startswith(strip_prefix):
            value = value[len(strip_prefix):]
        if value:
            ids.append(value)
    return ids


def _candidates(base: str):
    yield base
    if not base.rstrip("/").endswith("/v1"):
        yield base.rstrip("/") + "/v1"


def _list_openai(base: str, key: str) -> Tuple[List[str], str]:
    last_error = ""
    for candidate in _candidates(base):
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        try:
            payload = _get_json(f"{candidate}/models", headers=headers)
        except ModelError as exc:
            last_error = str(exc)
            continue
        return _parse_models(payload), candidate
    raise ModelError(last_error or "无法访问 /models 接口")


def _list_anthropic(base: str, key: str) -> Tuple[List[str], str]:
    path = "/models" if base.rstrip("/").endswith("/v1") else "/v1/models"
    headers = {"anthropic-version": "2023-06-01", "Content-Type": "application/json"}
    if key:
        headers["x-api-key"] = key
    payload = _get_json(f"{base.rstrip('/')}{path}", headers=headers)
    return _parse_models(payload), base


def _list_gemini(base: str, key: str) -> Tuple[List[str], str]:
    path = "/models" if base.rstrip("/").endswith("/v1beta") else "/v1beta/models"
    headers = {"x-goog-api-key": key} if key else {}
    payload = _get_json(f"{base.rstrip('/')}{path}", headers=headers)
    return _parse_models(payload, strip_prefix="models/"), base


def _list_ollama(base: str, key: str) -> Tuple[List[str], str]:
    path = "/tags" if base.rstrip("/").endswith("/api") else "/api/tags"
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    payload = _get_json(f"{base.rstrip('/')}{path}", headers=headers)
    return _parse_models(payload), base


def _probe_completion(protocol: str, base: str, key: str, model: str,
                      api_version: str = "") -> Dict[str, Any]:
    """用最小请求验证无 /models 列表的协议（Azure、其他 LiteLLM provider）。"""
    if not model:
        raise ModelError("请填写模型名称后测试连接")
    try:
        import litellm
    except ImportError as exc:
        raise ModelError("LiteLLM 未安装，无法测试该协议") from exc

    kwargs: Dict[str, Any] = {
        "model": chat_model_id(protocol, model),
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 4,
        "timeout": 20,
    }
    if base:
        kwargs["api_base"] = base
    if key:
        kwargs["api_key"] = key
    if protocol == "azure" and api_version:
        kwargs["api_version"] = api_version
    try:
        litellm.completion(**kwargs)
    except Exception as exc:  # noqa: BLE001 - 统一转成可展示文案
        raise ModelError(f"连接失败：{_safe_error(exc, key)}") from exc
    return {"ok": True, "models": [model], "base_url": base, "count": 1, "verified": True}


def test_connection(base_url: str, api_key: str = "", model_id: str = "",
                    protocol: str = "auto", model: str = "",
                    api_version: str = "") -> Dict[str, Any]:
    resolved = resolve_protocol(protocol, base_url, model)
    base = resolve_base(resolved, base_url)
    key = (api_key or "").strip()
    if not key or _is_masked_key(key):
        key = _stored_key(model_id)
    if base and not base.startswith(("http://", "https://")):
        raise ModelError("接口地址需以 http:// 或 https:// 开头")

    if resolved in ("azure", "custom"):
        return _probe_completion(resolved, base, key, model, api_version)

    try:
        if resolved == "anthropic":
            ids, used_base = _list_anthropic(base, key)
        elif resolved == "gemini":
            ids, used_base = _list_gemini(base, key)
        elif resolved == "ollama":
            ids, used_base = _list_ollama(base, key)
        elif resolved == "openrouter":
            ids, used_base = _list_openai(base or DEFAULT_BASES["openrouter"], key)
        else:
            ids, used_base = _list_openai(base or DEFAULT_BASES["openai"], key)
    except ModelError as list_exc:
        if not model:
            raise
        try:
            return _probe_completion(resolved, base, key, model, api_version)
        except ModelError as probe_exc:
            raise ModelError(f"{list_exc}；{probe_exc}") from probe_exc

    return {
        "ok": True,
        "models": ids,
        "base_url": used_base,
        "count": len(ids),
        "protocol": resolved,
    }


def _clean_timeout(value: Any) -> int:
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        timeout = 45
    return min(300, max(10, timeout))


def _prepare(protocol: str, base_url: str, model: str) -> Tuple[str, str, str]:
    resolved = resolve_protocol(protocol, base_url, model)
    base = resolve_base(resolved, base_url)
    model = (model or "").strip()
    if base and not base.startswith(("http://", "https://")):
        raise ModelError("接口地址需以 http:// 或 https:// 开头")
    if resolved == "azure" and not base:
        raise ModelError("Azure OpenAI 需要填写资源 Endpoint")
    if not model:
        raise ModelError("请填写或选择模型名称")
    return resolved, base, model


def add_model(base_url: str, api_key: str, model: str, protocol: str = "auto",
              api_version: str = "", provider: str = "custom", timeout: Any = 45,
              activate: bool = True) -> Dict[str, Any]:
    protocol, base, model = _prepare(protocol, base_url, model)
    with _LOCK:
        data = _load()
        item = {
            "id": "m_" + secrets.token_hex(6),
            "base_url": base,
            "api_key": (api_key or "").strip(),
            "model": model,
            "protocol": protocol,
            "api_version": (api_version or "").strip() if protocol == "azure" else "",
            "provider": provider or "custom",
            "timeout": _clean_timeout(timeout),
            "created_at": time.time(),
        }
        data["models"].append(item)
        if activate or not data.get("active_id"):
            data["active_id"] = item["id"]
        _save(data)
        return _public(item, data.get("active_id"))


def update_model(model_id: str, base_url: str, api_key: str = "", model: str = "",
                 protocol: str = "auto", api_version: str = "",
                 timeout: Any = 45) -> Dict[str, Any]:
    protocol, base, model = _prepare(protocol, base_url, model)
    with _LOCK:
        data = _load()
        for item in data["models"]:
            if item.get("id") != model_id:
                continue
            item["base_url"] = base
            item["model"] = model
            item["protocol"] = protocol
            item["api_version"] = (api_version or "").strip() if protocol == "azure" else ""
            item["timeout"] = _clean_timeout(timeout)
            new_key = (api_key or "").strip()
            if new_key and not _is_masked_key(new_key):
                item["api_key"] = new_key
            _save(data)
            return _public(item, data.get("active_id"))
    raise ModelError("模型不存在")


def delete_model(model_id: str) -> Dict[str, Any]:
    with _LOCK:
        data = _load()
        before = len(data["models"])
        data["models"] = [m for m in data["models"] if m.get("id") != model_id]
        if len(data["models"]) == before:
            raise ModelError("模型不存在")
        if data.get("active_id") == model_id:
            data["active_id"] = data["models"][0]["id"] if data["models"] else None
        _save(data)
        return {"ok": True, "active_id": data.get("active_id")}


def activate_model(model_id: str) -> Dict[str, Any]:
    with _LOCK:
        data = _load()
        if not any(m.get("id") == model_id for m in data["models"]):
            raise ModelError("模型不存在")
        data["active_id"] = model_id
        _save(data)
        return {"ok": True, "active_id": model_id}
