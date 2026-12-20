"""管理员账号体系：登录 / 会话令牌 / 改密码（SQLite 标准库实现，零外部依赖）。

身份模型
--------
系统只有**两种**身份，不存在公开注册流程：

- **普通用户**：免登录，打开即用。会话按浏览器匿名身份隔离，彼此不可见。
- **管理员**：必须通过独立初始化命令 ``python -m app.cli.bootstrap_admin`` 创建
  （需显式设置 ``ADMIN_BOOTSTRAP_ALLOWED=true``，交互输入 ≥12 位口令）。
  服务启动/登录接口**不会**自动创建默认口令管理员。

安全设计
--------
- 密码不存明文：PBKDF2-HMAC-SHA256（随机盐 16B + 20 万次迭代）；
- 令牌为 secrets.token_urlsafe(32)，数据库只存其 SHA-256 摘要；
- 角色只能由服务端决定：``register_user`` 强制创建普通用户，不接受客户端 role；
- 单个管理员由数据库部分唯一索引 + 写事务保证（并发初始化最多成功一个）；
- 口令比对使用 hmac.compare_digest（常量时间）；改密后吊销全部令牌。
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from typing import Dict, Optional

from app.config import OUTPUT_DIR

DB_PATH = OUTPUT_DIR / "chat_history.db"
_LOCK = threading.Lock()
TOKEN_TTL_DAYS = 7
_PBKDF2_ITER = 200_000
_SALT_BYTES = 16
MIN_ADMIN_PASSWORD_LEN = 12

ROLE_USER = "user"
ROLE_ADMIN = "admin"

ADMIN_USERNAME = "admin"


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS users ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "username TEXT NOT NULL UNIQUE,"
        "password_hash TEXT NOT NULL,"
        "created_at REAL NOT NULL,"
        "is_active INTEGER NOT NULL DEFAULT 1,"
        "role TEXT NOT NULL DEFAULT 'user')"
    )
    _ensure_role_column(conn)
    # 并发初始化防线：数据库层保证最多只有一个管理员账号
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_single_admin "
        "ON users(role) WHERE role='admin'"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS auth_tokens ("
        "token_hash TEXT PRIMARY KEY,"
        "user_id INTEGER NOT NULL,"
        "expires_at REAL NOT NULL,"
        "created_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tokens_user ON auth_tokens(user_id)"
    )
    conn.commit()
    return conn


def _ensure_role_column(conn: sqlite3.Connection) -> None:
    """旧库 users 表无 role 列时补充（幂等），不破坏既有账号。"""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()]
    if "role" not in cols:
        conn.execute(
            "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")


# ---------------------------------------------------------------
# 密码哈希
# ---------------------------------------------------------------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 salt, _PBKDF2_ITER)
    return (f"pbkdf2$sha256${_PBKDF2_ITER}$"
            f"{salt.hex()}${digest.hex()}")


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, _, iter_s, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2" or iter_s != str(_PBKDF2_ITER):
            raise ValueError
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 salt, _PBKDF2_ITER)
    return hmac.compare_digest(actual, expected)


# ---------------------------------------------------------------
# 账号创建（角色只由服务端决定）
# ---------------------------------------------------------------
def _validate_username(username: str) -> str:
    name = (username or "").strip()
    if not name or len(name) > 64:
        raise ValueError("用户名长度必须为 1-64 位")
    return name


def _row_to_user(row) -> Dict:
    return {"id": row[0], "username": row[1], "created_at": row[2],
            "is_active": bool(row[3]), "role": row[4]}


def has_admin() -> bool:
    """库中是否已经存在管理员账号。"""
    with _LOCK:
        conn = _connect()
        try:
            return conn.execute(
                "SELECT 1 FROM users WHERE role=? LIMIT 1", (ROLE_ADMIN,)
            ).fetchone() is not None
        finally:
            conn.close()


def create_user(username: str, password_hash: str,
                role: str = ROLE_USER) -> Dict:
    """低层建号函数：角色由服务端内部调用方决定，不接受客户端输入。

    普通注册必须使用 ``register_user``（强制 role=user）。
    """
    name = _validate_username(username)
    if role not in (ROLE_USER, ROLE_ADMIN):
        raise ValueError("非法角色")
    if not password_hash or not isinstance(password_hash, str):
        raise ValueError("password_hash 不能为空")
    now = time.time()
    with _LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "INSERT INTO users(username, password_hash, created_at, is_active, role) "
                "VALUES (?,?,?,1,?)",
                (name, password_hash, now, role),
            )
            conn.commit()
            return {"id": cur.lastrowid, "username": name,
                    "created_at": now, "is_active": True, "role": role}
        finally:
            conn.close()


def register_user(username: str, password: str) -> Dict:
    """普通注册入口：角色强制为普通用户，忽略任何外部传入的角色。"""
    if not password or len(password) < 6:
        raise ValueError("口令不得少于 6 位")
    return create_user(username, hash_password(password), role=ROLE_USER)


def bootstrap_admin(username: Optional[str] = None, password: str = "",
                    *, allowed: bool = False) -> Dict:
    """独立授权初始化管理员（仅可由 CLI 调用）。

    - 必须显式开启 ``ADMIN_BOOTSTRAP_ALLOWED=true``（通过 allowed 传入）；
    - 口令长度不少于 12 位；
    - 事务 + 唯一索引保证并发初始化最多一个成功；
    - 已有管理员时拒绝，不覆盖既有账号。
    """
    if not allowed:
        raise PermissionError("未开启管理员初始化权限（需设置 ADMIN_BOOTSTRAP_ALLOWED=true）")
    name = _validate_username(username or ADMIN_USERNAME)
    if not password or len(password) < MIN_ADMIN_PASSWORD_LEN:
        raise ValueError(f"管理员口令不得少于 {MIN_ADMIN_PASSWORD_LEN} 位")

    pwd_hash = hash_password(password)
    now = time.time()
    with _LOCK:
        conn = _connect()
        conn.isolation_level = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute(
                "SELECT 1 FROM users WHERE role=? LIMIT 1", (ROLE_ADMIN,)
            ).fetchone()
            if exists:
                conn.execute("ROLLBACK")
                raise ValueError("管理员已经初始化，禁止重复创建")
            dup = conn.execute(
                "SELECT 1 FROM users WHERE username=?", (name,)
            ).fetchone()
            if dup:
                conn.execute("ROLLBACK")
                raise ValueError("用户名已被占用")
            try:
                cur = conn.execute(
                    "INSERT INTO users(username, password_hash, created_at, is_active, role) "
                    "VALUES (?,?,?,1,?)",
                    (name, pwd_hash, now, ROLE_ADMIN),
                )
            except sqlite3.IntegrityError as exc:
                conn.execute("ROLLBACK")
                raise ValueError("管理员已经初始化，禁止重复创建") from exc
            conn.execute("COMMIT")
            user = {"id": cur.lastrowid, "username": name,
                    "created_at": now, "is_active": True, "role": ROLE_ADMIN}
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()

    try:
        from app.core import audit as audit_core
        audit_core.record("bootstrap_admin", f"初始化管理员 {name}",
                          user_id=str(user["id"]), username=name)
    except Exception:  # noqa: BLE001 - 审计失败不推翻已成功创建的账号
        pass
    return user


def authenticate(username: str, password: str) -> Optional[Dict]:
    """校验用户名密码；成功返回用户 dict（含 role），失败返回 None。

    只允许管理员账号登录：普通用户不需要账号，因此非admin 一律拒绝。
    """
    username = (username or "").strip()
    with _LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT id, username, password_hash, created_at, is_active, role "
                "FROM users WHERE username=?", (username,)).fetchone()
        finally:
            conn.close()
    if not row or not row[4]:
        return None
    # 非管理员不得通过登录入口进入（防御：库中若残留旧版本的普通用户记录）
    if row[5] != ROLE_ADMIN:
        return None
    if not verify_password(password, row[2]):
        return None
    return {"id": row[0], "username": row[1], "created_at": row[3],
            "role": row[5]}


def change_password(user_id: int, old_password: str,
                    new_password: str) -> bool:
    """修改管理员口令。校验旧口令，成功后吊销该账号全部令牌。

    吊销是刻意的：改密后旧 token 继续可用等于没改密。
    返回 True 表示成功。
    """
    if not new_password or len(new_password) < 6:
        return False
    with _LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                return False
            if not verify_password(old_password, row[0]):
                return False
            conn.execute("UPDATE users SET password_hash=? WHERE id=?",
                         (hash_password(new_password), user_id))
            conn.execute("DELETE FROM auth_tokens WHERE user_id=?", (user_id,))
            conn.commit()
            return True
        finally:
            conn.close()


# ---------------------------------------------------------------
# 会话令牌
# ---------------------------------------------------------------
def create_token(user_id: int) -> Optional[str]:
    """签发令牌并落库（只存摘要），返回明文 token 交给客户端；失败返回 None。"""
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    with _LOCK:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO auth_tokens(token_hash, user_id, expires_at, created_at) "
                "VALUES (?,?,?,?)",
                (token_hash, user_id, now + TOKEN_TTL_DAYS * 86400, now))
            conn.commit()
        except sqlite3.IntegrityError:
            return None
        finally:
            conn.close()
    return token


def get_user_by_token(token: str) -> Optional[Dict]:
    """按明文 token 解析用户；无效/过期/被吊销返回 None。"""
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    with _LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT t.user_id, t.expires_at, u.username, u.created_at, "
                "       u.is_active, u.id, u.role "
                "FROM auth_tokens t JOIN users u ON u.id = t.user_id "
                "WHERE t.token_hash=?", (token_hash,)).fetchone()
            if row and row[1] > now and row[4]:
                user = {"id": row[0], "username": row[2],
                        "created_at": row[3], "role": row[6]}
            else:
                user = None
        finally:
            conn.close()
    return user


def revoke_token(token: str) -> bool:
    """登出：删除令牌记录。"""
    if not token:
        return False
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    with _LOCK:
        conn = _connect()
        try:
            cur = conn.execute(
                "DELETE FROM auth_tokens WHERE token_hash=?", (token_hash,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def list_users() -> list:
    """返回全部账号记录（供管理员查看）。

    系统无注册，因此这里最多只有管理员一条；
    若库中残留旧版本注册的普通用户记录，会一并列出便于清理。
    """
    with _LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT id, username, created_at, is_active, role "
                "FROM users ORDER BY id").fetchall()
        finally:
            conn.close()
    return [
        {"id": r[0], "username": r[1], "created_at": r[2],
         "is_active": bool(r[3]), "role": r[4]}
        for r in rows
    ]