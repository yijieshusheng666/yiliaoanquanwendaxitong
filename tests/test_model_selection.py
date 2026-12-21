"""问答页模型选择测试：公开模型列表、请求透传、按 id 调用已添加模型。"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.api.server as server  # noqa: E402
import app.core.chat_history as ch  # noqa: E402
import app.core.custom_models as cm  # noqa: E402
import app.core.llm_provider as llm_provider  # noqa: E402
import app.core.service as service  # noqa: E402


@pytest.fixture()
def api_env(tmp_path, monkeypatch):
    monkeypatch.setattr(ch, "_DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(cm, "MODELS_FILE", tmp_path / "models.json")
    return tmp_path


def _add_model():
    return cm.add_model(
        "https://open.bigmodel.cn/api/paas/v4",
        "sk-secret-abcd1234",
        "glm-5.4",
        protocol="openai",
        timeout=45,
        activate=True,
    )


def test_public_models_endpoint_lists_added_models_without_secrets(api_env):
    model = _add_model()
    client = TestClient(server.app)
    r = client.get("/api/models")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["active_id"] == model["id"]
    assert len(data["models"]) == 1
    item = data["models"][0]
    assert item == {
        "id": model["id"],
        "model": "glm-5.4",
        "protocol": "openai",
        "active": True,
    }
    assert "api_key" not in item and "key_hint" not in item
    assert "base_url" not in item


def _fake_stream(captured: dict):
    async def fake(question, history, **kwargs):
        captured["question"] = question
        captured["model_id"] = kwargs.get("model_id")
        yield {"type": "done", "answer": "回答", "sources": [],
               "path": "rag", "mode": "online"}

    return fake


def test_chat_json_forwards_selected_model_id(api_env, monkeypatch):
    model = _add_model()
    captured = {}
    monkeypatch.setattr(server, "answer_stream", _fake_stream(captured))
    client = TestClient(server.app)
    headers = {"X-Anon-Id": "modelselect0001"}
    sid = client.post("/api/conversations", headers=headers).json()["session_id"]

    r = client.post(
        "/api/chat",
        json={"question": "布洛芬怎么吃？", "session_id": sid,
              "stream": False, "model_id": model["id"]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert captured["model_id"] == model["id"]


def test_chat_multipart_forwards_selected_model_id(api_env, monkeypatch):
    model = _add_model()
    captured = {}
    monkeypatch.setattr(server, "answer_stream", _fake_stream(captured))
    client = TestClient(server.app)
    headers = {"X-Anon-Id": "modelselect0002"}
    sid = client.post("/api/conversations", headers=headers).json()["session_id"]

    r = client.post(
        "/api/chat",
        data={"question": "分析一下", "session_id": sid,
              "stream": "false", "history": "[]", "model_id": model["id"]},
        files=[("files", ("说明.txt", "布洛芬".encode("utf-8"), "text/plain"))],
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert captured["model_id"] == model["id"]


def test_chat_rejects_unknown_model_id(api_env, monkeypatch):
    captured = {}
    monkeypatch.setattr(server, "answer_stream", _fake_stream(captured))
    client = TestClient(server.app)
    headers = {"X-Anon-Id": "modelselect0003"}
    sid = client.post("/api/conversations", headers=headers).json()["session_id"]

    r = client.post(
        "/api/chat",
        json={"question": "布洛芬怎么吃？", "session_id": sid,
              "stream": False, "model_id": "m_missing"},
        headers=headers,
    )
    assert r.status_code == 400
    assert "所选模型不存在" in r.text
    assert "model_id" not in captured


def test_astream_with_fallback_uses_selected_custom_model(api_env, monkeypatch):
    model = _add_model()
    seen = {}

    def fake_build(config, timeout):
        seen["config"] = config
        seen["timeout"] = timeout

        class FakeLLM:
            def bind(self, **kwargs):
                return self

            async def astream(self, messages):
                class Chunk:
                    content = "模型回复"

                yield Chunk()

        return FakeLLM()

    monkeypatch.setattr(llm_provider, "_build_custom_llm", fake_build)

    async def collect():
        return [t async for t in llm_provider.astream_with_fallback(
            "你好", model_id=model["id"])]

    assert asyncio.run(collect()) == ["模型回复"]
    assert seen["config"]["model"] == "glm-5.4"
    assert seen["config"]["api_key"] == "sk-secret-abcd1234"
    assert seen["timeout"] == 45


def test_rag_stream_passes_model_id(api_env, monkeypatch):
    seen = {}

    async def fake_astream(messages, *, model_id=""):
        seen["model_id"] = model_id
        yield "布洛芬一次0.2g。"

    monkeypatch.setattr(llm_provider, "astream_with_fallback", fake_astream)

    class FakeKB:
        def format_context(self, docs):
            return "资料"

    async def collect():
        return [ev async for ev in service._rag_stream(
            "布洛芬怎么吃？", [], FakeKB(), [], model_id="m_abc")]

    events = asyncio.run(collect())
    assert seen["model_id"] == "m_abc"
    assert any(ev.get("type") == "token" for ev in events)


def test_openai_compatible_custom_model_does_not_require_litellm(api_env):
    model = _add_model()
    active = cm.get_model(model["id"])
    from langchain_openai import ChatOpenAI

    llm = llm_provider._build_custom_llm(active, 45)
    assert isinstance(llm, ChatOpenAI)
