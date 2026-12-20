"""历史推理回放 API 测试：message_id 绑定、历史恢复、鉴权、级联删除。

安全要求：推理轨迹接口不能只凭 trace_id / message_id 就允许任意访问者读取，
必须按会话归属校验（管理员 user_id / 普通用户匿名 id），与 /api/history 一致。
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.api.server as server  # noqa: E402
import app.core.chat_history as ch  # noqa: E402
from app.core.reasoning.repository import ReasoningRepository  # noqa: E402


@pytest.fixture()
def reasoning_db(tmp_path, monkeypatch):
    path = tmp_path / "t.db"
    monkeypatch.setattr(ch, "_DB_PATH", path)
    return path


def _parse_sse(raw: str):
    events = []
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            events.append(json.loads(line[5:].strip()))
    return events


def test_sse_binds_message_id_and_replay_requires_owner(reasoning_db):
    owner_anon = "ownerbrowser0001"
    owner_uid = "anon_ownerbrowser0001"
    other_headers = {"X-Anon-Id": "otherbrowser0002"}
    owner_headers = {"X-Anon-Id": owner_anon}
    cid = ch.create_conversation(owner_uid)

    # 直接驱动服务端 SSE 生成器（急症路径不调用 LLM）
    async def drain():
        resp = server._sse("胸痛怎么办？", [], cid)
        return [chunk async for chunk in resp.body_iterator]

    chunks = asyncio.run(drain())
    events = _parse_sse("".join(c if isinstance(c, str) else c.decode("utf-8")
                               for c in chunks))
    reasoning = [e for e in events if e.get("type") == "reasoning"]
    assert reasoning, "SSE 未输出推理事件"
    done = next(e for e in events if e.get("type") == "done")
    assert done["reasoning_persisted"] is True
    trace_id, message_id = done["trace_id"], done["message_id"]
    assert trace_id and message_id

    # 助手消息落盘时绑定 done 返回的 message_id
    history_rows = ch.get_messages(cid, with_ids=True)
    assistant_row = history_rows[-1]
    assert assistant_row["role"] == "assistant"
    assert assistant_row["message_id"] == message_id

    client = TestClient(server.app)

    # 历史接口返回 message_id，前端据此回放推理过程
    r = client.get(f"/api/history?session_id={cid}", headers=owner_headers)
    assert r.status_code == 200
    hist = r.json()["history"]
    assert hist[-1]["message_id"] == message_id

    # 所有者可按 message_id / trace_id 读取完整轨迹
    r = client.get(f"/api/reasoning/message/{message_id}", headers=owner_headers)
    assert r.status_code == 200
    trace = r.json()
    assert trace["trace_id"] == trace_id
    assert trace["status"] == "completed"
    assert [e["sequence"] for e in trace["events"]] == [1, 2, 3]
    assert [e["status"] for e in trace["events"]] == [
        "completed", "warning", "completed"]

    r = client.get(f"/api/reasoning/{trace_id}", headers=owner_headers)
    assert r.status_code == 200 and r.json()["message_id"] == message_id

    # 其他访问者 / 无身份请求一律拒绝
    for headers in (other_headers, {}):
        r = client.get(f"/api/reasoning/message/{message_id}", headers=headers)
        assert r.status_code == 403
        r = client.get(f"/api/reasoning/{trace_id}", headers=headers)
        assert r.status_code == 403

    # 不存在的记录返回 404
    assert client.get("/api/reasoning/message/not-exist",
                      headers=owner_headers).status_code == 404
    assert client.get("/api/reasoning/not-exist",
                      headers=owner_headers).status_code == 404

    # 删除会话级联清理推理轨迹、事件与证据
    r = client.delete(f"/api/conversations/{cid}", headers=owner_headers)
    assert r.status_code == 200
    assert ReasoningRepository().get_trace(trace_id) is None
    assert client.get(f"/api/reasoning/{trace_id}",
                      headers=owner_headers).status_code == 404


def test_chat_stream_end_to_end_persists_reasoning_and_history(reasoning_db):
    client = TestClient(server.app)
    headers = {"X-Anon-Id": "e2ebrowser0001"}
    r = client.post("/api/conversations", headers=headers)
    assert r.status_code == 200
    sid = r.json()["session_id"]

    with client.stream(
        "POST", "/api/chat",
        json={"question": "胸痛怎么办？", "session_id": sid, "stream": True},
        headers=headers,
    ) as resp:
        assert resp.status_code == 200
        raw = "".join(resp.iter_text())

    events = _parse_sse(raw)
    assert any(e.get("type") == "emergency" for e in events)
    assert any(e.get("type") == "reasoning" for e in events)
    done = next(e for e in events if e.get("type") == "done")
    assert done["reasoning_persisted"] is True
    message_id = done["message_id"]

    r = client.get(f"/api/history?session_id={sid}", headers=headers)
    assert r.status_code == 200
    hist = r.json()["history"]
    assert [h["role"] for h in hist] == ["user", "assistant"]
    assert hist[1]["message_id"] == message_id

    r = client.get(f"/api/reasoning/message/{message_id}", headers=headers)
    assert r.status_code == 200
    trace = r.json()
    assert trace["question"] == "胸痛怎么办？"
    assert any(e["stage"] == "safety" and e["status"] == "warning"
               for e in trace["events"])


def test_non_stream_chat_binds_message_id(reasoning_db):
    client = TestClient(server.app)
    headers = {"X-Anon-Id": "nonstreambrowser01"}
    sid = client.post("/api/conversations", headers=headers).json()["session_id"]

    r = client.post(
        "/api/chat",
        json={"question": "胸痛怎么办？", "session_id": sid, "stream": False},
        headers=headers,
    )
    assert r.status_code == 200
    assert "120" in r.json()["answer"]

    hist = ch.get_messages(sid, with_ids=True)
    assistant = hist[-1]
    assert assistant["message_id"]
    r = client.get(f"/api/reasoning/message/{assistant['message_id']}",
                   headers=headers)
    assert r.status_code == 200
    assert len(r.json()["events"]) == 3
