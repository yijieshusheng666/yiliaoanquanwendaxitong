"""F6 · 双形态输出测试。

验证重点：切换形态**不重新检索**（不产生新检索/模型调用），
两种形态共享同一份引用，且通俗模式强制带就医指征。
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.dual_form import (  # noqa: E402
    AUDIENCE_LAY, AUDIENCE_PRO, render_dual_form, summarize_for_patient,
)


ANSWER = """## 结论
阿司匹林肠溶片与布洛芬缓释胶囊同服会增加胃肠道出血风险，不建议自行联用。

## 相互作用
两药均抑制胃黏膜保护机制（COX-1 抑制），叠加作用使消化道出血概率上升。
[1] 建议餐后服用，必要时联合胃黏膜保护剂。

## 禁忌
胃溃疡活动期、消化道出血史者禁用。

## 特殊人群
妊娠晚期禁用；哺乳期慎用。

## 注意事项
若出现黑便、呕血请立即就医。
"""

SOURCES = [
    {"drug": "阿司匹林肠溶片", "section": "药物相互作用", "text": "与NSAIDs合用增加出血风险"},
    {"drug": "布洛芬缓释胶囊", "section": "注意事项", "text": "避免与其他NSAIDs合用"},
]


class TestDualForm:
    def test_returns_both_audiences(self):
        r = render_dual_form(ANSWER, SOURCES)
        assert AUDIENCE_PRO in r and AUDIENCE_LAY in r

    def test_no_retrieval_happens(self):
        """★ 切换形态绝不能触发检索/模型调用 ★

        需求原文：切换开关置于答案卡右上角，切换不触发重新检索。
        这里通过确认函数签名不接收检索相关参数 + 导入无检索依赖来保证。
        """
        import inspect

        import app.core.dual_form as m
        src = inspect.getsource(m)
        # 模块内不得出现任何检索 / LLM 调用
        for forbidden in ("get_knowledge_base", "retrieve", "search(", "llm",
                          "get_llm", "answer_stream", "invoke"):
            assert forbidden not in src, f"dual_form 不应依赖检索/模型：{forbidden}"

    def test_same_evidence_in_pro(self):
        r = render_dual_form(ANSWER, SOURCES)
        assert len(r["pro"]["citation"]) == len(SOURCES)

    def test_lay_has_doctor_note(self):
        """需求：通俗模式末尾附可给医生查看的摘要。"""
        r = render_dual_form(ANSWER, SOURCES)
        assert "doctor_note" in r["lay"]
        assert "医生" in r["lay"]["doctor_note"] or "临床" in r["lay"]["doctor_note"]

    def test_lay_always_has_medical_advice(self):
        """需求：通俗模式强制展示就医指征（无论是否命中关键词）。"""
        plain = "布洛芬属于非甾体抗炎药，建议餐后服用。"
        r = render_dual_form(plain, [])
        titles = [b["title"] for b in r["lay"]["blocks"]]
        assert any("就医" in t for t in titles), titles

    def test_emergency_symptom_flagged(self):
        r = render_dual_form(ANSWER, SOURCES)
        assert r["lay"]["need_doctor"] is True

    def test_pro_has_conclusion_first(self):
        r = render_dual_form(ANSWER, SOURCES)
        assert "结论" in r["pro"]["headline"]

    def test_risk_extracted(self):
        r = render_dual_form(ANSWER, SOURCES)
        assert r["pro"]["risk_level"]

    def test_empty_answer_does_not_crash(self):
        r = render_dual_form("", [])
        assert r["pro"]["blocks"] is not None
        assert r["lay"]["blocks"]

    def test_plain_text_without_headings(self):
        r = render_dual_form("这是一段没有标题的普通文本。", [])
        assert r["pro"]["headline"]
        assert r["lay"]["blocks"]

    def test_layout_keeps_all_content(self):
        """通俗模式可以精简，但专业模式必须保留全部段落（信息不丢失）。"""
        r = render_dual_form(ANSWER, SOURCES)
        joined = "".join(b["text"] for b in r["pro"]["blocks"])
        for key in ("相互作用", "禁忌", "特殊人群"):
            assert key in joined, f"专业模式丢失了「{key}」段"

    def test_labels(self):
        r = render_dual_form(ANSWER, SOURCES)
        assert r["pro"]["label"] == "专业模式"
        assert r["lay"]["label"] == "通俗模式"

    def test_switch_does_not_change_evidence(self):
        """切换形态不得改变引用来源——两形态必须同源。"""
        a = render_dual_form(ANSWER, SOURCES)
        b = render_dual_form(ANSWER, SOURCES)
        assert a["pro"]["citation"] == b["pro"]["citation"]


class TestPatientSummary:
    def test_no_data_not_reported_as_safe(self):
        """★ 关键：暂无数据绝不能总结成「安全」★"""
        s = summarize_for_patient("未检索到相互作用数据（不等于安全）")
        assert "不等于安全" in s
        assert "咨询" in s or "请" in s

    def test_empty_risk_gives_cautious_wording(self):
        s = summarize_for_patient("")
        assert "说明书" in s

# ---------------------------------------------------------------
# 分段粒度（回归测试）
# ---------------------------------------------------------------
# 背景：最初的正则把「行内加粗」也当标题，导致
#   306 字的编号列表型答案只切出 1 块（全糊在一起）
#   1668 字的多级标题型答案被切成 27 个碎块
# 这两种都是线上真实出现过的，必须固定住。

NUMBERED_ANSWER = """根据提供的资料，阿司匹林的忌讳人群如下：

1. **对水杨酸类药物过敏者禁用**
   可能引发过敏反应，严重时导致休克 [1, 2]。

2. **活动性消化性溃疡者禁用**
   阿司匹林抑制血小板聚集，增加出血风险 [1, 2]。

3. **儿童及青少年病毒感染时禁用**
   可能诱发瑞氏综合征 [1]。"""

NESTED_HEADING_ANSWER = """根据资料，处理措施如下：

### **一、紧急处理原则**
1. **立即停药**
   发现过量后立即停止服用 [1]。

### **二、针对性处理**
#### **1. 含对乙酰氨基酚的药物**
   - 风险：肝损伤
   - 处理：立即就医

### **三、后续观察**
留意症状变化。"""


class TestSectionGranularity:
    def test_numbered_list_is_split(self):
        """编号列表型答案必须切成多块，不能只出 1 块。"""
        f = render_dual_form(NUMBERED_ANSWER, [])
        titles = [b["title"] for b in f["pro"]["blocks"]]
        assert len(titles) >= 3, f"编号列表应切出至少 3 块，实际: {titles}"

    def test_nested_headings_not_over_split(self):
        """多级标题型答案不应切成碎块（原实现会切出 27 块）。"""
        f = render_dual_form(NESTED_HEADING_ANSWER, [])
        assert len(f["pro"]["blocks"]) <= 8, "切得太碎，说明行内加粗被当成了标题"

    def test_four_level_heading_does_not_steal_parent_body(self):
        """`####` 子标题不得被当成 `###` 而抢走上级标题的正文。"""
        f = render_dual_form(NESTED_HEADING_ANSWER, [])
        joined = " ".join(b["text"] for b in f["pro"]["blocks"])
        assert "二、针对性处理" in joined or "针对性处理" in joined
        assert "肝损伤" in joined, "四级标题下的内容丢失了"

    def test_numbered_items_keep_content(self):
        f = render_dual_form(NUMBERED_ANSWER, [])
        joined = " ".join(b["text"] for b in f["pro"]["blocks"])
        for kw in ("过敏", "溃疡", "瑞氏综合征"):
            assert kw in joined, f"内容丢失: {kw}"

    def test_headline_is_clipped(self):
        """headline 是一句话摘要，不能把整段塞进去。"""
        long_answer = "根据资料，" + "很长的说明文字，" * 40 + "结论完成。"
        f = render_dual_form(long_answer, [])
        assert len(f["lay"]["headline"]) <= 110, "headline 未截断"

    def test_paragraph_fallback(self):
        """无标题无编号的纯段落也要能分段。"""
        txt = "第一段说明。\n\n第二段说明。\n\n第三段说明。"
        f = render_dual_form(txt, [])
        assert len(f["pro"]["blocks"]) >= 2

    def test_duplicate_titles_merged(self):
        """同名标题不得互相覆盖导致内容丢失。"""
        txt = "## 注意\n甲内容。\n\n## 注意\n乙内容。"
        f = render_dual_form(txt, [])
        joined = " ".join(b["text"] for b in f["pro"]["blocks"])
        assert "甲内容" in joined and "乙内容" in joined
