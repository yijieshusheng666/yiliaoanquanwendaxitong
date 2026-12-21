"""医疗知识中心只读路由。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.services.knowledge_service import (
    get_document,
    list_document_versions,
    list_documents,
    search_documents,
)

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=200),
           limit: int = Query(default=10, ge=1, le=30)):
    return {"query": q, "results": search_documents(q, limit)}


@router.get("/documents")
def documents(status: str | None = Query(default="active"),
              limit: int = Query(default=100, ge=1, le=100)):
    return {"items": list_documents(status, limit)}


@router.get("/documents/{document_id}")
def document_detail(document_id: str):
    item = get_document(document_id)
    if item is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return {"item": item}


@router.get("/documents/{document_id}/versions")
def document_versions(document_id: str):
    return {"items": list_document_versions(document_id)}
