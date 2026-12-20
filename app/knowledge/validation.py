"""统一知识文档校验（P2-07）：单文件与批量导入共用同一套规则。"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

from app.core.ingestion import SECTION_RE

# 标准章节白名单：录入非白名单章节仅告警不阻断
SECTION_WHITELIST = {
    "成分", "性状", "适应症", "用法用量", "不良反应", "禁忌", "注意事项",
    "特殊人群用药", "孕妇及哺乳期妇女用药", "儿童用药", "老年用药",
    "药物相互作用", "药物过量", "药物相容性", "贮藏", "有效期",
    "人工审核补充",  # 反馈回流产生的章节
}
REQUIRED_SECTIONS = ("适应症", "用法用量")
_DDI_BODY_RE = re.compile(r"【药物相互作用】([\s\S]*?)(?=【|$)")
DDI_RISK_RE = re.compile(r"（\s*风险\s*[：:]\s*(高|中|低)\s*）")
_INVALID_NAME_RE = re.compile(r'[/\\:*?"<>|]')

DOC_TEMPLATE = (
    "【适应症】用于敏感菌引起的感染，如呼吸道感染、泌尿道感染等。\n"
    "【用法用量】成人一次0.5g，一日3次，饭后服用。\n"
    "【不良反应】常见恶心、腹泻、皮疹；偶见过敏反应。\n"
    "【禁忌】对本品任一成分过敏者禁用。\n"
    "【注意事项】肝肾功能不全者慎用；服用期间避免饮酒。\n"
    "【特殊人群用药】孕妇慎用；哺乳期妇女用药期间暂停哺乳。\n"
    "【药物相互作用】甲硝唑胶囊（风险：中）：合用增强抗菌谱但增加胃肠道反应。；"
    "丙磺舒片（风险：中）：抑制肾小管排泄，延长血药浓度。；"
    "华法林钠片（风险：高）：增强抗凝作用，需监测INR。\n"
    "【贮藏】密封，置阴凉干燥处保存。\n"
)


def sanitize_document_name(name: str) -> str:
    name = (name or "").strip()
    if not name or ".." in name:
        return ""
    name = _INVALID_NAME_RE.sub("", name)
    return name if 1 <= len(name) <= 64 else ""


def validate_required_sections(content: str) -> List[str]:
    names = SECTION_RE.findall(content or "")
    errors: List[str] = []
    if not names:
        errors.append("未识别到任何【章节】标记，请按标准模板使用 【章节名】内容 格式")
    if (content or "").count("【") != (content or "").count("】"):
        errors.append("【】数量不匹配，存在未闭合的章节标记")
    for req in REQUIRED_SECTIONS:
        if req not in names:
            errors.append(f"缺少必填章节 【{req}】")
    return errors


def validate_drug_name(name: str) -> List[str]:
    return [] if sanitize_document_name(name) else ["药品名不合法（1-64 位，仅中英文/数字/下划线/连字符）"]


def validate_ddi_annotations(content: str) -> List[str]:
    warnings: List[str] = []
    body_match = _DDI_BODY_RE.search(content or "")
    if body_match and (body := body_match.group(1).strip()):
        for entry in re.split(r"[。；]", body):
            entry = entry.strip()
            if entry and not DDI_RISK_RE.search(entry):
                warnings.append(
                    f"药物相互作用条目「{entry[:16]}…」缺少（风险：高/中/低）标注")
    return warnings


def validate_content_size(content: str, max_chars: int = 50000) -> List[str]:
    if not (content or "").strip():
        return ["内容不能为空"]
    if len(content) > max_chars:
        return [f"内容过长（超过 {max_chars} 字符）"]
    return []


def validate_doc_content(content: str) -> Tuple[List[str], List[str]]:
    """返回 (errors, warnings)，与原管理后台校验接口保持一致。"""
    content = content or ""
    errors = validate_required_sections(content)
    warnings: List[str] = []
    for sname in SECTION_RE.findall(content):
        if sname not in SECTION_WHITELIST:
            warnings.append(f"章节 【{sname}】 不在标准白名单内，请核实命名")
    warnings.extend(validate_ddi_annotations(content))
    return errors, warnings


def analyze_doc_completeness(content: str) -> Dict[str, object]:
    present = [s for s in SECTION_RE.findall(content or "") if s in SECTION_WHITELIST]
    present_set = set(present)
    required_missing = [s for s in REQUIRED_SECTIONS if s not in present_set]
    optional_missing = sorted(
        s for s in SECTION_WHITELIST
        if s not in present_set and s not in REQUIRED_SECTIONS and s != "人工审核补充")
    return {"present": present,
            "missing_required": required_missing,
            "missing_optional": optional_missing,
            "complete": not required_missing}


def validate_knowledge_document(name: str, content: str) -> Dict[str, object]:
    """知识入库统一校验入口（单文件/批量/CLI 导入共用）。"""
    errors: List[str] = []
    errors.extend(validate_drug_name(name))
    errors.extend(validate_required_sections(content))
    errors.extend(validate_content_size(content))
    warnings: List[str] = []
    for sname in SECTION_RE.findall(content or ""):
        if sname not in SECTION_WHITELIST:
            warnings.append(f"章节 【{sname}】 不在标准白名单内，请核实命名")
    warnings.extend(validate_ddi_annotations(content))
    # errors 去重保持顺序
    seen = set()
    deduped = []
    for e in errors:
        if e not in seen:
            seen.add(e)
            deduped.append(e)
    return {"valid": not deduped, "errors": deduped, "warnings": warnings,
            "completeness": analyze_doc_completeness(content)}
