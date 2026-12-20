"""会话历史 SQLite 持久化测试（多会话管理）。"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.core.chat_history as ch  # noqa: E402


@pytest.fixture()
def db_factory(tmp_path, monkeypatch):
    """用临时数据库隔离测试，避免污染 outputs/chat_history.db。"""
    monkeypatch.setattr(ch, "_DB_PATH", tmp_path / "t.db")
    yield


def test_create_list_delete(db_factory):
    # 显式带归属标识：身份模型改造后，删除必须校验归属（见 delete_conversation）
    owner = "anon_testbrowser00001"
    cid = ch.create_conversation(owner)
    assert cid.startswith("s_")
    convs = ch.list_conversations(owner)
    assert convs[0]["id"] == cid
    assert convs[0]["title"] == ch.DEFAULT_TITLE
    assert convs[0]["msg_count"] == 0

    assert ch.delete_conversation(cid, owner) is True
    assert ch.list_conversations(owner) == []


def test_delete_requires_matching_owner(db_factory):
    """★ 归属不匹配不能删，且无归属者不能删任何会话 ★

    旧行为允许 delete_conversation(cid) 不传 user_id 直接删，
    改造后必须显式传归属——否则任何人都能删别人的会话。
    """
    owner = "anon_testbrowser00001"
    cid = ch.create_conversation(owner)

    # 不传归属（None）→ 拒绝
    assert ch.delete_conversation(cid) is False
    # 归属不匹配 → 拒绝
    assert ch.delete_conversation(cid, "anon_someoneelse02") is False
    # 归属匹配 → 允许
    assert ch.delete_conversation(cid, owner) is True


def test_append_sets_title_from_first_question(db_factory):
    cid = ch.create_conversation()
    ch.append(cid, "user", "孕妇能喝藿香正气水吗？这个药安不安全")
    convs = ch.list_conversations()
    assert convs[0]["title"] == "孕妇能喝藿香正气水吗？这…"  # 12 字 + 省略号


def test_append_order_and_recent(db_factory):
    cid = ch.create_conversation()
    ch.append(cid, "user", "问题1")
    ch.append(cid, "assistant", "回答1")
    ch.append(cid, "user", "问题2")
    hist = ch.get_messages(cid, turns=10)
    assert [h["role"] for h in hist] == ["user", "assistant", "user"]
    assert hist[0]["content"] == "问题1"
    assert hist[-1]["content"] == "问题2"
    # turns=1 → 最近 1 轮（最近 2 条）：回答1 + 问题2
    hist1 = ch.get_messages(cid, turns=1)
    assert [h["content"] for h in hist1] == ["回答1", "问题2"]


def test_get_messages_none_returns_all(db_factory):
    cid = ch.create_conversation()
    for i in range(5):
        ch.append(cid, "user", f"q{i}")
        ch.append(cid, "assistant", f"a{i}")
    assert len(ch.get_messages(cid)) == 10


def test_delete_only_target_session(db_factory):
    owner = "anon_sameowner000001"
    a = ch.create_conversation(owner)
    b = ch.create_conversation(owner)
    ch.append(a, "user", "A 的问题")
    ch.append(b, "user", "B 的问题")
    assert ch.delete_conversation(a, owner) is True
    assert len(ch.list_conversations(owner)) == 1
    assert ch.get_messages(b) == [{"role": "user", "content": "B 的问题"}]


def test_sessions_isolated(db_factory):
    a = ch.create_conversation()
    b = ch.create_conversation()
    ch.append(a, "user", "A 的问题")
    ch.append(b, "user", "B 的问题")
    assert ch.get_messages(a) == [{"role": "user", "content": "A 的问题"}]
    assert ch.get_messages(b) == [{"role": "user", "content": "B 的问题"}]
    assert ch.get_messages("not-exist-1") == []


def test_legacy_single_session_table_is_migrated(db_factory):
    """旧版单会话库（只有 chat_history 表）首次 _connect 必须迁移为 conversations+messages。

    回归点：_connect 若先建 messages 表，_migrate 看到的 messages 恒为"已存在"，
    迁移分支永不执行，旧库数据静默不可见。
    """
    import sqlite3
    conn = sqlite3.connect(str(ch._DB_PATH))
    conn.execute(
        "CREATE TABLE chat_history ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, "
        "content TEXT, created_at REAL)")
    conn.execute("INSERT INTO chat_history(session_id, role, content, created_at) "
                 "VALUES ('s_legacy1','user','旧版问题','1.0')")
    conn.commit()
    conn.close()

    convs = ch.list_conversations()
    assert [c["id"] for c in convs] == ["s_legacy1"], "旧会话未迁入 conversations"
    assert convs[0]["msg_count"] == 1
    assert ch.get_messages("s_legacy1") == [
        {"role": "user", "content": "旧版问题"}]
    # 迁移后新消息仍可正常追加（列名已改为 conversation_id）
    ch.append("s_legacy1", "assistant", "新回答")
    assert ch.get_messages("s_legacy1")[-1]["content"] == "新回答"


def test_p2_migration_adds_user_id_to_existing_db(db_factory):
    """P2 迁移回归：已存在 conversations/messages（无 user_id 列）的旧库，
    首次 _connect 后必须自动补 user_id 列，旧数据保留且归入游客空间。"""
    import sqlite3
    # 手工构造带旧表、无 user_id 列的库
    conn = sqlite3.connect(str(ch._DB_PATH))
    conn.execute(
        "CREATE TABLE conversations ("
        "id TEXT PRIMARY KEY, title TEXT NOT NULL, "
        "created_at REAL NOT NULL, updated_at REAL NOT NULL)")
    conn.execute(
        "CREATE TABLE messages ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, "
        "role TEXT NOT NULL, content TEXT NOT NULL, created_at REAL NOT NULL)")
    conn.execute(
        "INSERT INTO conversations VALUES ('s_old1', '旧会话', 1.0, 1.0)")
    conn.execute(
        "INSERT INTO messages(conversation_id, role, content, created_at) "
        "VALUES ('s_old1', 'user', '旧问题', 1.0)")
    conn.commit()
    conn.close()

    conn = ch._connect()
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(conversations)")]
    finally:
        conn.close()
    assert "user_id" in cols
    # 旧会话保留并落游客空间
    convs = ch.list_conversations()
    assert convs[0]["id"] == "s_old1"
    assert convs[0]["msg_count"] == 1
    assert ch.get_messages("s_old1") == [{"role": "user", "content": "旧问题"}]


def test_message_id_column_migration_and_with_ids(db_factory):
    """V2：messages 表补 message_id 列；历史接口按需返回 message_id（旧行为不变）。"""
    import sqlite3
    conn = sqlite3.connect(str(ch._DB_PATH))
    conn.execute(
        "CREATE TABLE conversations ("
        "id TEXT PRIMARY KEY, title TEXT NOT NULL, "
        "created_at REAL NOT NULL, updated_at REAL NOT NULL, user_id TEXT)")
    conn.execute(
        "CREATE TABLE messages ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, "
        "role TEXT NOT NULL, content TEXT NOT NULL, created_at REAL NOT NULL)")
    conn.execute("INSERT INTO conversations VALUES ('s_v1', '旧会话', 1.0, 1.0, NULL)")
    conn.execute(
        "INSERT INTO messages(conversation_id, role, content, created_at) "
        "VALUES ('s_v1', 'assistant', '旧回答', 1.0)")
    conn.commit()
    conn.close()

    cid = ch.create_conversation("anon_owner_msgid_0001")
    ch.append(cid, "user", "问题")
    ch.append(cid, "assistant", "回答", message_id="msg-uuid-0001")

    # 旧消息迁移后 message_id 为 NULL
    old = ch.get_messages("s_v1", with_ids=True)
    assert old == [{"role": "assistant", "content": "旧回答", "message_id": None}]
    # 新消息携带 message_id
    rows = ch.get_messages(cid, with_ids=True)
    assert rows[0]["message_id"] is None
    assert rows[1]["message_id"] == "msg-uuid-0001"
    # 默认调用不改变原有返回结构（兼容旧调用方）
    assert ch.get_messages(cid) == [
        {"role": "user", "content": "问题"},
        {"role": "assistant", "content": "回答"},
    ]