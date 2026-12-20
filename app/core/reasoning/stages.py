"""用户可见的推理阶段定义。"""
STAGES = {
    "understanding": "问题理解",
    "retrieval": "知识检索",
    "safety": "安全检查",
    "analysis": "证据分析",
    "verification": "答案验证",
    "answer": "生成回答",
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
