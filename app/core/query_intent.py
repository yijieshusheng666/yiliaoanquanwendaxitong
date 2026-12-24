"""从当前索引识别药品、剂型和说明书章节。只用用户原话解析省略的主语。"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterable

from app.core.interaction_db import get_interaction_db, short_name

_DOSAGE = r"怎么吃|怎么喝|怎么用|怎么使用|(?:和|及|如何|怎么)服用|用法|剂量|用量|吃多少|吃几|喝多少|饭前|饭后|什么时候吃|一次|一天"
SECTION_PROBES = [
    (r"孕妇|怀孕|妊娠|哺乳|儿童|小孩|孩子|婴幼儿|老人|老年人|肝肾功能|肝功能|肾功能", "特殊人群用药"),
    (_DOSAGE, "用法用量"),
    (r"禁忌|(?<!能)不能吃|禁用|慎用|过敏|肝肾功能|肝功能|肾功能", "禁忌"),
    (r"注意|高血压|糖尿病|心脏病", "注意事项"),
    (r"成分|含什么|组成|区别|有什么不同", "成分"),
    (r"不良反应|副作用|副反应", "不良反应"),
    (r"适应症|适应证|用来|能不能吃|区别|有什么不同|治什么|有什么用|什么病|功效|(?<!副)(?<!相互)作用", "适应症"),
    (r"相互作用|一起(?:吃|用|喝|服)|同服|同用|同时(?:服用|用|吃|喝)|合用|联用", "药物相互作用"),
    (r"贮藏|储存|保存|冷藏|存放", "贮藏"),
]


def target_sections(query: str) -> list[str]:
    """按问题中的出现顺序保留各意图，避免「副作用」误入「适应症」等。"""
    matches = [(m.start(), section) for pat, section in SECTION_PROBES
               if (m := re.search(pat, query))]
    sections = [section for _, section in sorted(matches, key=lambda item: item[0])]
    if "特殊人群用药" in sections and re.search(r"(?:能|可以|适合)(?:吃|用|喝|服)", query):
        # 儿童等人群的年龄、体重和适用限制也可能只列在用法用量中。
        if "用法用量" not in sections:
            sections.append("用法用量")
    return sections


_FORM = re.compile(
    r"缓释|控释|肠溶|咀嚼片|分散片|泡腾片|口服液|口服溶液|混悬液|混悬滴剂|"
    r"颗粒|软胶囊|胶囊|滴眼液|滴剂|气雾剂|糖浆|注射液|栓剂?|软膏|凝胶|贴片|片")
_FOLLOWUP = re.compile(
    r"(?:请问|那么|那|还有|它|这个药|这种药|该药|这药|的|有|什么|是|呢|吗|能|可以|"
    r"吃|服用|用|和|以及|怎么|如何|有哪些|哪些|需要|有什么|[，,。？?、\s])+")
_SECTION = re.compile("|".join(pat for pat, _ in SECTION_PROBES))


def is_followup(text: str) -> bool:
    remainder = _SECTION.sub("", text)
    return remainder != text and (not remainder or bool(_FOLLOWUP.fullmatch(remainder)))


class DrugCatalog:
    def __init__(self, names: Iterable[str]):
        self.names = set(names)
        # 联用表可以识别缺失的药，但不能证明本索引存在该药的说明书。
        self.aliases = defaultdict(list)
        for name in sorted(self.names.union(get_interaction_db().all_names())):
            for alias in {name, short_name(name)}:
                if len(alias) >= 2:
                    self.aliases[alias].append(name)
        self.pattern = re.compile("|".join(map(re.escape, sorted(self.aliases, key=len, reverse=True)))
                                  or r"(?!)")

    def mentions(self, text: str) -> list[str]:
        return list(dict.fromkeys(m.group() for m in self.pattern.finditer(text)))

    def match(self, query: str, *, browse: bool = False) -> list[list[str]] | None:
        """每个名称对应一组候选剂型。None 表示明确的药名或剂型缺乏资料。"""
        groups = []
        sections = target_sections(query)
        for m in self.pattern.finditer(query):
            word = m.group()
            if _FORM.match(query, m.end()) or (
                    query[:m.start()].endswith("复方") and not word.startswith("复方")):
                return None
            choices = [word] if word in self.aliases[word] else self.aliases[word]
            group = [name for name in choices if name in self.names]
            if not group:
                if "药物相互作用" in sections:
                    continue
                return None
            if group not in groups:
                groups.append(group)
        # 知识检索允许按疾病、章节浏览，问答中缺少主语的追问才需要先确认药名。
        if browse and not groups and not self.pattern.search(query) and not _FORM.search(query):
            return []
        needs_name = re.search(r"怎么吃|怎么用|用法|用量|剂量|吃多少|副作用|不良反应|相互作用", query)
        if not groups and (is_followup(query) or (sections and (_FORM.search(query) or needs_name))
                           or self.pattern.search(query)):
            return None
        return groups

    def dosage_clarification(self, question: str) -> str:
        if not re.search(_DOSAGE, question):
            return ""
        # 资料库可能同时收录通用名文件和多个具体剂型。通用名恰好命中文件名
        # 也不能据此选定该文件的给药方式，尤其不能把注射剂内容用于口服问题。
        if not self.match(question):
            return ""
        for name in self.mentions(question):
            group = [n for n in self.aliases[name] if n in self.names]
            if len(group) > 1:
                return (f"查到多个剂型，包括{'、'.join(group[:4])}。"
                        "请提供药盒上的完整药名和规格，确认后再查询用法用量。")
        return ""

    def resolve(self, question: str, history: list[dict] | None) -> str:
        if not history or not is_followup(question):
            return question
        for turn in reversed(history):
            if turn.get("role") != "user":
                continue
            text = turn.get("content", "")
            if is_followup(text):
                continue
            names = self.mentions(text)
            if len(names) == 1 and self.match(text):
                return f"{names[0]}：{question}"
            break
        return question
