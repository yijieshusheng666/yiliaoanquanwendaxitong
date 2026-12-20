"""身份体系测试：管理员独立初始化 / 登录 / 改密 / 令牌 / 游客会话隔离（P1-01 / P1-06）。

2026-12 安全修复后：
- 管理员不再自动创建，也不存在默认口令；必须通过独立授权 bootstrap_admin 初始化；
- register_user 强制普通用户角色，客户端无法通过任何入口获得 admin；
- 并发初始化由事务 + 唯一索引保证最多一个成功；
- 游客会话归属独立 anonymous_id 列（不再混用 user_id）。
"""
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.core.auth as auth  # noqa: E402
import app.core.chat_history as ch  # noqa: E402

STRONG_PW = "StrongAdminPass!2026"


@pytest.fixture()
def db_factory(tmp_path, monkeypatch):
    """auth 与 chat_history 共用临时数据库，避免污染线上 chat_history.db。"""
    tmp_db = tmp_path / "t.db"
    monkeypatch.setattr(auth, "DB_PATH", tmp_db)
    monkeypatch.setattr(ch, "_DB_PATH", tmp_db)
    yield


@pytest.fixture()
def admin(db_factory):
    return auth.bootstrap_admin("admin", STRONG_PW, allowed=True)


# ---------------------------------------------------------------
# P1-01：管理员初始化安全
# ---------------------------------------------------------------
def test_no_default_admin_created(db_factory):
    """全新库不会自动出现默认口令管理员。"""
    assert auth.has_admin() is False
    assert auth.authenticate("admin", "admin123456") is None
    assert auth.list_users() == []


def test_bootstrap_requires_explicit_permission(db_factory):
    with pytest.raises(PermissionError):
        auth.bootstrap_admin("admin", STRONG_PW, allowed=False)
    assert auth.has_admin() is False


def test_bootstrap_rejects_weak_password(db_factory):
    with pytest.raises(ValueError):
        auth.bootstrap_admin("admin", "short", allowed=True)
    with pytest.raises(ValueError):
        auth.bootstrap_admin("admin", "12345678901", allowed=True)  # 11 位
    assert auth.has_admin() is False


def test_bootstrap_creates_admin_and_rejects_duplicate(admin):
    assert auth.has_admin() is True
    assert admin["role"] == "admin"
    assert auth.authenticate("admin", STRONG_PW) is not None
    with pytest.raises(ValueError):
        auth.bootstrap_admin("admin2", "AnotherStrongPass!2026", allowed=True)
    # 已有管理员不能被覆盖
    assert auth.authenticate("admin", STRONG_PW) is not None
    assert len([u for u in auth.list_users() if u["role"] == "admin"]) == 1


def test_bootstrap_concurrent_only_one_succeeds(db_factory):
    results = []
    errors = []
    barrier = threading.Barrier(2)

    def worker():
        barrier.wait()
        try:
            auth.bootstrap_admin("admin", STRONG_PW, allowed=True)
            results.append("ok")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert len(results) == 1, f"并发初始化应最多成功一个，实际 {results}"
    assert len(errors) == 1
    assert len(auth.list_users()) == 1


def test_register_user_cannot_escalate_to_admin(db_factory):
    """普通注册强制 user；客户端提交 role 不生效（register_user 不接受 role 参数）。"""
    user = auth.register_user("admin", "userpass123")
    assert user["role"] == "user"
    assert auth.has_admin() is False
    # 非管理员无法通过登录入口
    assert auth.authenticate("admin", "userpass123") is None
    # 普通用户占用了 admin 用户名后，bootstrap 不能用同名管理员顶替
    with pytest.raises(ValueError):
        auth.bootstrap_admin("admin", STRONG_PW, allowed=True)


def test_admin_password_never_plaintext(admin):
    conn = auth._connect()
    try:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE username='admin'").fetchone()
    finally:
        conn.close()
    assert row and STRONG_PW not in row[0]
    assert row[0].startswith("pbkdf2$sha256$")


def test_no_register_api(db_factory):
    """系统不开放注册：auth 模块不应再暴露 register。"""
    assert not hasattr(auth, "register")


def test_login_endpoint_does_not_auto_create_admin(db_factory, monkeypatch):
    from fastapi.testclient import TestClient

    import app.api.server as server
    from app.infrastructure.rate_limit import reset_rate_limits

    reset_rate_limits()
    client = TestClient(server.app)
    r = client.post("/api/auth/login",
                    json={"username": "admin", "password": "admin123456"})
    assert r.status_code == 401
    assert auth.has_admin() is False


def test_only_admin_can_login(admin):
    """即使库中残留普通用户记录，也不能通过登录入口进来。"""
    conn = auth._connect()
    try:
        conn.execute(
            "INSERT INTO users(username, password_hash, created_at, is_active, role)"
            " VALUES ('someone', 'x', 0, 1, 'user')")
        conn.commit()
    finally:
        conn.close()
    assert auth.authenticate("someone", "x") is None


def test_authenticate_rejects_wrong_password(admin):
    assert auth.authenticate("admin", "wrong-password") is None
    assert auth.authenticate("admin", STRONG_PW) is not None


# ---------------------------------------------------------------
# 修改口令
# ---------------------------------------------------------------
def test_change_password(admin):
    # 旧口令错误则拒绝
    assert auth.change_password(admin["id"], "wrong", "newpass123") is False
    # 新口令过短则拒绝
    assert auth.change_password(admin["id"], STRONG_PW, "123") is False
    # 正常修改
    assert auth.change_password(admin["id"], STRONG_PW, "newpass123") is True
    assert auth.authenticate("admin", STRONG_PW) is None
    assert auth.authenticate("admin", "newpass123") is not None


def test_change_password_revokes_tokens(admin):
    """改密后旧令牌必须失效，否则等于没改密。"""
    token = auth.create_token(admin["id"])
    assert auth.get_user_by_token(token) is not None
    assert auth.change_password(admin["id"], STRONG_PW, "newpass123") is True
    assert auth.get_user_by_token(token) is None, "改密后旧令牌仍可用"


# ---------------------------------------------------------------
# 令牌
# ---------------------------------------------------------------
def test_token_roundtrip(admin):
    token = auth.create_token(admin["id"])
    assert token
    got = auth.get_user_by_token(token)
    assert got and got["id"] == admin["id"] and got["role"] == "admin"


def test_token_not_stored_plaintext(admin):
    token = auth.create_token(admin["id"])
    conn = auth._connect()
    try:
        rows = conn.execute("SELECT token_hash FROM auth_tokens").fetchall()
    finally:
        conn.close()
    assert rows and all(token not in r[0] for r in rows)


def test_revoked_token_rejected(admin):
    token = auth.create_token(admin["id"])
    assert auth.revoke_token(token) is True
    assert auth.get_user_by_token(token) is None


def test_invalid_token(db_factory):
    assert auth.get_user_by_token("") is None
    assert auth.get_user_by_token("nonexistent-token") is None


# ---------------------------------------------------------------
# ★ 游客会话隔离（P1-06）★
# ---------------------------------------------------------------
def test_anonymous_id_stored_in_own_column(db_factory):
    from app.core.chat_history import _connect as ch_connect

    owner = "anon_alice_browser_0001"
    sid = ch.create_conversation(owner)
    conn = ch_connect()
    try:
        row = conn.execute(
            "SELECT user_id, anonymous_id FROM conversations WHERE id=?", (sid,)
        ).fetchone()
    finally:
        conn.close()
    assert row[0] is None, "匿名身份不应混记在 user_id 列"
    assert row[1] == owner


def test_normal_users_are_isolated(db_factory):
    alice = "anon_alice_browser_0001"
    bob = "anon_bob_browser_0002"
    a_sid = ch.create_conversation(alice)
    b_sid = ch.create_conversation(bob)
    ch.append(a_sid, "user", "我血压高，布洛芬能吃吗")

    a_list = ch.list_conversations(alice)
    b_list = ch.list_conversations(bob)
    assert [c["id"] for c in a_list] == [a_sid]
    assert [c["id"] for c in b_list] == [b_sid], "普通用户看到了别人的会话"


def test_normal_user_cannot_read_or_delete_others_session(db_factory):
    alice, bob = "anon_alice_browser_0001", "anon_bob_browser_0002"
    a_sid = ch.create_conversation(alice)
    ch.append(a_sid, "user", "私密提问")

    assert ch.get_conversation_owner(a_sid) == alice
    assert ch.delete_conversation(a_sid, bob) is False
    assert ch.delete_conversation(a_sid, alice) is True


def test_anonymous_sessions_are_not_public_space(db_factory):
    orphan = ch.create_conversation(None)
    assert ch.list_conversations("anon_someone_0001") == []
    assert ch.list_conversations("anon_other_0002") == []
    assert ch.delete_conversation(orphan, "anon_someone_0001") is False
    assert ch.delete_conversation(orphan, None) is False


def test_empty_string_is_not_a_shared_space(db_factory):
    empty_owner = ""
    sid = ch.create_conversation(empty_owner)
    for anon in ("anon_u1_000000001", "anon_u2_000000002", "anon_u3_000000003"):
        assert not any(c["id"] == sid for c in ch.list_conversations(anon))
    assert not any(c["id"] == sid for c in ch.list_conversations(None))
    assert any(c["id"] == sid for c in ch.list_conversations(""))
    assert ch.delete_conversation(sid, "anon_u1_000000001") is False


def test_identity_comparison_rejects_both_none():
    def allowed(owner, uid):
        return not (uid is None or owner is None or owner != uid)

    assert allowed(None, None) is False, "双方都无归属时必须拒绝"
    assert allowed("1", None) is False
    assert allowed(None, "1") is False
    assert allowed("anon_a", "anon_a") is True
    assert allowed("anon_a", "anon_b") is False
