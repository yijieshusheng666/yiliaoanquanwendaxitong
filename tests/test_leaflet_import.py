import csv

import pytest

from app.core.citation_guard import validate_citations
from app.core.ingestion import iter_all_chunks
from app.core.query_intent import DrugCatalog
from app.core.retrieval import _to_documents
from app.core import chat_history
from app.evidence import resolver, store
from app import config
from scripts.import_leaflets import import_leaflets


def test_import_preserves_identity_text_and_provenance(tmp_path, monkeypatch):
    package = tmp_path / "package"
    package.mkdir()
    name = "示例胶囊"
    filename = name + ".txt"
    with (package / "_manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["drug", "file", "source_url"])
        writer.writerow([name, filename, "https://example.org/leaflet"])
    text = name + "\r\n【适应症】示例文字。\r\n【用法用量】第一行\r\n第二行。"
    (package / filename).write_bytes(text.encode("utf-8"))
    data = tmp_path / "data"
    assert import_leaflets(package, data) == {"documents": 1, "added": 1, "chunks": 2}
    assert import_leaflets(package, data)["added"] == 0
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(config, "TEXT_DIR", data / "texts")
    monkeypatch.setattr(config, "PDF_DIR", data / "pdfs")
    monkeypatch.setattr(chat_history, "_DB_PATH", tmp_path / "temp.db")
    assert store.sync_documents()["documents"] == 1
    docs = _to_documents(iter_all_chunks())
    for doc in docs:
        meta = doc.metadata
        assert meta["source_type"] == "third_party_leaflet"
        item = resolver.resolve_evidence_detail(meta["evidence_id"], meta["source_hash"])
        assert item["location_available"]
        assert item["source_url"] == "https://example.org/leaflet"
        assert item["source_type"] == "third_party_leaflet"
        assert item["evidence_level"] == "low"
        assert item["content"] == meta["text"]
    (data / "texts" / filename).write_text("本地修改", encoding="utf-8")
    with pytest.raises(ValueError, match="同名"):
        import_leaflets(package, data)


def test_generic_name_file_does_not_imply_formulation():
    catalog = DrugCatalog(["示例药", "示例药肠溶片"])
    assert catalog.dosage_clarification("示例药怎么吃")
    assert not catalog.dosage_clarification("示例药肠溶片怎么吃")


@pytest.mark.parametrize(("section", "excerpt"), [
    ("适应症", "年龄大于50岁者"),
    ("用法用量", "与食物同时服用"),
])
def test_original_age_and_concurrent_use_phrases_pass(section, excerpt):
    source = {"drug": "示例胶囊", "section": section, "text": excerpt}
    assert validate_citations(f"示例胶囊【{section}】{excerpt}[1]。", [source])["ok"]
    assert not validate_citations("示例胶囊每次20毫克[1]。", [
        {"drug": "示例胶囊", "section": "适应症", "text": "年龄大于50岁者"}
    ])["ok"]
