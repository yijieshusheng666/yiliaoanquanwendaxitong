"""用户产品能力路由：收藏、偏好等。"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.user_routes import get_optional_user
from app.core.identity import identity_of
from app.services import favorite_service

router = APIRouter(prefix="/api", tags=["product"])


def _identity(request: Request, user: Optional[dict]) -> str:
    value = identity_of(user, getattr(request.state, "anonymous_id", ""))
    if not value:
        raise HTTPException(status_code=401, detail="请先建立有效的用户身份")
    return value


class FavoriteCreate(BaseModel):
    message_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=20000)


@router.get("/favorites")
def list_favorites(request: Request, user: Optional[dict] = Depends(get_optional_user)):
    return {"items": favorite_service.list_favorites(_identity(request, user))}


@router.post("/favorites")
def add_favorite(req: FavoriteCreate, request: Request,
                 user: Optional[dict] = Depends(get_optional_user)):
    item = favorite_service.add_favorite(
        _identity(request, user), req.message_id, req.title, req.content)
    return {"item": item}


@router.delete("/favorites/{message_id}")
def remove_favorite(message_id: str, request: Request,
                    user: Optional[dict] = Depends(get_optional_user)):
    ok = favorite_service.remove_favorite(_identity(request, user), message_id)
    if not ok:
        raise HTTPException(status_code=404, detail="收藏不存在")
    return {"ok": True}
