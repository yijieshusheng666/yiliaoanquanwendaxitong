from types import SimpleNamespace

from app.core.service import _record_doc_evidence


class _Recorder:
    def __init__(self):
        self.calls = []

    def record_evidence(self, **kwargs):
        self.calls.append(kwargs)
        return f"ev_{len(self.calls)}"


def test_doc_evidence_keeps_location_metadata_when_available():
    recorder = _Recorder()
    doc = SimpleNamespace(
        page_content="联用可能增加出血风险。",
        metadata={
            "drug": "布洛芬",
            "section": "药物相互作用",
            "text": "联用可能增加出血风险。",
            "document_id": "doc_001",
            "document_version_id": "ver_001",
            "page_number": 12,
            "start_offset": 1250,
            "end_offset": 1268,
            "source_hash": "sha256_abc",
        },
    )

    ids = _record_doc_evidence(recorder, [doc])

    assert ids == ["ev_1"]
    call = recorder.calls[0]
    assert call["page"] == 12
    assert call["snapshot"]["document_id"] == "doc_001"
    assert call["snapshot"]["document_version_id"] == "ver_001"
    assert call["snapshot"]["page_number"] == 12
    assert call["snapshot"]["start_offset"] == 1250
    assert call["snapshot"]["end_offset"] == 1268
    assert call["snapshot"]["source_hash"] == "sha256_abc"


def test_doc_evidence_does_not_fake_location_for_legacy_chunks():
    recorder = _Recorder()
    doc = SimpleNamespace(
        page_content="成人一次一片。",
        metadata={"drug": "测试药", "section": "用法用量"},
    )

    _record_doc_evidence(recorder, [doc])

    call = recorder.calls[0]
    assert call["page"] is None
    assert call["snapshot"]["page_number"] is None
    assert call["snapshot"]["document_id"] is not None
