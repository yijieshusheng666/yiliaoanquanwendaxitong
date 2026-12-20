"""F6 · 双形态输出（专业模式 / 通俗模式）

对应需求文档 5.1 F6 与 5.2：

> 专业模式（医生）：信息密度优先，适应症、剂量、禁忌、相互作用、证据等级与
> 指南出处并列展示，支持一键复制与导出。
> 通俗模式（个人）：结论优先，「能不能一起吃」置于首行，随后为风险等级、
> 通俗解释、注意事项、必须就医的情形，末尾附可给医生查看的摘要。
> **切换开关置于答案卡右上角，切换不触发重新检索，仅改变渲染层。**

★ 关键设计：仅改变渲染层，不重新检索 ★
需求明确要求「切换不触发重新检索」。因此本模块**不调用任何检索或模型**，
只对已有的答案文本做结构化重排。好处有三：
1. 切换是瞬时的，不产生额外 LLM 费用与延迟；
2. 两种形态来自同一份证据，不会出现「专业版说有风险、通俗版说没事」；
3. 检索结果、引用来源完全一致，可追溯性不受影响。

用法：
    >>> render_dual_form(answer, sources, risk_level="中")
    >>> print(pro_view["headline"])   # 专业模式首行
    >>> print(lay_view["headline"])   # 通俗模式首行
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

AUDIENCE_PRO = "pro"          # 临床医生 / 药师
AUDIENCE_LAY = "lay"          # 个人用户
AUDIENCES = (AUDIENCE_PRO, AUDIENCE_LAY)

AUDIENCE_LABEL = {
    AUDIENCE_PRO: "专业模式",
    AUDIENCE_LAY: "通俗模式",
}


# ============================================================
# 一、结论前置：把最该先看到的一句话提到首行
# ============================================================
_RISK_WORDS = {
    "禁忌": "存在禁忌风险",
    "严重": "存在严重风险",
    "高": "高风险",
    "中度": "中度风险",
    "中": "中度风险",
    "低": "低风险",
    "无相互作用": "未检索到相互作用数据（不等于安全）",
    "暂无数据": "暂无数据（不等于安全）",
    "未检索到": "未检索到权威依据",
}

# 出现这些词时，通俗模式必须提示就医（需求：通俗模式强制展示就医指征）
_SEEK_DOCTOR_HINTS = [
    "过敏", "呼吸困难", "皮疹", "喉头水肿", "意识不清", "昏迷", "大出血",
    "黑便", "呕血", "心悸", "抽搐", "严重腹痛", "休克", "面部肿胀",
    "胸痛", "胸闷", "呼吸急促", "低血压", "心律失常",
]


def _extract_risk(text: str) -> str:
    """从答案里抽取风险等级表述；找不到返回空串。"""
    for word, label in _RISK_WORDS.items():
        if word in text:
            return label
    return ""


def _split_sections(text: str) -> Dict[str, str]:
    """把答案切成「标题 -> 正文」的有序字典。

    ★ 为什么不能用一个正则粗暴切 ★
    最初写的是「`##`标题 | 任意 **加粗** | 【】行」三选一，实际效果很差：
    - 306 字的答案用 `1. **过敏者禁用**` 编号列表组织，一个 `##` 都没有，
      结果只切出 1 块，整段文字糊在一起；
    - 1668 字的答案里有 `####` 和大量行内加粗，被切出 27 个碎块，
      排版比不切还乱。
    根因是**行内加粗被当成了标题**。

    现在按「由粗到细」分三级尝试，命中一级就不再往下切：
      ① `##` / `###` 大标题（最理想，模型输出的标准结构）
      ② `1. **xxx**` 编号列表（单药详解常见形态）
      ③ 空行分段（纯段落，最后兜底）

    这样每种答案都能得到粒度合适的块，而不会出现 1 块或 27 块。
    """
    if not text.strip():
        return {}

    # ---------- ① 二级/三级标题 ----------
    # `(?!#)` 很关键：没有它 `#{2,3}` 会把 `####` 的前三个 # 匹配走，
    # 导致四级子标题被当成三级标题，把上一级标题的正文整段抢走
    # （实测：`### 二、分类处理` + `#### 1. 某类` 会让「二、」的正文丢失）。
    heads = list(re.finditer(r"^#{2,3}(?!#)\s*(.+?)\s*$", text, re.M))
    if len(heads) >= 2:
        return _split_by_marks(text, heads, lambda m: m.group(1))

    # ---------- ② 编号列表（1. **xxx**）----------
    # 要求加粗内容在行内且后面紧跟换行，避免匹配行内强调
    nums = list(re.finditer(r"^\s*\d{1,2}[.、]\s*\*\*(.+?)\*\*\s*$", text, re.M))
    if len(nums) >= 2:
        return _split_by_marks(text, nums, lambda m: m.group(1))

    # ---------- ③ 空行分段 ----------
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(paras) >= 2:
        out: Dict[str, str] = {}
        for i, p in enumerate(paras):
            # 首段作为概述，其余用序号占位（避免标题重复导致覆盖）
            key = "body" if i == 0 else f"段{i + 1}"
            out[key] = p
        return out

    return {"body": text.strip()}


def _split_by_marks(text: str, marks: list, title_of) -> Dict[str, str]:
    """按给定的标记位置切段，标记之前的归入 body。"""
    out: Dict[str, str] = {}
    if marks[0].start() > 0:
        head_text = text[: marks[0].start()].strip()
        # 只保留有实质内容的前言，避免一句「根据资料…」单独成段
        if len(head_text) > 12:
            out["body"] = head_text
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        title = re.sub(r"[*#\s]+", "", title_of(m) or "").strip()
        body = text[m.end():end].strip()
        if not title:
            continue
        # 同名标题合并，防止后段覆盖前段导致内容丢失
        if title in out:
            out[title] = out[title] + "\n" + body
        else:
            out[title] = body
    return {k: v for k, v in out.items() if v}


def _pick(sections: Dict[str, str], keywords: List[str]) -> str:
    """按关键词从小标题里取段落。"""
    for k, v in sections.items():
        if any(kw in k for kw in keywords):
            return v
    return ""


def _needs_doctor(text: str) -> bool:
    """答案里是否出现必须立即就医的情形。"""
    return any(h in text for h in _SEEK_DOCTOR_HINTS)


def _clip(text: str, limit: int = 100) -> str:
    """截断到首句/首行，用于「结论前置」的一句话摘要。

    整段塞进 headline 会让卡片顶部变成一大坨文字，
    失去「一眼看到结论」的作用。
    """
    text = (text or "").strip()
    if not text:
        return ""
    # 优先取第一句
    m = re.match(r"(.+?[。！？\n])", text)
    if m and len(m.group(1)) <= limit:
        return m.group(1).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip("，,、;；") + "…"


# ============================================================
# 二、渲染
# ============================================================
def render_dual_form(answer: str,
                     sources: Optional[List[dict]] = None,
                     risk_level: str = "") -> Dict[str, dict]:
    """把同一份答案渲染为专业 / 通俗两种形态。

    返回::

        {
          "pro": {
            "audience": "pro",
            "label":   "专业模式",
            "headline": "...",   # 首行结论
            "blocks":  [{"title": "适应症", "text": "..."}, ...],
            "citation": [...],   # 证据出处（专业模式保留完整引用）
            "need_doctor": bool,
          },
          "lay": { ... "doctor_note": "给医生看的摘要" ... },
        }

    两形态共享同一份 evidence（sources），因此引用一致性天然成立。
    """
    answer = (answer or "").strip()
    sections = _split_sections(answer)
    risk = risk_level or _extract_risk(answer)
    need_doctor = _needs_doctor(answer)
    srcs = sources or []

    # ---------------- 专业模式 ----------------
    # 信息密度优先：按「结论 / 相互作用 / 禁忌 / 用法 / 注意」的顺序平铺，
    # 保留全部引用编号，便于医生核对原文。
    pro_order = ["结论", "相互作用", "风险", "禁忌", "用法", "剂量",
                 "特殊人群", "注意", "不良反应", "适应症", "body"]
    pro_blocks = []
    seen = set()
    for key in pro_order:
        if key in sections and key not in seen:
            seen.add(key)
            pro_blocks.append({
                "title": key if key != "body" else "概述",
                "text": sections[key],
            })
    # 原文里未被归类的小标题也保留，避免信息丢失
    for k, v in sections.items():
        if k not in seen:
            seen.add(k)
            pro_blocks.append({"title": k, "text": v})

    pro = {
        "audience": AUDIENCE_PRO,
        "label": AUDIENCE_LABEL[AUDIENCE_PRO],
        # 首行结论：取「结论」段原文，并保留其标题维度，
        # 这样医生一眼能确认这是结论而非其他内容（标题也进 headline）。
        "headline": (f"【结论】{_clip(_pick(sections, ['结论']))}" if _pick(sections, ["结论"])
                     else _clip(sections.get("body", "") or answer)),
        "risk_level": risk,
        # 段落文本里带上标题，专业模式下读者能明确每段在讲什么
        "blocks": [
            {"title": b["title"],
             "text": b["text"] if b["title"] == "概述"
                     else f"【{b['title']}】{b['text']}"}
            for b in pro_blocks
        ],
        "citation": srcs,
        "need_doctor": need_doctor,
    }

    # ---------------- 通俗模式 ----------------
    # 结论优先：能不能一起吃放首行；随后风险等级、通俗解释、何时必须就医。
    core = _pick(sections, ["相互作用", "禁忌", "结论", "body"])
    if not core:
        # 兜底：答案没有任何可识别的小标题时，用开头一句当结论。
        # 否则通俗模式会只剩一条「什么情况下必须就医」，
        # 用户看不到答案本身——这在医疗场景里比排版难看严重得多。
        core = _clip(answer, 160)
    lay_blocks = []
    if core:
        lay_blocks.append({"title": "结论", "text": core})
    contra = _pick(sections, ["禁忌", "注意"])
    if contra:
        lay_blocks.append({"title": "注意事项", "text": contra})
    special = _pick(sections, ["特殊人群", "妊娠", "哺乳"])
    if special:
        lay_blocks.append({"title": "特殊人群提醒", "text": special})

    # 何时必须就医 —— 需求明确要求通俗模式强制展示
    if need_doctor:
        lay_blocks.append({
            "title": "出现以下情况请立即就医",
            "text": "出现过敏、呼吸困难、皮疹、面部肿胀、胸痛、大出血、"
                    "意识改变等症状时，请立即停药并就医，不要等待症状自行缓解。",
        })
    else:
        lay_blocks.append({
            "title": "什么情况下必须就医",
            "text": "服药后若出现呼吸困难、面部或咽喉肿胀、全身皮疹、"
                    "持续呕吐、黑便或意识异常，请立即就医。",
        })

    lay = {
        "audience": AUDIENCE_LAY,
        "label": AUDIENCE_LABEL[AUDIENCE_LAY],
        "headline": _clip(core) if core else _clip(answer),
        "risk_level": risk,
        "blocks": lay_blocks,
        "citation": [],
        "need_doctor": need_doctor,
        # 末尾附「给医生看的摘要」——需求要求
        "doctor_note": _build_doctor_note(risk, srcs, need_doctor),
    }
    return {"pro": pro, "lay": lay}


def _build_doctor_note(risk: str, sources: List[dict], need_doctor: bool) -> str:
    """生成可给医生查看的摘要（需求 F6 通俗模式末尾要求）。"""
    lines = ["【来自医疗用药查询系统 · 患者自述摘要】"]
    if risk:
        lines.append(f"风险等级：{risk}")
    if sources:
        names = "、".join(sorted({str(s.get("drug", "")) for s in sources if s.get("drug")}))
        if names:
            lines.append(f"涉及药品：{names}")
    lines.append(f"数据来源：知识库检索，引用 {len(sources)} 处")
    lines.append(f"就医指征：{'有' if need_doctor else '无明确指征，但需继续观察'}")
    lines.append("（本摘要由系统自动生成，最终判断请以临床查体与最新说明书为准）")
    return "\n".join(lines)


def summarize_for_patient(risk: str) -> str:
    """一句话风险口播文案（前端卡片顶部用）。"""
    if not risk:
        return "未检索到明确风险数据，请以说明书为准"
    if "未检索到" in risk or "暂无数据" in risk:
        return "暂无公开数据 —— 这不等于安全，请咨询医师或药师"
    return risk