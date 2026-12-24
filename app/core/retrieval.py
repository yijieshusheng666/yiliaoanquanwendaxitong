"""检索层：bge-small-zh-v1.5 嵌入（CPU）+ Chroma 本地持久化（版本化）。

- build_index(): 解析全部 PDF -> 分块 -> 嵌入 -> 写入 {INDEX_ROOT}/chroma_v{n}，
  版本切换写 data/L3_index/build_manifest.json（原子指针，失败自动回滚）。
- KnowledgeBase.search(): 相似度检索，返回带元数据（drug/section）的分块。
"""
from __future__ import annotations

import gc
import hashlib
import logging
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from functools import cached_property
from itertools import zip_longest
from pathlib import Path
from typing import List, Optional

from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document

from app.config import (BASE_DIR, CHROMA_DIR, COLLECTION_NAME,
                        EMBEDDING_MODEL, LOCAL_EMBED_DIR, RERANK_ENABLED,
                        TEXT_DIR, TOP_K)
from app.core.bm25_index import BM25Index, is_available
from app.core.ingestion import iter_all_chunks
from app.core.query_intent import DrugCatalog, target_sections
from app.knowledge.source_registry import classify_document

logger = logging.getLogger("med_safety.retrieval")

# 稀疏索引文件名（随向量索引版本目录持久化）
BM25_FILE = "bm25.pkl"
# RRF 融合常数：rank 按 1/(k+rank) 加权，k=60 为常见取值
_RRF_K = 60

_embeddings: Optional[HuggingFaceEmbeddings] = None


def ensure_embedding_model():
    """本地模型缺失时尝试下载（HF 优先，ModelScope 兜底）。幂等。"""
    if not EMBEDDING_MODEL.startswith("BAAI/"):
        return  # 已显式指向本地目录
    if (LOCAL_EMBED_DIR / "config.json").exists():
        return
    logger.info("嵌入模型未就绪，尝试下载 bge-small-zh-v1.5 ...")
    subprocess.run([sys.executable, str(BASE_DIR / "scripts" / "download_model.py")],
                   check=False)


def _resolve_model_path() -> str:
    if EMBEDDING_MODEL.startswith("BAAI/") and (LOCAL_EMBED_DIR / "config.json").exists():
        return str(LOCAL_EMBED_DIR)
    return EMBEDDING_MODEL


def get_embeddings() -> HuggingFaceEmbeddings:
    """懒加载 bge-small-zh-v1.5，CPU 推理。"""
    global _embeddings
    if _embeddings is None:
        ensure_embedding_model()
        model = _resolve_model_path()
        logger.info("加载嵌入模型 %s (CPU)...", model)
        _embeddings = HuggingFaceEmbeddings(
            model_name=model,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info("嵌入模型加载完成")
    return _embeddings


def _to_documents(chunks) -> List[Document]:
    docs = []
    for c in chunks:
        # page_content 拼接药品名与章节，提升检索相关性
        page_content = f"{c['drug']}【{c['section']}】{c['text']}"
        # 证据定位基础元数据（方案第四节 2）：Chroma 只存关联标识与基础位置，
        # 完整坐标/偏移仍以 SQLite 定位库为准（按 chunk_id 查询）。
        chunk_id = c.get("chunk_id") or (
            "chunk_" + hashlib.sha1(
                f"{c['drug']}|{c['section']}|{c['text']}".encode("utf-8")
            ).hexdigest()[:12]
        )
        document_id = c.get("document_id") or (
            "doc_" + hashlib.sha1(str(c["drug"]).strip().encode("utf-8")).hexdigest()[:12]
        )
        metadata = {
            "drug": c["drug"],
            "section": c["section"],
            "source": f"{c['drug']}说明书-{c['section']}",
            "text": c["text"],
            "chunk_id": chunk_id,
            "evidence_id": f"ev_{chunk_id}",
            "document_id": document_id,
            "document_name": c.get("document_name") or f"{c['drug']}.txt",
            "document_format": c.get("document_format") or "txt",
            "section_title": c["section"],
        }
        if c.get("source_url"):
            metadata["source_url"] = c["source_url"]
            metadata["source_type"] = "third_party_leaflet"
        if c.get("document_version"):
            metadata["document_version"] = str(c["document_version"])
        if c.get("source_hash"):
            metadata["source_hash"] = str(c["source_hash"])
        if c.get("chunk_index") is not None:
            metadata["chunk_index"] = int(c["chunk_index"])
        # Chroma 元数据不支持 None：仅当位置真实存在时写入页码/偏移/行号。
        for key in ("page_number", "start_offset", "end_offset",
                    "line_start", "line_end"):
            value = c.get(key)
            if value is not None:
                metadata[key] = int(value)
        if "location_available" in c:
            metadata["location_available"] = bool(c["location_available"])
        docs.append(Document(page_content=page_content, metadata=metadata))
    return docs


def build_index(force: bool = False) -> int:
    """版本化构建向量索引并持久化（P2-01：跨进程锁 + 完整性校验）。

    - 物理索引落在 ASCII 路径 ``{INDEX_ROOT}/chroma_v{n}``（hnswlib 无法写中文路径）；
    - 构建前比较索引指纹（语料 + 嵌入模型/分块配置）：未变化且未强制时直接复用当前版本；
    - 语料为空时直接报错，不注册空索引；
    - 构建写入新版本目录，校验 HNSW 文件与文档数量后再原子切换 MANIFEST 指针；
    - 跨进程文件锁避免并发构建抢同一版本号/互相覆盖。
    """
    import os as _os
    from app.core.index_versioning import INDEX_ROOT as _index_root
    from app.infrastructure.locks import FileLock

    lock_timeout = float(_os.getenv("INDEX_BUILD_LOCK_TIMEOUT", "300"))
    with FileLock(_index_root / ".index_build.lock", timeout=lock_timeout):
        return _build_index_locked(force)


def _build_index_locked(force: bool = False) -> int:
    from app.core.index_versioning import (INDEX_ROOT, corpus_fingerprint,
                                           current_version, list_versions,
                                           next_version_number,
                                           register_version,
                                           remove_failed_temp)

    fp = corpus_fingerprint()
    cur = current_version()
    cur_dir = Path(cur.get("path", "")) if cur else None
    if (cur and cur_dir and cur_dir.exists()
            and cur.get("corpus_fingerprint") == fp and not force):
        logger.info("语料指纹未变化（%s），复用现有版本 %s，跳过重建。"
                    "如需强制重建请传 force=True", fp[:12], cur["name"])
        return int(cur.get("stats", {}).get("chunk_count", 0))

    chunks = list(iter_all_chunks(TEXT_DIR))
    if not chunks:
        # 空语料绝不能注册为生效版本：指纹一旦写入就与空语料一致，
        # 之后每次构建都会判定"未变化"而永久复用空索引，服务只会答"未找到"。
        raise RuntimeError(
            f"语料为空，拒绝构建索引：{TEXT_DIR} 下没有可索引的 txt。"
            "请先运行 python -m app.cli.init_demo_data 生成演示数据"
            "或 python -m app.cli.import_knowledge 导入正式知识。")
    docs = _to_documents(chunks)
    INDEX_ROOT.mkdir(parents=True, exist_ok=True)
    ver = next_version_number()
    final_dir = INDEX_ROOT / f"chroma_v{ver}"
    if final_dir.exists():
        # 清理同名残留（版本号由 MANIFEST 递增，理论不会撞名；兜底清理）
        shutil.rmtree(final_dir, ignore_errors=True)

    logger.info("开始构建索引 v%d：%d 个分块 -> %s", ver, len(docs), final_dir)
    t0 = time.time()
    try:
        db = Chroma.from_documents(
            documents=docs,
            embedding=get_embeddings(),
            persist_directory=str(final_dir),
            collection_name=COLLECTION_NAME,
        )
        # 强制 HNSW 索引落盘（Windows 下 mmap 延迟写，进程退出早可能导致 .bin 缺失）
        db.similarity_search("完整性验证", k=1)
        # P2-01 完整性校验：向量库文档数必须与待写入分块数一致，否则拒绝发布
        try:
            stored_count = int(db._collection.count())
        except Exception:  # noqa: BLE001 - 不同 chroma 版本接口差异
            stored_count = len(docs)
        if stored_count != len(docs):
            raise RuntimeError(
                f"索引完整性校验失败：期望 {len(docs)} 条，实际 {stored_count} 条")
        del db
        gc.collect()
        time.sleep(5)
        if not list(final_dir.glob("*/header.bin")):
            raise RuntimeError("HNSW 索引文件未成功写入，请重试构建。")
        # 随版本持久化 BM25 稀疏索引；缺失/失败仅降级为纯向量，不阻断版本注册
        try:
            if is_available():
                entries = [{"page_content": d.page_content, "metadata": d.metadata}
                           for d in docs]
                BM25Index(entries).save(final_dir / BM25_FILE)
                logger.info("BM25 稀疏索引已随版本持久化: %s", final_dir / BM25_FILE)
        except Exception:
            logger.warning("BM25 索引构建失败（不影响向量检索）", exc_info=True)
        built_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        # 注册并原子切换 current 指针；此前查询链路始终指向旧版本/CHROMA_DIR
        register_version(f"chroma_v{ver}", str(final_dir), fp,
                         {"chunk_count": len(docs),
                          "drug_count": len({c["drug"] for c in chunks}),
                          "source_count": len({c["drug"] for c in chunks})},
                         built_at)
    except Exception:
        logger.exception("索引构建失败，清理临时目录并保留旧版本")
        remove_failed_temp(f"chroma_v{ver}")
        raise
    cost = time.time() - t0
    logger.info("索引构建完成（%.1fs）：%d 个分块已持久化 -> %s",
                cost, len(docs), final_dir)
    return len(docs)


def _diversify(docs: List[Document], k: int) -> List[Document]:
    """来源轮转均衡：候选按来源分组（组内保持相似度序），各来源轮流取 1 条，
    直到凑满 k 条；候选不足时自然按原序输出。"""
    groups: dict = {}
    for d in docs:
        groups.setdefault(d.metadata["drug"], []).append(d)
    out: List[Document] = []
    while len(out) < k:
        added = False
        for src in list(groups):
            if groups[src]:
                out.append(groups[src].pop(0))
                added = True
                if len(out) >= k:
                    break
        if not added:
            break
    return out


# 常见口语症状词 -> 医学术语（现代文献用语），追加到查询以补足召回
SYMPTOM_SYNONYMS = {
    "发烧": "发热",
    "拉肚子": "腹泻",
    "拉稀": "腹泻",
    "头疼": "头痛",
    "肚子疼": "腹痛",
    "肚子痛": "腹痛",
    "牙疼": "牙痛",
    "嗓子疼": "咽痛 咽炎",
    "心口疼": "胸痛",
}

def _symptom_terms(query: str) -> set[str]:
    """无药名的症状问法只取与正向症状直接相关的适应症，避免把副作用当用途。"""
    terms = set()
    for term in set(SYMPTOM_SYNONYMS) | set("发热 腹泻 头痛 腹痛 牙痛 咽痛 咳嗽 感冒 鼻塞".split()):
        if re.search(r"(?<!没有)(?<!不是)(?<!无)" + term, query):
            terms.update(SYMPTOM_SYNONYMS.get(term, term).split())
            terms.add(term)
    return terms


def _expand_query(query: str) -> str:
    extra = [v for k, v in SYMPTOM_SYNONYMS.items() if k in query]
    extra.extend(target_sections(query)[:2])
    return " ".join([query] + extra)


def _l2_to_cosine(distance: float) -> float:
    """Chroma 的默认 L2 分数已经是欧氏距离的平方，嵌入向量已归一化。"""
    return max(0.0, 1.0 - distance / 2.0)


class KnowledgeBase:
    def __init__(self):
        from app.core.index_versioning import resolve_index_dir
        self._index_dir = resolve_index_dir()
        self.db = Chroma(
            persist_directory=str(self._index_dir),
            collection_name=COLLECTION_NAME,
            embedding_function=get_embeddings(),
        )
        # 稀疏检索索引（与向量索引同版本持久化）；缺失则降级为纯向量检索
        self._bm25 = None
        bm25_path = self._index_dir / BM25_FILE
        if bm25_path.exists() and is_available():
            try:
                self._bm25 = BM25Index.load(bm25_path)
                logger.info("BM25 稀疏索引已加载: %s", bm25_path)
            except Exception as exc:
                logger.warning("BM25 索引加载失败，降级为纯向量检索: %s", exc)

    @cached_property
    def catalog(self) -> DrugCatalog:
        # 仅缓存本索引版本的名称，切换版本时随 KnowledgeBase 一并失效。
        rows = self.db.get(include=["metadatas"])["metadatas"]
        names = {row["drug"] for row in rows if row and row.get("drug")}
        return DrugCatalog(n for n in names if classify_document(n)["source_type"] == "official_label")

    def _label_search(self, query: str, groups: list[list[str]], k: int) -> List[Document]:
        # 先覆盖各个被询问的成分，再补齐同一成分的其他剂型。
        names = list(dict.fromkeys(name for group in groups for name in group))
        where = {"drug": {"$in": names}}
        sections = target_sections(query)
        if not sections:
            hits = self.db.similarity_search_with_score(query, k=k * 5, filter=where)
            return _diversify([d for d, _ in hits], k)
        rows = self.db.get(where=where, include=["documents", "metadatas"])
        by_section = defaultdict(list)
        for content, meta in zip(rows["documents"], rows["metadatas"]):
            if meta["section"] in sections:
                by_section[meta["drug"], meta["section"]].append(
                    Document(page_content=content, metadata=meta))
        # 每个成分的每个问题先取一块，再补其他剂型和长章节的后续块。
        for chunks in by_section.values():
            chunks.sort(key=lambda d: d.metadata.get("chunk_index", 0))
        order = dict.fromkeys((name, section) for forms in zip_longest(*groups)
                              for section in sections for name in forms if name)
        batches = [by_section[key] for key in order if key in by_section]
        return [doc for row in zip_longest(*batches) for doc in row if doc is not None][:k]

    def _enrich(self, query: str) -> str:
        """查询扩展：口语症状同义词 + 章节探针 + 精确药名补足。"""
        from app.core.interaction_db import get_interaction_db
        drugs = get_interaction_db().find_drugs(query)
        return " ".join([_expand_query(query)] + drugs)

    def _scored_search(self, query: str, fetch_k: int) -> List[tuple]:
        """带相关度分数的向量候选检索（未做来源均衡）。返回 (doc, cosine_score)。"""
        hits = self.db.similarity_search_with_score(self._enrich(query), k=fetch_k)
        return [(doc, _l2_to_cosine(score)) for doc, score in hits]

    def _hybrid_search(self, query: str, fetch_k: int) -> List[Document]:
        """BM25 稀疏 + 向量稠密检索，按 RRF 融合得分返回候选（未做来源均衡）。

        BM25 索引缺失时自动退化为纯向量结果；稀疏召回命中的条目若不在向量结果
        中，则按其 entry 重建 Document 参与融合。
        """
        enriched = self._enrich(query)
        doc_by_key: dict = {}
        rrf: dict = {}
        vec = self.db.similarity_search_with_score(enriched, k=fetch_k)
        for rank, (doc, _) in enumerate(vec, 1):
            key = doc.page_content
            doc_by_key[key] = doc
            rrf[key] = rrf.get(key, 0.0) + 1.0 / (_RRF_K + rank)
        if self._bm25 is not None:
            for rank, (entry, _) in enumerate(self._bm25.search(enriched, fetch_k), 1):
                key = entry["page_content"]
                if key not in doc_by_key:
                    doc_by_key[key] = Document(page_content=key,
                                               metadata=entry["metadata"])
                rrf[key] = rrf.get(key, 0.0) + 1.0 / (_RRF_K + rank)
        ordered = sorted(rrf.items(), key=lambda kv: kv[1], reverse=True)[:fetch_k]
        return [doc_by_key[key] for key, _ in ordered]

    def top_relevance(self, query: str) -> float:
        """返回查询的 top-1 余弦相关度（供置信度门控判断）。无结果返回 0.0。"""
        groups = self.catalog.match(query) if "本草纲目" not in query and "古籍" not in query else []
        if groups is None:
            return 0.0
        if groups:
            names = [name for group in groups for name in group]
            where = {"drug": {"$in": names}}
            sections = target_sections(query)
            if sections:
                where = {"$and": [where, {"section": {"$in": sections}}]}
            hits = self.db.similarity_search_with_score(_expand_query(query), k=1, filter=where)
            return _l2_to_cosine(hits[0][1]) if hits else 0.0
        hits = self._scored_search(query, fetch_k=1)
        return hits[0][1] if hits else 0.0

    def search(self, query: str, k: int = TOP_K, hybrid: bool = True, *,
               browse: bool = False) -> List[Document]:
        """指定药品时按当前索引元数据定位，开放式问题使用混合召回和来源轮转。"""
        if k <= 0 or not query.strip():
            return []
        historical = "本草纲目" in query or "古籍" in query
        if not historical:
            groups = self.catalog.match(query, browse=browse)
            if groups is None:
                return []
            if groups:
                return self._label_search(query, groups, k)
            symptoms = _symptom_terms(query)
            if symptoms and re.search(r"怎么办|吃什么|用什么|吃.*药|用.*药|怎么治|缓解", query):
                hits = self.db.similarity_search_with_score(
                    _expand_query(query), k=k * 5, filter={"section": "适应症"})
                relevant = [doc for doc, _ in hits if any(
                    term in doc.metadata.get("text", doc.page_content) for term in symptoms)]
                return _diversify(relevant, k)
        fetch_k = k * 5
        if hybrid:
            fused = self._hybrid_search(query, fetch_k)
        else:
            fused = [doc for doc, _ in self._scored_search(query, fetch_k)]
        if not historical:
            fused = [d for d in fused if classify_document(
                d.metadata["drug"])["source_type"] != "classical_literature"]
        if RERANK_ENABLED:
            from app.core.rerank import rerank
            fused = rerank(query, fused)
        return _diversify(fused, k)

    def count(self) -> int:
        try:
            return self.db._collection.count()
        except Exception:
            return 0

    def format_context(self, docs: List[Document]) -> str:
        """把检索结果格式化为带编号的上下文（供提示词引用编号）。"""
        parts = []
        for i, d in enumerate(docs, 1):
            meta = d.metadata
            note = "（第三方整理，未经医学审核）" if meta.get("source_type") == "third_party_leaflet" else ""
            parts.append(f"[{i}] {meta['drug']}{note}【{meta['section']}】{meta.get('text', d.page_content)}")
        return "\n".join(parts)

    def format_tool_search(self, query: str, k: int = 3) -> str:
        """Agent 工具的检索结果格式（带来源标记）。"""
        docs = self.search(query, k=k)
        parts = []
        for i, d in enumerate(docs, 1):
            meta = d.metadata
            parts.append(f"[{i}] 来源:{meta['drug']}·{meta['section']} {meta.get('text', '')}")
        return "\n".join(parts) or "未检索到相关资料。"


_kb: Optional[KnowledgeBase] = None


def get_knowledge_base() -> KnowledgeBase:
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb


def reset_knowledge_base() -> None:
    """重建/回滚索引后调用：丢弃缓存的检索单例，下次访问指向新版本目录。"""
    global _kb
    _kb = None
