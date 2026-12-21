"""管理员认证 API：登录 / 登出 / 当前用户 / 修改口令 / 审计与账号列表。

身份模型：系统只有两种身份
--------------------------
- **普通用户**：无需登录，打开即用。会话按浏览器匿名标识隔离，彼此不可见。
- **管理员**：固定账号，登录后可访问审计等管理接口。

鉴权方式：Authorization: Bearer <token>。
- 无 token 的请求视为普通用户，可以正常问答，但**访问不到管理接口**；
- 普通用户的会话之间严格隔离（见 chat_history 的 anon_id机制）；
- admin 角色才可访问 /api/auth/logs 与 /api/auth/accounts。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core import audit as audit_core
from app.core import auth as auth_core
from app.core.auth import ROLE_ADMIN
from app.infrastructure.rate_limit import check_rate_limit, login_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ---------------------------------------------------------------
# 请求模型
# ---------------------------------------------------------------
class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


# ---------------------------------------------------------------
# 鉴权依赖
# ---------------------------------------------------------------
def get_optional_user(
    authorization: str = Header(default=""),
) -> Optional[dict]:
    """解析管理员身份；无 token / token 无效返回 None（即普通用户）。"""
    if authorization.startswith("Bearer "):
        token = authorization[7:].strip()
        if token:
            return auth_core.get_user_by_token(token)
    return None


def require_admin(user: Optional[dict] = Depends(get_optional_user)) -> dict:
    """管理员专用依赖：无有效 token 返回 401（需重新登录），非 admin 返回 403。"""
    if user is None:
        raise HTTPException(status_code=401, detail="登录已失效，请重新登录管理员账号")
    if user.get("role") != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


def _bearer_token(authorization: str) -> str:
    if authorization.startswith("Bearer "):
        return authorization[7:].strip()
    return ""


# ---------------------------------------------------------------
# 路由
# ---------------------------------------------------------------
@router.post("/login")
async def login(req: LoginRequest, request: Request):
    """管理员登录，返回 token（有效期默认 7 天，数据库仅存 token 摘要）。

    P1-01：不再自动创建默认管理员；P1-07：IP 与账号双维度限流。
    """
    ip = (request.client.host if request.client else "unknown") or "unknown"
    username = (req.username or "").strip()
    for key in (f"login:ip:{ip}", f"login:account:{username.lower()}"):
        allowed, retry = check_rate_limit(key, login_limit())
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "登录尝试过于频繁，请稍后再试"},
                headers={"Retry-After": str(max(1, retry))},
            )
    if not auth_core.has_admin():
        return JSONResponse(status_code=401,
                            content={"detail": "管理员尚未初始化，请先执行 bootstrap_admin"})
    user = auth_core.authenticate(username, req.password)
    if user is None:
        audit_core.record("login_failed", f"用户名 {username}",
                          username=username)
        return JSONResponse(status_code=401, content={"detail": "用户名或密码错误"})
    token = auth_core.create_token(user["id"])
    if not token:
        return JSONResponse(status_code=500, content={"detail": "登录令牌签发失败"})
    audit_core.record("login", f"管理员 {user['username']} 登录",
                      user_id=str(user["id"]), username=user["username"])
    return {"user": user, "token": token}


@router.post("/logout")
async def logout(
    user: Optional[dict] = Depends(get_optional_user),
    authorization: str = Header(default=""),
):
    """登出：吊销当前 token（幂等）。"""
    auth_core.revoke_token(_bearer_token(authorization))
    if user:
        audit_core.record("logout", f"管理员 {user['username']} 登出",
                          user_id=str(user["id"]), username=user["username"])
    return {"ok": True}


@router.get("/me")
async def me(user: Optional[dict] = Depends(get_optional_user)):
    """返回当前管理员信息；未登录返回 401。"""
    if user is None:
        return JSONResponse(status_code=401, content={"detail": "未登录"})
    return {"user": user}


@router.post("/change-password")
async def change_password(
    req: ChangePasswordRequest,
    user: dict = Depends(require_admin),
):
    """管理员修改自己的口令。

    成功后**吊销全部令牌**，调用方需重新登录——
    否则改密后旧 token 仍可用，等于没改。
    """
    if not auth_core.change_password(user["id"], req.old_password, req.new_password):
        return JSONResponse(status_code=400, content={
            "detail": "修改失败：旧口令不正确，或新口令少于 6 位"})
    audit_core.record("change_password", f"管理员 {user['username']} 修改口令",
                      user_id=str(user["id"]), username=user["username"])
    return {"ok": True, "detail": "口令已修改，请重新登录"}


@router.get("/accounts")
async def accounts(user: dict = Depends(require_admin)):
    """管理员：列出账号记录。"""
    return {"accounts": auth_core.list_users()}


@router.get("/audit")
async def audit(limit: int = 100, user: dict = Depends(require_admin)):
    """管理员：查看最近操作审计日志。"""
    return {"logs": audit_core.list_logs(limit)}