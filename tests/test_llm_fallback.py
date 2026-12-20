"""LLM 降级链测试。

背景：智谱 flash 系列高频返回 429/1305（该模型当前访问量过大）。
实测 glm-4.7-flash 的限流比 glm-4.5-flash 紧得多，直接切换会导致
用户提问直接报错。所以实现了「主模型重试 → 备用模型」的降级链，
这里验证它真的能工作。

不依赖真实 API：用假的 LLM 对象替换 build_llm。
"""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core import llm_provider as P  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_custom_models(tmp_path, monkeypatch):
    """隔离用户本机 outputs/models.json：激活了自定义模型时不应影响降级链单元测试。"""
    from app.core import custom_models

    monkeypatch.setattr(custom_models, "MODELS_FILE", tmp_path / "models.json")


# ---------------------------------------------------------------
# 模型链
# ---------------------------------------------------------------
class TestModelChain:
    def test_primary_and_fallback(self):
        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"):
            assert P.model_chain() == ["glm-4.7-flash", "glm-4.5-flash"]

    def test_no_fallback_configured(self):
        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", ""):
            assert P.model_chain() == ["glm-4.7-flash"]

    def test_fallback_same_as_primary_deduped(self):
        """备用模型与主模型相同时不应重复尝试。"""
        with patch.object(P, "LLM_MODEL", "glm-4.5-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"):
            assert P.model_chain() == ["glm-4.5-flash"]

    def test_describe_models(self):
        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"):
            desc = P.describe_models()
            assert "glm-4.7-flash" in desc and "glm-4.5-flash" in desc


# ---------------------------------------------------------------
# 错误分类
# ---------------------------------------------------------------
class TestRetryable:
    @pytest.mark.parametrize("msg", [
        "Error code: 429 - rate limit",
        "Error code: 1305 - 该模型当前访问量过大",
        "Error code: 1302 - 您的账户已达到速率限制",
        "Request timed out.",
        "503 Service Unavailable",
        "Connection reset by peer",
    ])
    def test_retryable_errors(self, msg):
        assert P.is_retryable(RuntimeError(msg)) is True

    @pytest.mark.parametrize("msg", [
        "401 Unauthorized - invalid api key",
        "1214 model not found",
        "Invalid parameter: temperature",
    ])
    def test_non_retryable_errors(self, msg):
        """鉴权/参数错误重试无意义，应立即失败而不是反复打。"""
        assert P.is_retryable(RuntimeError(msg)) is False


# ---------------------------------------------------------------
# 降级行为
# ---------------------------------------------------------------
class _FakeLLM:
    """假的 LLM：按预设行为产出 token 或抛错。"""

    def __init__(self, tokens=None, error=None, fail_before_output=True):
        self.tokens = tokens or []
        self.error = error
        self.fail_before_output = fail_before_output

    def bind(self, **kwargs):
        return self

    async def astream(self, messages):
        if self.error and self.fail_before_output:
            raise self.error
        for t in self.tokens:
            yield t
        if self.error:
            raise self.error


class TestFallbackBehaviour:
    @pytest.mark.asyncio
    async def test_primary_ok_no_fallback(self):
        calls = []

        def fake_build(model):
            calls.append(model)
            return _FakeLLM(tokens=["你", "好"])

        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"), \
             patch.object(P, "build_llm", fake_build), \
             patch.object(P, "LLM_RETRY_TIMES", 0):
            out = [t async for t in P.astream_with_fallback("q")]

        assert out == ["你", "好"]
        assert calls == ["glm-4.7-flash"], "主模型成功时不应调用备用"

    @pytest.mark.asyncio
    async def test_fallback_on_rate_limit(self):
        """主模型 1305 -> 必须自动切到备用模型，用户无感。"""
        calls = []

        def fake_build(model):
            calls.append(model)
            if model == "glm-4.7-flash":
                return _FakeLLM(error=RuntimeError("Error code: 1305 访问量过大"))
            return _FakeLLM(tokens=["备用", "回答"])

        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"), \
             patch.object(P, "build_llm", fake_build), \
             patch.object(P, "LLM_RETRY_TIMES", 0):
            out = [t async for t in P.astream_with_fallback("q")]

        assert out == ["备用", "回答"]
        assert calls == ["glm-4.7-flash", "glm-4.5-flash"]

    @pytest.mark.asyncio
    async def test_both_fail_raises(self):
        def fake_build(model):
            return _FakeLLM(error=RuntimeError("Error code: 1305 访问量过大"))

        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"), \
             patch.object(P, "build_llm", fake_build), \
             patch.object(P, "LLM_RETRY_TIMES", 0):
            with pytest.raises(Exception):
                [t async for t in P.astream_with_fallback("q")]

    @pytest.mark.asyncio
    async def test_non_retryable_goes_straight_to_fallback(self):
        """参数错误不重试，但应该换备用模型试一次。"""
        calls = []

        def fake_build(model):
            calls.append(model)
            if model == "glm-4.7-flash":
                return _FakeLLM(error=RuntimeError("401 Unauthorized"))
            return _FakeLLM(tokens=["ok"])

        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"), \
             patch.object(P, "build_llm", fake_build), \
             patch.object(P, "LLM_RETRY_TIMES", 2):
            out = [t async for t in P.astream_with_fallback("q")]

        assert out == ["ok"]
        # 每个模型只试一次
        assert calls == ["glm-4.7-flash", "glm-4.5-flash"]

    @pytest.mark.asyncio
    async def test_no_model_configured_raises(self):
        with patch.object(P, "LLM_MODEL", ""), \
             patch.object(P, "LLM_MODEL_FALLBACK", ""):
            with pytest.raises(RuntimeError):
                [t async for t in P.astream_with_fallback("q")]

    @pytest.mark.asyncio
    async def test_mid_stream_failure_does_not_switch(self):
        """已经吐出 token 后再失败，不能中途换模型拼接半截回答。"""
        def fake_build(model):
            return _FakeLLM(tokens=["半截"], error=RuntimeError("1305 限流"),
                            fail_before_output=False)

        with patch.object(P, "LLM_MODEL", "glm-4.7-flash"), \
             patch.object(P, "LLM_MODEL_FALLBACK", "glm-4.5-flash"), \
             patch.object(P, "build_llm", fake_build), \
             patch.object(P, "LLM_RETRY_TIMES", 1):
            got = []
            with pytest.raises(Exception):
                async for t in P.astream_with_fallback("q"):
                    got.append(t)
            assert got == ["半截"], "已输出的内容应保留，但不应继续用备用模型续写"