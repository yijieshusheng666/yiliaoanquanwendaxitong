"""引用验证器（P1-03）：结构验证 + 相关性验证 + 事实支持验证。

委托 app.core.citation_guard 的确定性规则实现，供医疗安全内核各入口统一调用。
"""
from __future__ import annotations

from typing import Any, Dict, List

from app.core.citation_guard import validate_citations


def validate_answer_citations(answer: str, evidence: List[Dict[str, Any]]) -> Dict[str, Any]:
    """对回答中的 [n] 引用做三层校验并返回结构化结果。"""
    return validate_citations(answer, evidence or [])
