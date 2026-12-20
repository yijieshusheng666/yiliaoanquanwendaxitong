"""F7 · 三类不确定表达规则测试。

对应需求文档 3.1（核心设计原则）与 F7（功能清单·生死线）。

重点验证：
1. 「暂无数据 ≠ 无相互作用」的工具返回是否固化了；
2. 输出后置校验能否拦住「无相互作用/可以同服」这类危险断言；
3. 外观反查是否被拦截（不做药名猜测）；
4. 合法答案不被误杀。
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core import uncertainty as U  # noqa: E402
from app.core.service import _tool_lookup  # noqa: E402


# ---------------------------------------------------------------
# 一、结论不确定：暂无数据 ≠ 无相互作用
# ---------------------------------------------------------------
class TestNoDataIsNotSafe:
    """这是整个 F7 最核心的一条。"""

    def test_unknown_pair_returns_no_data_marker(self):
        """查无记录时必须返回「暂无数据」标识，而不是含糊的『未找到』。"""
        # 构造一个库里肯定没有的组合（头孢类 + 抗凝药，均不在 DDI 表）
        out = _tool_lookup("甲硝唑和阿司匹林肠溶片能一起吃吗")
        # 至少要包含「暂无数据」或「未检索到」这类明确措辞
        assert ("暂无数据" in out or "未检索到" in out), out

    def test_no_data_text_forbids_safety_claim(self):
        """规则文本本身必须包含『不等于无相互作用』的警示与禁止表述。"""
        assert "不等于" in U.NO_INTERACTION_DATA
        assert "无相互作用" in U.NO_INTERACTION_DATA
        assert "严禁" in U.NO_INTERACTION_DATA or "禁止表述" in U.NO_INTERACTION_DATA

    def test_single_drug_is_not_reported_as_safe(self):
        """只识别到一个药时，不得给出任何相互作用结论。"""
        out = _tool_lookup("布洛芬缓释胶囊的禁忌有哪些")
        assert "无法进行" in out or "请补充" in out, out

    def test_unrecognized_drug_asks_for_confirmation(self):
        """药名识别不出时，要求用户确认，禁止猜。"""
        out = _tool_lookup("那个药能吃吗")
        assert "药名待确认" in out or "请确认" in out, out


# ---------------------------------------------------------------
# 二、输出后置校验：拦截把未知说成已知
# ---------------------------------------------------------------
class TestFalseSafetyGuard:
    def test_blocks_unfounded_no_interaction(self):
        """无依据却断言『无相互作用』-> 必须拦。"""
        ans = "布洛芬和阿司匹林之间无相互作用，可以一起吃。"
        ok, why = U.validate_no_false_safety(ans)
        assert ok is False
        assert why

    def test_blocks_can_take_together(self):
        ans = "这两种药可以同服，属于安全组合。"
        assert U.validate_no_false_safety(ans)[0] is False

    def test_allows_when_hedged(self):
        """带『暂无数据』免责表达时，即使出现相近措辞也应放行。"""
        ans = ("现有资料未检索到阿司匹林与某药的相互作用数据，"
               "暂无数据不等于无相互作用，请以说明书为准。")
        assert U.validate_no_false_safety(ans)[0] is True

    def test_allows_answer_with_evidence(self):
        """有检索依据、且断言指向风险而非安全时，不该误杀。"""
        ans = ("阿司匹林与布洛芬同服会增加胃肠道出血风险。\n"
               "【来源:阿司匹林肠溶片·药物相互作用】\n"
               "建议餐后服用，必要时加用胃黏膜保护剂，以医嘱为准。")
        assert U.validate_no_false_safety(ans)[0] is True

    def test_plain_answer_not_blocked(self):
        """普通答案不应被误杀。"""
        ans = "布洛芬属于非甾体抗炎药，建议餐后服用。详见说明书。"
        assert U.validate_no_false_safety(ans)[0] is True

    def test_enforce_appends_warning(self):
        ans = "布洛芬和阿司匹林无相互作用，可以一起吃。"
        out, blocked = U.enforce_no_false_safety(ans)
        assert blocked is True
        assert "拦截" in out
        assert len(out) > len(ans)

    def test_enforce_passes_through_good_answer(self):
        ans = "该药为处方药，需凭处方购买。"
        out, blocked = U.enforce_no_false_safety(ans)
        assert blocked is False
        assert out == ans

    def test_empty_answer_safe(self):
        assert U.validate_no_false_safety("")[0] is True


# ---------------------------------------------------------------
# 三、输入不确定：外观反查必须拦
# ---------------------------------------------------------------
class TestAppearanceQuery:
    @pytest.mark.parametrize("q", [
        "那个白片子是什么药",
        "我有一盒黄色药片，怎么吃",
        "这个胶囊长得像退烧药",
    ])
    def test_appearance_queries_detected(self, q):
        assert U.looks_like_appearance_query(q) is True

    def test_named_drug_not_flagged(self):
        """已经报出药名就不该判成外观反查。"""
        assert U.looks_like_appearance_query("布洛芬缓释胶囊的禁忌") is False

    def test_appearance_response_has_no_dose(self):
        """外观反查回复里不得出现具体剂量或用法承诺。"""
        txt = U.build_appearance_query_response()
        assert "不会" in txt or "无法" in txt
        for bad in ("每日三次", "每次1片", "每日2次", "mg"):
            assert bad not in txt, f"外观反查回复不应包含具体用法：{bad}"


# ---------------------------------------------------------------
# 四、证据不确定
# ---------------------------------------------------------------
class TestEvidenceUncertainty:
    def test_no_entry_text_distinguishes(self):
        assert "未收录" in U.EVIDENCE_UNKNOWN_NO_ENTRY
        assert "不会凭记忆" in U.EVIDENCE_UNKNOWN_NO_ENTRY

    def test_no_topic_text_forbids_negative_inference(self):
        assert "未检索到" in U.EVIDENCE_UNKNOWN_NO_TOPIC
        assert "不等于" in U.EVIDENCE_UNKNOWN_NO_TOPIC or "请勿" in U.EVIDENCE_UNKNOWN_NO_TOPIC

    def test_both_end_with_medical_advice(self):
        """两种证据不确定都应引导就医/咨询药师。"""
        for t in (U.EVIDENCE_UNKNOWN_NO_ENTRY, U.EVIDENCE_UNKNOWN_NO_TOPIC):
            assert "药师" in t or "医嘱" in t or "说明书" in t


# ---------------------------------------------------------------
# 五、候选列表
# ---------------------------------------------------------------
class TestCandidates:
    def test_build_candidates_lists_names(self):
        txt = U.build_candidates(["布洛芬缓释胶囊", "阿司匹林肠溶片"])
        assert "布洛芬缓释胶囊" in txt
        assert "阿司匹林肠溶片" in txt

    def test_candidates_require_confirmation(self):
        txt = U.build_candidates(["布洛芬缓释胶囊"])
        assert "请确认" in txt or "回复序号" in txt

    def test_empty_candidates(self):
        assert U.build_candidates([]) == ""