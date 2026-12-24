"""来源分级注册表（P1-04）。

来源等级不只看名称，还结合来源类型与内容属性：
- 官方批准药品说明书：official_label / high，核心依据；
- 官方药典、临床指南、处方集：pharmacopoeia / clinical_guideline / formulary / high；
- 经审核医学文献：literature / medium；
- 普通网络资料：web / low；
- 古籍及历史文献：classical_literature / historical，只能作为历史研究参考，
  不直接形成现代用药建议。
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict

from app import config


@lru_cache(maxsize=2)
def _leaflet_manifest(path: Path, modified: int) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def leaflet_source(drug: str, file_hash: str) -> str | None:
    """仅将来源绑定到对应版本的整理文本。"""
    path = config.DATA_DIR / "import" / "leaflet_sources.json"
    if not file_hash or not path.is_file():
        return None
    entry = _leaflet_manifest(path, path.stat().st_mtime_ns).get(drug, {})
    if entry.get("sha256") == file_hash.removeprefix("sha256:"):
        return entry.get("source_url")
    return None


SOURCE_PROFILES: Dict[str, Dict[str, str]] = {
    "third_party_leaflet": {
        "label": "第三方整理说明书", "evidence_level": "low",
        "organization": "第三方整理，未经医学审核",
    },
    "official_label": {
        "label": "官方药品说明书", "evidence_level": "high",
        "organization": "药品监管机构（说明书）",
    },
    "pharmacopoeia": {
        "label": "药典", "evidence_level": "high",
        "organization": "国家药典委员会",
    },
    "clinical_guideline": {
        "label": "临床应用指南", "evidence_level": "high",
        "organization": "临床专业学会",
    },
    "formulary": {
        "label": "处方集", "evidence_level": "high",
        "organization": "医疗机构处方集",
    },
    "literature": {
        "label": "经审核医学文献", "evidence_level": "medium",
        "organization": "同行评议期刊",
    },
    "web": {
        "label": "网络资料", "evidence_level": "low",
        "organization": "未知来源",
    },
    "classical_literature": {
        "label": "古籍及历史文献", "evidence_level": "historical",
        "organization": "历史文献",
    },
    "ddi_database": {
        "label": "药物相互作用数据库", "evidence_level": "high",
        "organization": "结构化 DDI 规则库",
    },
}


def classify_document(title: str, section: str = "") -> Dict[str, str]:
    """根据文档标题/章节返回来源画像（source_type / evidence_level / organization / label）。"""
    name = title or ""
    if "本草纲目" in name or "古籍" in name:
        source_type = "classical_literature"
    elif "指南" in name:
        source_type = "clinical_guideline"
    elif "药典" in name:
        source_type = "pharmacopoeia"
    elif "处方集" in name:
        source_type = "formulary"
    else:
        source_type = "official_label"
    profile = SOURCE_PROFILES[source_type]
    return {"source_type": source_type, **profile}


def source_profile(source_type: str) -> Dict[str, str]:
    return SOURCE_PROFILES.get(source_type, SOURCE_PROFILES["web"])
