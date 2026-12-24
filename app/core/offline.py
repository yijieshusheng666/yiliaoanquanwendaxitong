"""离线确定性回答器：未配置 LLM_API_KEY 时使用。

用于：① 无密钥环境下完整演示全流程；② 评测脚本跑指标（不依赖 API）。
回答完全由检索结果与相互作用数据库拼装，天然可溯源、可复现。

逐条选择原文、生成证据并分配连续编号。未命中时不附带引用。
"""
from __future__ import annotations

import re
from typing import Dict, List

from app.config import DISCLAIMER
from app.core.interaction_db import risk_text, short_name
from app.core.query_intent import target_sections
from app.medical.evidence_engine import build_evidence_item


def pick_section(question: str) -> str | None:
    return next(iter(target_sections(question)), None)


def _cited(text: str, number: int) -> str:
    """引用紧跟原文末句，留在句号以内，供逐句校验。"""
    body = text.rstrip("。！？；")
    return f"{body}[{number}]{text[len(body):]}"


def offline_answer(question: str, docs: List, hits: List[Dict], is_interaction: bool):
    """仅对展示的证据编号，编号与 sources 下标一一对应。"""
    sources = []
    lines = ["## 结论"]
    if is_interaction:
        if not hits:
            lines.append("未检索到该组合的相互作用记录，无法判断能否合用。缺少记录不代表安全，请咨询医生或药师。")
        else:
            lines.append("以下按成分匹配相互作用记录，数据库中的剂型可能与提问不同。")
        for r in sorted(hits, key=lambda hit: {"高": 0, "中": 1}.get(hit["risk_level"], 2)):
            drug = f"{r['drug_a']} / {r['drug_b']}"
            text = f"{risk_text(r['risk_level'])}。{r['description']}"
            sources.append(build_evidence_item(
                drug=drug, section="药物相互作用数据库", text=text,
                title="药物相互作用数据库", source_type="ddi_database"))
            lines.append(_cited(f"{drug}：{text}", len(sources)))
        if hits:
            lines.append("仅列出数据库中已收录的药物组合，未列出不代表安全。")
    else:
        if any(d.metadata.get("source_type") == "third_party_leaflet" for d in docs):
            lines.append("以下含第三方整理的说明书摘录，未经医学审核。风险标签由规则生成，请核对正式说明书。")
        sections = target_sections(question)
        # 对没有明确药品的症状查询，先说明证据边界，再列出可核对的原文。
        symptom_query = bool(docs) and all(d.metadata.get("section") == "适应症" for d in docs) and not any(
            short_name(d.metadata["drug"]) in question for d in docs)
        if symptom_query:
            lines.append("仅凭当前症状无法判断哪种药适合您。请补充症状持续时间、年龄和正在使用的药物。")
        shown = set()
        for d in docs:
            meta = d.metadata
            drug, section = meta["drug"], meta.get("section", "")
            text = (meta.get("text") or d.page_content).strip()
            if not text or (drug, section, text) in shown:
                continue
            if sections and section not in sections:
                continue
            shown.add((drug, section, text))
            sources.append(build_evidence_item(
                drug=drug, section=section, text=text, chunk_id=meta.get("chunk_id") or None,
                source_type=meta.get("source_type"), url=meta.get("source_url")))
            if len(sources) > 1 or symptom_query:
                lines.append(f"\n## {drug} · {section}")
            prefix = f"{drug}【{section}】" if len(sources) == 1 and not symptom_query else ""
            lines.append(_cited(prefix + text, len(sources)))
            if len(sources) >= max(3, len(sections)):
                break
        if not sources:
            lines.append("现有资料中未找到直接依据，请提供药品全名、剂型和规格。")
        else:
            missing = [s for s in sections if not any(src["section"] == s for src in sources)]
            if missing:
                lines.append(f"\n## 资料不足\n本次未获取到{'、'.join(missing)}的直接依据。")
    return "\n".join(lines) + DISCLAIMER, sources


def extract_citations(text: str) -> List[int]:
    """从回答文本中提取引用编号 [n]。"""
    return [int(x) for x in re.findall(r"\[(\d+)\]", text)]
