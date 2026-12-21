"""推理轨迹 V2 契约测试：事件生命周期、实时工具追踪、证据快照、异常与降级。

覆盖方案的验收场景：
- 普通说明书查询：保存真实检索记录与证据快照
- 两药联用：保存实际工具调用（running → completed）
- 急症问题：保存急症护栏触发记录，不调用大模型
- 知识库无资料：检索降为 warning，验证标记 skipped
- 检索/工具/生成异常：保存 failed 事件与错误信息
- 数据库异常：问答不中断，且 done.reasoning_persisted=False（不伪装成功）
"""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.core.chat_history as ch  # noqa: E402
import app.core.llm_provider as llm_provider  # noqa: E402
import app.core.reasoning.recorder as recorder_mod  # noqa: E402
import app.core.service as service  # noqa: E402
from app.core.reasoning.recorder import ReasoningRecorder  # noqa: E402
from app.core.reasoning.repository import ReasoningRepository  # noqa: E402
from app.core.reasoning.schemas import COMPLETED, FAILED, SKIPPED, WARNING  # noqa: E402
from app.core.service import (_agent_stream, _offline_stream, _rag_stream,  # noqa: E402
                              answer_stream)


@pytest.fixture()
def reasoning_db(tmp_path, monkeypatch):
    """推理轨迹与会话库共用数据库：重定向到临时库，避免污染真实 DB。"""
    path = tmp_path / "t.db"
    monkeypatch.setattr(ch, "_DB_PATH", path)
    yield path


class _FakeChunk:
    def __init__(self, content):
        self.content = content


class _FakeLLM:
    def __init__(self, pieces=None):
        self.pieces = pieces or ["布洛芬缓释胶囊", "用法用量为", "口服，一次0.2g[1]。"]

    async def astream(self, _prompt):
        for piece in self.pieces:
            yield _FakeChunk(piece)


class _FakeDoc:
    page_content = "布洛芬缓释胶囊【用法用量】口服，一次0.2g。"
    metadata = {
        "drug": "布洛芬缓释胶囊",
        "section": "用法用量",
        "text": "口服，一次0.2g。",
    }


class _FakeKB:
    def format_context(self, _docs):
        return "[1] 布洛芬缓释胶囊【用法用量】口服，一次0.2g。"

    def search(self, _query, k=12):
        return [_FakeDoc()]

    def top_relevance(self, _query):
        return 0.9


class _LowRelevanceKB(_FakeKB):
    def top_relevance(self, _query):
        return 0.05


class _FailingKB:
    def search(self, _query, k=12):
        raise RuntimeError("index broken")

    def format_context(self, _docs):
        return ""


def _collect(gen):
    async def _run():
        return [ev async for ev in gen]

    return asyncio.run(_run())


def _reasoning(events):
    return [e for e in events if e.get("type") == "reasoning"]


def _final_by_sequence(events):
    """同一 sequence 的 running → completed 更新只保留最后一次。"""
    latest = {}
    for e in _reasoning(events):
        latest[e["sequence"]] = e
    return [latest[k] for k in sorted(latest)]


def _stage_statuses(events):
    return {e["stage"]: e["status"] for e in _final_by_sequence(events)}


# ---------------------------------------------------------------
# 1. 急症护栏
# ---------------------------------------------------------------
def test_emergency_persists_trace_and_stages(reasoning_db, monkeypatch):
    def boom(_model):
        raise AssertionError("急症问题不得调用大模型")

    monkeypatch.setattr(llm_provider, "build_llm", boom)
    cid = ch.create_conversation("anon_owner_trace_0001")
    events = _collect(answer_stream(
        "胸口剧烈疼痛、呼吸困难怎么办？", conversation_id=cid))

    stages = _stage_statuses(events)
    assert stages == {
        "understanding": COMPLETED,
        "safety": WARNING,
        "answer": COMPLETED,
    }
    raw = _reasoning(events)
    assert raw[0]["status"] == "running"
    # understanding 的 running → completed 是同一事件（同 sequence / 同 id）
    assert raw[0]["id"] == raw[1]["id"]
    assert raw[1]["status"] == COMPLETED
    safety_ev = next(e for e in _final_by_sequence(events) if e["stage"] == "safety")
    assert safety_ev["event_type"] == "safety"
    assert safety_ev["payload"]["guardrail"] == "emergency"

    assert any(e["type"] == "emergency" for e in events)
    done = events[-1]
    assert done["type"] == "done" and done["path"] == "guardrail"
    assert done["reasoning_persisted"] is True
    assert done["trace_id"] and done["message_id"]

    trace = ReasoningRepository().get_trace(done["trace_id"])
    assert trace is not None
    assert trace["status"] == "completed"
    assert trace["message_id"] == done["message_id"]
    assert [e["sequence"] for e in trace["events"]] == [1, 2, 3]


def test_without_conversation_does_not_persist(reasoning_db):
    events = _collect(answer_stream("胸痛怎么办？"))
    done = events[-1]
    assert done["reasoning_persisted"] is False
    assert ReasoningRepository().get_trace(done["trace_id"]) is None


# ---------------------------------------------------------------
# 2. 离线路径
# ---------------------------------------------------------------
def test_offline_stream_lifecycle():
    recorder = ReasoningRecorder(question="布洛芬的用法用量是什么？")
    events = _collect(_offline_stream(
        "布洛芬的用法用量是什么？", [_FakeDoc()], [], False, recorder))

    raw = _reasoning(events)
    # 同一事件 running → completed：analysis/answer 各出现两次（同 id），verification 一次
    assert raw[0]["stage"] == "analysis" and raw[0]["status"] == "running"
    assert raw[1]["id"] == raw[0]["id"] and raw[1]["status"] == COMPLETED
    assert raw[2]["stage"] == "verification" and raw[2]["status"] == SKIPPED
    assert raw[2]["event_type"] == "verification"
    assert raw[3]["stage"] == "answer" and raw[3]["status"] == "running"
    assert raw[4]["id"] == raw[3]["id"] and raw[4]["status"] == COMPLETED
    final = _final_by_sequence(events)
    assert [(e["stage"], e["status"]) for e in final] == [
        ("analysis", COMPLETED), ("verification", SKIPPED), ("answer", COMPLETED)]
    assert any(e["type"] == "token" for e in events)
    assert events[-1]["type"] == "done"


def test_offline_answer_stream_records_evidence_and_replay(reasoning_db, monkeypatch):
    monkeypatch.setattr(service, "get_knowledge_base", lambda: _FakeKB())
    cid = ch.create_conversation("anon_owner_evidence_0001")
    events = _collect(answer_stream(
        "布洛芬的用法用量是什么？", online=False, conversation_id=cid))

    assert _stage_statuses(events) == {
        "understanding": COMPLETED,
        "retrieval": COMPLETED,
        "safety": COMPLETED,
        "analysis": COMPLETED,
        "verification": SKIPPED,
        "answer": COMPLETED,
    }
    final = _final_by_sequence(events)
    retrieval = next(e for e in final if e["stage"] == "retrieval")
    assert retrieval["event_type"] == "evidence"
    assert retrieval["payload"]["evidence_count"] == 1
    assert len(retrieval["evidence_ids"]) == 1
    # 实时事件即携带证据快照，前端无需二次请求即可展示
    assert retrieval["evidence"][0]["snapshot"]["drug"] == "布洛芬缓释胶囊"
    assert retrieval["evidence"][0]["content_hash"]

    done = events[-1]
    assert done["reasoning_persisted"] is True
    trace = ReasoningRepository().get_trace_by_message(done["message_id"])
    assert trace is not None and trace["trace_id"] == done["trace_id"]
    assert trace["status"] == "completed"
    assert trace["protocol_version"] == "v2"
    assert trace["question"] == "布洛芬的用法用量是什么？"
    assert len(trace["events"]) == 6
    assert [e["status"] for e in trace["events"]] == [
        COMPLETED, COMPLETED, COMPLETED, COMPLETED, SKIPPED, COMPLETED]
    assert len(trace["evidence"]) == 1
    ev = trace["evidence"][0]
    assert ev["snapshot"]["text"] == "口服，一次0.2g。"
    assert ev["evidence_type"] == "drug_label"
    assert ev["content_hash"] and ev["chunk_id"].startswith("chunk_")
    assert trace["events"][1]["evidence_ids"] == [ev["id"]]


# ---------------------------------------------------------------
# 3. 在线 RAG
# ---------------------------------------------------------------
def test_rag_stream_emits_reasoning_and_verification(monkeypatch):
    monkeypatch.setattr(llm_provider, "build_llm", lambda _m: _FakeLLM())
    recorder = ReasoningRecorder(question="布洛芬的用法用量？")
    events = _collect(_rag_stream(
        "布洛芬的用法用量？", None, _FakeKB(), [_FakeDoc()], recorder))

    final = _final_by_sequence(events)
    assert [(e["stage"], e["status"]) for e in final] == [
        ("analysis", COMPLETED), ("answer", COMPLETED), ("verification", COMPLETED)]
    verification = next(e for e in final if e["stage"] == "verification")
    assert verification["event_type"] == "verification"
    assert verification["payload"]["citation_ok"] is True
    assert events[-1]["type"] == "done"
    assert "免责声明" in events[-1]["answer"]


def test_rag_citation_failure_recorded_as_warning(monkeypatch):
    # [1] 无法锚定到来源药名（回答未提布洛芬）→ 引用校验失败应记 warning
    fake = _FakeLLM(pieces=["建议一次", "0.2g[1]。"])
    monkeypatch.setattr(llm_provider, "build_llm", lambda _m: fake)
    recorder = ReasoningRecorder(question="怎么吃？")
    events = _collect(_rag_stream(
        "怎么吃？", None, _FakeKB(), [_FakeDoc()], recorder))

    verification = next(
        e for e in _final_by_sequence(events) if e["stage"] == "verification")
    assert verification["status"] == WARNING
    assert verification["payload"]["citation_ok"] is False
    assert verification["payload"]["missing_anchor"] == [1]


# ---------------------------------------------------------------
# 4. ReAct Agent（实时工具回调 + 证据）
# ---------------------------------------------------------------
class _FakeAction:
    def __init__(self, tool):
        self.tool = tool


class _FakeExecutor:
    """模拟 AgentExecutor：通过回调真实上报工具开始/结束，再返回最终输出。"""

    def __init__(self, **_kwargs):
        pass

    async def ainvoke(self, _payload, config=None):
        callbacks = (config or {}).get("callbacks") or []
        handler = callbacks[0]
        handler.on_tool_start({"name": "query_drug_interaction"},
                              "布洛芬 阿司匹林", run_id="run-1")
        await asyncio.sleep(0)
        handler.on_tool_end(
            "[1] 布洛芬 与 阿司匹林：风险等级=高（高风险）。说明：增加胃肠道出血风险。",
            run_id="run-1")
        handler.on_tool_start({"name": "retrieve_drug_knowledge"},
                              "布洛芬 相互作用", run_id="run-2")
        handler.on_tool_end(
            "[1] 来源:布洛芬缓释胶囊·药物相互作用 两者同为NSAIDs，联用增加出血风险。",
            run_id="run-2")
        return {
            "output": "布洛芬 / 阿司匹林不建议同服[1]。",
            "intermediate_steps": [
                (_FakeAction("query_drug_interaction"),
                 "[1] 布洛芬 与 阿司匹林：风险等级=高（高风险）。说明：增加胃肠道出血风险。"),
                (_FakeAction("retrieve_drug_knowledge"),
                 "[1] 来源:布洛芬缓释胶囊·药物相互作用 两者同为NSAIDs，联用增加出血风险。"),
            ],
        }


def test_agent_stream_realtime_tool_events_and_evidence(monkeypatch):
    monkeypatch.setattr(llm_provider, "build_llm", lambda _m: object())
    monkeypatch.setattr(llm_provider, "model_chain", lambda: ["fake-model"])
    monkeypatch.setattr(service, "create_react_agent", lambda *a, **k: object())
    monkeypatch.setattr(service, "AgentExecutor", _FakeExecutor)

    recorder = ReasoningRecorder(question="布洛芬和阿司匹林能一起吃吗？")
    events = _collect(_agent_stream(
        "布洛芬和阿司匹林能一起吃吗？", None, _FakeKB(), [], recorder))

    # 每个工具都先有 running 再原地更新为 completed（同 id / 同 sequence）
    by_id = {}
    for ev in _reasoning(events):
        if ev["event_type"] == "tool":
            by_id.setdefault(ev["id"], []).append(ev["status"])
    assert list(by_id.values()) == [
        ["running", COMPLETED], ["running", COMPLETED]]

    final = _final_by_sequence(events)
    assert [(e["stage"], e["status"]) for e in final] == [
        ("analysis", COMPLETED),
        ("safety", COMPLETED),
        ("retrieval", COMPLETED),
        ("verification", COMPLETED),
        ("answer", COMPLETED),
    ]
    tool_events = [e for e in final if e["event_type"] == "tool"]
    assert [e["title"] for e in tool_events] == ["药物相互作用查询", "检索药品说明书"]
    assert [e["tool_name"] for e in tool_events] == [
        "query_drug_interaction", "retrieve_drug_knowledge"]
    assert all(e["status"] == COMPLETED for e in tool_events)
    assert all(len(e["evidence_ids"]) == 1 for e in tool_events)
    assert tool_events[0]["evidence"][0]["evidence_type"] == "drug_interaction"
    assert tool_events[1]["evidence"][0]["evidence_type"] == "drug_label"
    assert tool_events[1]["evidence"][0]["snapshot"]["drug"] == "布洛芬缓释胶囊"

    analysis = next(e for e in final if e["stage"] == "analysis")
    assert analysis["payload"]["tool_calls"] == 2
    verification = next(e for e in final if e["stage"] == "verification")
    assert verification["payload"]["citation_ok"] is True
    assert events[-1]["type"] == "done"

    # 不暴露原始 Thought / 工具输入输出全文到事件 detail
    for ev in _reasoning(events):
        blob = f"{ev.get('detail', '')} {ev.get('title', '')}"
        assert "Thought" not in blob


class _FailingToolExecutor:
    def __init__(self, **_kwargs):
        pass

    async def ainvoke(self, _payload, config=None):
        handler = (config or {})["callbacks"][0]
        handler.on_tool_start({"name": "query_drug_interaction"},
                              "布洛芬 阿司匹林", run_id="run-err")
        handler.on_tool_error(ValueError("工具炸了"), run_id="run-err")
        raise ValueError("agent crashed")


def test_agent_tool_error_records_failed_events(monkeypatch):
    monkeypatch.setattr(llm_provider, "build_llm", lambda _m: object())
    monkeypatch.setattr(llm_provider, "model_chain", lambda: ["fake-model"])
    monkeypatch.setattr(service, "create_react_agent", lambda *a, **k: object())
    monkeypatch.setattr(service, "AgentExecutor", _FailingToolExecutor)

    recorder = ReasoningRecorder(question="布洛芬和阿司匹林能一起吃吗？")
    events = _collect(_agent_stream(
        "布洛芬和阿司匹林能一起吃吗？", None, _FakeKB(), [], recorder))
    assert recorder.has_failed is True

    final = _final_by_sequence(events)
    tool = next(e for e in final if e["event_type"] == "tool")
    assert tool["status"] == FAILED
    assert "工具炸了" in tool["payload"]["error"]
    analysis = next(e for e in final if e["stage"] == "analysis")
    assert analysis["status"] == FAILED
    assert "agent crashed" in analysis["payload"]["error"]
    answer = next(e for e in final if e["stage"] == "answer")
    assert answer["status"] == FAILED
    assert events[-1]["type"] == "done"


# ---------------------------------------------------------------
# 5. 低置信度 / 检索异常 / 持久化降级
# ---------------------------------------------------------------
def test_low_confidence_updates_retrieval_to_warning(monkeypatch):
    monkeypatch.setattr(service, "get_knowledge_base", lambda: _LowRelevanceKB())
    events = _collect(answer_stream("布洛芬的用法用量是什么？", online=True))
    assert _stage_statuses(events) == {
        "understanding": COMPLETED,
        "retrieval": WARNING,
        "safety": COMPLETED,
        "verification": SKIPPED,
        "answer": COMPLETED,
    }
    # 检索事件被原地更新（同 id）：completed → warning
    retrieval_lifecycles = {}
    for ev in _reasoning(events):
        if ev["stage"] == "retrieval":
            retrieval_lifecycles.setdefault(ev["id"], []).append(ev["status"])
    assert list(retrieval_lifecycles.values()) == [[COMPLETED, WARNING]]
    retrieval = next(
        e for e in _final_by_sequence(events) if e["stage"] == "retrieval")
    assert retrieval["payload"]["insufficient_evidence"] is True
    assert events[-1]["no_match"] is True


def test_retrieval_failure_records_error_event(reasoning_db, monkeypatch):
    monkeypatch.setattr(service, "get_knowledge_base", lambda: _FailingKB())
    cid = ch.create_conversation("anon_owner_retrieval_0001")
    events = _collect(answer_stream(
        "布洛芬的用法用量是什么？", online=False, conversation_id=cid))

    final = _final_by_sequence(events)
    retrieval = next(e for e in final if e["stage"] == "retrieval")
    assert retrieval["status"] == FAILED
    assert retrieval["event_type"] == "error"
    assert "index broken" in retrieval["payload"]["error"]
    answer = next(e for e in final if e["stage"] == "answer")
    assert answer["status"] == FAILED
    assert any(e["type"] == "error" for e in events)
    done = events[-1]
    assert done["type"] == "done" and done["path"] == "error"
    trace = ReasoningRepository().get_trace(done["trace_id"])
    assert trace["status"] == "failed"
    assert any(e["status"] == FAILED for e in trace["events"])


class _BrokenRepository:
    """模拟数据库不可用：所有写入都抛异常。"""

    def __init__(self, *_args, **_kwargs):
        pass

    def __getattr__(self, _name):
        def _boom(*_args, **_kwargs):
            raise RuntimeError("db down")
        return _boom


def test_persistence_failure_does_not_break_qa(reasoning_db, monkeypatch):
    monkeypatch.setattr(recorder_mod, "ReasoningRepository", _BrokenRepository)
    monkeypatch.setattr(service, "get_knowledge_base", lambda: _FakeKB())
    cid = ch.create_conversation("anon_owner_degrade_0001")
    events = _collect(answer_stream(
        "布洛芬的用法用量是什么？", online=False, conversation_id=cid))

    assert any(e["type"] == "token" for e in events)
    assert _stage_statuses(events)["answer"] == COMPLETED
    done = events[-1]
    assert done["type"] == "done"
    assert "免责声明" in done["answer"]
    # 不能伪装成记录成功
    assert done["reasoning_persisted"] is False
    assert done["trace_id"] and done["message_id"]
    # 真实库里没有这条轨迹
    assert ReasoningRepository().get_trace(done["trace_id"]) is None


def test_done_includes_duration_and_completed_status(reasoning_db):
    cid = ch.create_conversation("anon_owner_duration_0001")
    events = _collect(answer_stream("胸痛怎么办？", conversation_id=cid))
    done = events[-1]
    assert done["type"] == "done"
    assert done["reasoning_status"] == "completed"
    assert isinstance(done["reasoning_duration_ms"], int)
    assert done["reasoning_duration_ms"] >= 0

    trace = ReasoningRepository().get_trace(done["trace_id"])
    assert trace is not None
    assert trace["duration_ms"] == done["reasoning_duration_ms"]


def test_failed_done_reports_failed_reasoning_status(reasoning_db, monkeypatch):
    monkeypatch.setattr(service, "get_knowledge_base", lambda: _FailingKB())
    cid = ch.create_conversation("anon_owner_duration_0002")
    events = _collect(answer_stream(
        "布洛芬的用法用量是什么？", online=False, conversation_id=cid))
    done = events[-1]
    assert done["type"] == "done" and done["path"] == "error"
    assert done["reasoning_status"] == "failed"
    assert isinstance(done["reasoning_duration_ms"], int)
    trace = ReasoningRepository().get_trace(done["trace_id"])
    assert trace is not None and trace["status"] == "failed"
    assert trace["duration_ms"] == done["reasoning_duration_ms"]
