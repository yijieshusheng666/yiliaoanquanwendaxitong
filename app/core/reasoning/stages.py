"""用户可见的推理阶段定义。"""
STAGES = {
    "understanding": "问题理解",
    "classification": "问题分类",
    "retrieval": "医学知识检索",
    "analysis": "医学信息分析",
    "tool": "医学工具调用",
    "safety": "医疗安全检查",
    "verification": "引用与安全核验",
    "answer": "答案生成",
}


def reasoning_event(
    stage: str,
    status: str,
    detail: str = "",
    **extra,
) -> dict:
    """生成统一的推理 SSE 事件。"""
    return {
        "type": "reasoning",
        "stage": stage,
        "status": status,
        "title": STAGES.get(stage, stage),
        "detail": detail,
        **extra,
    }
