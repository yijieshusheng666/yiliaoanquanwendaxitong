"""药名、剂型、意图和最终引用应在同一条链路上保持一致。"""
import pytest
from langchain_core.documents import Document

from app.core.citation_guard import validate_citations
from app.core.dual_form import render_dual_form
from app.core.offline import offline_answer, pick_section
from app.core.retrieval import KnowledgeBase, _l2_to_cosine
from app.core.service import _retrieve_for_answer, classify_interaction


def doc(drug, section, text="测试资料正文"):
    return Document(page_content=text, metadata=dict(drug=drug, section=section, text=text))


class Index:
    docs = [doc(n, s) for n in ("复方阿司匹林片", "阿司匹林肠溶片", "布洛芬片",
                                 "布洛芬缓释胶囊", "测试药胶囊")
            for s in ("贮藏", "用法用量", "不良反应", "药物相互作用")]

    def get(self, include, where=None):
        ds = [d for d in self.docs if not where or d.metadata["drug"] in where["drug"]["$in"]]
        return dict(metadatas=[d.metadata for d in ds], documents=[d.page_content for d in ds])


@pytest.fixture
def kb():
    kb = KnowledgeBase.__new__(KnowledgeBase)
    kb.db = Index()
    return kb


def test_exact_form_and_multiple_sections(kb):
    assert pick_section("副作用") == "不良反应"
    assert pick_section("相互作用") == "药物相互作用"
    docs = kb.search("布洛芬缓释胶囊的用法和副作用", k=3)
    assert [(d.metadata["drug"], d.metadata["section"]) for d in docs] == [
        ("布洛芬缓释胶囊", "用法用量"), ("布洛芬缓释胶囊", "不良反应")]
    assert {d.metadata["drug"] for d in kb.search("复方阿司匹林片怎么吃")} == {"复方阿司匹林片"}
    assert kb.search("测试药怎么保存")[0].metadata["drug"] == "测试药胶囊"


def test_two_drugs_before_two_forms(kb):
    ds = kb.search("布洛芬和阿司匹林能一起吃吗", k=2)
    assert len(ds) == 2
    assert "阿司匹林肠溶片" in [d.metadata["drug"] for d in ds]
    assert all(d.metadata["section"] == "药物相互作用" for d in ds)


@pytest.mark.parametrize("q", ["布洛芬滴眼液怎么用", "阿莫西林胶囊的禁忌", "火星灵丹片怎么吃",
                               "那它有什么副作用？", "布洛芬片的禁忌"])
def test_missing_evidence_does_not_substitute(kb, q):
    assert kb.search(q, 3) == []


def test_followup_scope(kb):
    history = [{"role": "user", "content": "测试药胶囊怎么用"},
               {"role": "assistant", "content": "布洛芬片"}]
    assert kb.catalog.resolve("那它有什么副作用？", history).startswith("测试药胶囊")
    assert kb.catalog.resolve("布洛芬片怎么保存", history) == "布洛芬片怎么保存"
    assert kb.catalog.resolve("火星灵丹片怎么吃", history) == "火星灵丹片怎么吃"
    history[0]["content"] = "阿司匹林和布洛芬能同服吗"
    assert kb.catalog.resolve("那它怎么吃", history) == "那它怎么吃"
    assert not classify_interaction("布洛芬片有什么副作用", history)[0]
    assert not classify_interaction("阿司匹林和布洛芬有哪些副作用")[0]


def test_partial_interaction_coverage_keeps_only_available_label(kb):
    docs = kb.search("布洛芬片和氯吡格雷能同时服用吗？")
    assert [d.metadata["drug"] for d in docs] == ["布洛芬片"]
    assert docs[0].metadata["section"] == "药物相互作用"


def test_dose_requires_unambiguous_form_and_followup_keeps_exact_name(kb, monkeypatch):
    _, docs, clarification = _retrieve_for_answer(kb, "布洛芬一次吃多少", [], 3, False, False)
    assert not docs and "布洛芬片" in clarification and "布洛芬缓释胶囊" in clarification
    history = [{"role": "user", "content": "布洛芬片怎么保存"}]
    monkeypatch.setattr(kb, "top_relevance", lambda _: 0.8)
    resolved, docs, clarification = _retrieve_for_answer(kb, "那怎么吃？", history, 3, False, False)
    assert resolved.startswith("布洛芬片") and not clarification
    assert [d.metadata["drug"] for d in docs] == ["布洛芬片"]


def test_long_section_does_not_displace_other_intents(kb, monkeypatch):
    extra = doc("测试药胶囊", "贮藏", "章节的后一块")
    extra.metadata["chunk_index"] = 4
    monkeypatch.setattr(kb.db, "docs", [extra] + kb.db.docs)
    docs = kb.search("测试药胶囊怎么保存和服用", k=2)
    assert [d.metadata["section"] for d in docs] == ["贮藏", "用法用量"]
    assert docs[0].page_content != extra.page_content


def test_squared_distance_and_no_phantom_citations():
    assert _l2_to_cosine(0.4) == pytest.approx(0.8)
    for ddi in (True, False):
        answer, sources = offline_answer("问题", [], [], ddi)
        assert not sources and "[1]" not in answer


def test_offline_references_match_selected_text_and_drug():
    a = doc("布洛芬片", "不良反应", "甲资料。")
    b = doc("布洛芬缓释胶囊", "不良反应", "乙资料。")
    answer, sources = offline_answer("布洛芬的副作用", [a, a, b], [], False)
    assert [s["text"] for s in sources] == ["甲资料。", "乙资料。"]
    assert "布洛芬缓释胶囊" in answer and "[2]" in answer
    assert validate_citations(answer, sources)["ok"]


def test_no_verification_badge_when_answer_omits_citation():
    result = validate_citations("测试药片资料。", [{"drug": "测试药片"}])
    assert not result["ok"] and result["warnings"]


def test_symptoms_are_not_displayed_as_a_personal_prescription():
    answer, sources = offline_answer("头疼怎么办", [doc("测试药片", "适应症", "头痛。")], [], False)
    assert "无法判断" in answer.split("## 测试药片")[0]
    assert validate_citations(answer, sources)["ok"]


def test_organize_without_false_risk_or_lost_details():
    forms = render_dual_form("需核对剂型。\n## 禁忌\n资料中未说明。\n## 用法\n请补充规格。")
    for form in forms.values():
        assert not form["risk_level"]
        text = "".join(b["text"] for b in form["blocks"])
        for word in ("需核对剂型", "资料中未说明", "请补充规格"):
            assert text.count(word) == 1
    lay = render_dual_form("## 禁忌\n第一段\n## 结论\n第二段")["lay"]
    assert lay["blocks"][0]["text"] == "第二段"
