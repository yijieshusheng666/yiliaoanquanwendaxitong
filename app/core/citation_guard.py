"""引用合法性校验：三层验证（P1-03）。

1. 结构验证：引用编号必须在来源范围内；来源带 source_id 时校验其存在；
2. 相关性验证：被引用来源的药品名必须能在回答中锚定（旧有规则），
   并按结论类型（剂量/禁忌/相互作用）要求来源包含对应章节证据；
3. 事实支持验证：结论句与来源原文需有实际词面重叠（去掉药名本身后仍需有证据词重合），
   避免“药名相同即通过”的假引用。

返回结构化结果，供流式 done 事件的 citation 字段、推理事件与审计日志消费。
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

from app.core.interaction_db import short_name

_CITE_RE = re.compile(r"\[(\d+)\]")
_SENTENCE_SPLIT_RE = re.compile(r"[。\n；;!?！？]")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u4e00-\u9fff]+")
_DOSAGE_RE = re.compile(r"(一次|一日|每日|每次|剂量|用量|mg|毫克|毫升|ml|片|粒)")
_CONTRA_RE = re.compile(r"(禁忌|禁用|慎用|孕妇|哺乳|儿童|过敏|不良反应)")
_INTERACTION_RE = re.compile(r"(同服|联用|合用|相互作用|一起吃|同时服用)")
# 建议/安全提示属于基于风险证据的综合建议，不要求与原文逐词重合
_ADVICE_RE = re.compile(r"(建议|不建议|避免|慎用|禁用|不宜|遵医嘱|咨询|注意|就医)")
_DOSAGE_SUPPORT_RE = re.compile(
    r"(用法用量|一次|一日|每日|每次|剂量|用量|mg|毫克|毫升|ml|片|粒)")
_CONTRA_SUPPORT_RE = re.compile(
    r"(禁忌|禁用|慎用|孕妇|哺乳|儿童|过敏|特殊人群|注意事项|不良反应)")
_INTERACTION_SUPPORT_RE = re.compile(
    r"(相互作用|合用|联用|同服|同时服用|一起吃|风险|禁忌|注意事项)")

_STOP_BIGRAMS = {
    "患者", "建议", "可以", "需要", "注意", "以及", "如果", "但是", "因为",
    "所以", "进行", "相关", "情况", "使用", "药物", "用药", "治疗", "症状",
    "本品", "可能", "应当", "应该", "避免", "提示", "说明", "明确", "必须",
}


def extract_cite_numbers(answer: str) -> List[int]:
    """抽取回答中出现的全部引用编号（不去重，保持出现顺序语义）。"""
    return [int(x) for x in _CITE_RE.findall(answer or "")]


def _drug_in_answer(drug: str, answer: str) -> bool:
    if not drug:
        return False
    if drug in answer:
        return True
    short = short_name(drug)
    return bool(short) and short in answer


def _bigrams(text: str) -> set:
    """中文按字符 bigram、英文数字按整词切分，用于确定性词面重叠检查。"""
    result = set()
    for token in _TOKEN_RE.findall(text or ""):
        if token[0].isascii():
            if len(token) >= 2:
                result.add(token.lower())
            continue
        if len(token) == 1:
            result.add(token)
            continue
        for i in range(len(token) - 1):
            result.add(token[i:i + 2])
    return result


def _source_support_text(source: Dict) -> str:
    return " ".join(str(source.get(k, "") or "") for k in (
        "drug", "title", "section", "text", "snippet", "content"))


def _source_has_evidence_metadata(source: Dict) -> bool:
    """来源是否带唯一 source_id（新证据体系）。"""
    return bool(str(source.get("source_id", "") or "").strip())


def _category_support(claim: str, source: Dict) -> Tuple[bool, str]:
    text = _source_support_text(source)
    section = str(source.get("section", "") or "")
    if _DOSAGE_RE.search(claim):
        if not (_DOSAGE_SUPPORT_RE.search(text) or "用法用量" in section):
            return False, "剂量/用法结论缺少用法用量来源支持"
    if _CONTRA_RE.search(claim):
        if not (_CONTRA_SUPPORT_RE.search(text) or
                any(k in section for k in ("禁忌", "特殊人群", "注意事项", "不良反应"))):
            return False, "禁忌/特殊人群结论缺少对应章节来源支持"
    if _INTERACTION_RE.search(claim):
        if not (_INTERACTION_SUPPORT_RE.search(text) or
                "相互作用" in section):
            return False, "相互作用结论缺少相互作用/风险来源支持"
    return True, ""


def _fact_support(claim: str, source: Dict) -> bool:
    """结论句与来源原文的事实支持检查（词面重叠，剔除药名本身）。"""
    clean_claim = _CITE_RE.sub("", claim or "").strip()
    if not clean_claim:
        return True
    if _ADVICE_RE.search(clean_claim):
        return True
    claim_bigrams = _bigrams(clean_claim)
    if not claim_bigrams:
        return True
    src_bigrams = _bigrams(_source_support_text(source))
    if not src_bigrams:
        return False
    drug_bigrams = _bigrams(
        f"{source.get('drug', '')} {source.get('title', '')}")
    core = (claim_bigrams - drug_bigrams) - _STOP_BIGRAMS
    if core:
        return bool(core & src_bigrams)
    return bool(claim_bigrams & src_bigrams)


def _claims_with_citations(answer: str) -> List[Tuple[str, List[int]]]:
    claims = []
    for piece in _SENTENCE_SPLIT_RE.split(answer or ""):
        nums = extract_cite_numbers(piece)
        if nums:
            claims.append((piece, nums))
    return claims


def validate_citations(answer: str, sources: List[dict]) -> Dict:
    """校验回答引用与来源的一致性（结构 + 相关性 + 事实支持）。

    返回字段：
      ok              是否通过（True=可溯源且受到来源支持）
      cited           回答中出现的不重复引用编号（升序）
      out_of_range    越界编号列表
      missing_anchor  在界内但药品名无法在回答中锚定的编号列表
      sources_empty   sources 为空但回答仍带引用时置 True
      unsupported     在界内且药名锚定，但缺少相关性/事实支持的编号列表
      warnings        未通过项的说明
    """
    cited = sorted(set(extract_cite_numbers(answer)))
    n_sources = len(sources or [])

    out_of_range = [n for n in cited if n < 1 or n > n_sources]
    missing_anchor: List[int] = []
    warnings: List[str] = []

    for n in cited:
        if n < 1 or n > n_sources:
            continue
        src = sources[n - 1]
        if not _drug_in_answer(src.get("drug", ""), answer):
            missing_anchor.append(n)
            continue
        # 结构校验：带 source_id 字段的来源必须是非空值
        if "source_id" in src and not _source_has_evidence_metadata(src):
            missing_anchor.append(n)
            warnings.append(f"来源 [{n}] 缺少有效 source_id")

    unsupported: List[int] = []
    if not out_of_range and n_sources:
        for claim, nums in _claims_with_citations(answer):
            for n in nums:
                if n < 1 or n > n_sources or n in missing_anchor or n in unsupported:
                    continue
                src = sources[n - 1]
                ok_cat, reason = _category_support(claim, src)
                if not ok_cat:
                    unsupported.append(n)
                    warnings.append(f"引用 [{n}]：{reason}")
                    continue
                if not _fact_support(claim, src):
                    unsupported.append(n)
                    warnings.append(f"引用 [{n}]：结论句与来源原文缺少可核实的词面支持")
    unsupported = sorted(set(unsupported))

    sources_empty = bool(cited) and n_sources == 0
    missing_citation = bool(n_sources) and not cited
    if missing_citation:
        warnings.append("检索到了来源，但回答未标注可核验的引用编号")
    ok = (not missing_citation and not out_of_range and not missing_anchor and not sources_empty
          and not unsupported)
    return {
        "ok": ok,
        "cited": cited,
        "out_of_range": out_of_range,
        "missing_anchor": missing_anchor,
        "sources_empty": sources_empty,
        "unsupported": unsupported,
        "warnings": warnings,
    }
