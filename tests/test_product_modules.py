import pytest

from app.db import connection
from app.db.migrate import migrate
from app.services import favorite_service


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, "DB_PATH", tmp_path / "product.db")
    migrate()
    return connection.DB_PATH


def test_favorite_isolated_by_user(isolated_db):
    favorite_service.add_favorite("user_a", "message_001", "药物咨询", "测试回答")
    favorite_service.add_favorite("user_b", "message_002", "另一个咨询", "其他回答")

    a_items = favorite_service.list_favorites("user_a")
    b_items = favorite_service.list_favorites("user_b")

    assert [item["message_id"] for item in a_items] == ["message_001"]
    assert [item["message_id"] for item in b_items] == ["message_002"]


def test_favorite_duplicate_keeps_single_item(isolated_db):
    favorite_service.add_favorite("user_c", "message_003", "标题一", "内容一")
    favorite_service.add_favorite("user_c", "message_003", "标题二", "内容二")

    items = favorite_service.list_favorites("user_c")

    assert len(items) == 1
    assert items[0]["title"] == "标题二"
    assert items[0]["content"] == "内容二"


def test_remove_favorite(isolated_db):
    favorite_service.add_favorite("user_d", "message_004", "标题", "内容")

    assert favorite_service.remove_favorite("user_d", "message_004") is True
    assert favorite_service.list_favorites("user_d") == []


def test_migration_is_idempotent(isolated_db):
    assert "001_product_modules" not in migrate()
