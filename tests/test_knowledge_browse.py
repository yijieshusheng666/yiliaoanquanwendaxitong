from langchain_core.documents import Document

from app.core.ingestion import document_id_for_drug
from app.core.query_intent import DrugCatalog
from app.services import knowledge_service


def test_disease_and_section_browsing_does_not_require_a_drug():
    catalog = DrugCatalog(["布洛芬片"])
    for query in ("高血压", "糖尿病", "副作用", "药物相互作用"):
        assert catalog.match(query, browse=True) == []
    assert catalog.match("那它有什么副作用？") is None
    assert catalog.match("布洛芬滴眼液怎么用", browse=True) is None


def test_search_results_keep_document_identity_for_old_and_new_indexes(monkeypatch):
    class Index:
        def search(self, query, limit, *, browse):
            assert browse and query == "高血压"
            return [
                Document(page_content="说明一", metadata={"drug": "待查药片", "section": "注意事项"}),
                Document(page_content="说明二", metadata={"drug": "待查药胶囊", "document_id": "original",
                                                      "source_hash": "v2"}),
            ]

    monkeypatch.setattr(knowledge_service, "get_knowledge_base", Index)
    old, new = knowledge_service.search_documents("高血压")
    assert old["document_id"] == document_id_for_drug("待查药片")
    assert new["document_id"] == "original"
    assert new["source_hash"] == "v2"
