"""自定义模型配置测试：编辑回显所需字段、API Key 不回传明文且留空不覆盖。"""
from app.core import custom_models as cm


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(cm, "MODELS_FILE", tmp_path / "models.json")


def test_public_model_info_has_key_hint_and_never_plaintext(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    added = cm.add_model("https://open.bigmodel.cn/api/paas/v4", "sk-secret-abcd1234",
                         "glm-5.4", protocol="openai", timeout=45, activate=True)
    assert added["key_set"] is True
    assert added["key_hint"] == "••••1234"
    assert "api_key" not in added

    listed = cm.list_models()["models"][0]
    assert listed["model"] == "glm-5.4"
    assert listed["base_url"] == "https://open.bigmodel.cn/api/paas/v4"
    assert listed["protocol"] == "openai"
    assert listed["timeout"] == 45
    assert listed["key_set"] is True
    assert listed["key_hint"] == "••••1234"
    assert "api_key" not in listed


def test_update_with_empty_key_keeps_existing_key(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    item = cm.add_model("https://open.bigmodel.cn/api/paas/v4", "sk-secret-abcd1234",
                        "glm-5.4", protocol="openai", activate=True)
    model_id = item["id"]

    # 编辑时 API Key 留空（前端不回显明文，留空表示不修改）：原 Key 必须保留
    updated = cm.update_model(model_id, "https://open.bigmodel.cn/api/paas/v4",
                              api_key="", model="glm-5.4", protocol="openai",
                              timeout=60)
    assert updated["timeout"] == 60
    assert updated["key_set"] is True
    assert updated["key_hint"] == "••••1234"
    assert cm._stored_key(model_id) == "sk-secret-abcd1234"

    # 输入新 Key 时才替换
    updated2 = cm.update_model(model_id, "https://open.bigmodel.cn/api/paas/v4",
                               api_key="sk-new-key-9999", model="glm-5.4",
                               protocol="openai", timeout=60)
    assert updated2["key_hint"] == "••••9999"
    assert cm._stored_key(model_id) == "sk-new-key-9999"


def test_masked_placeholder_does_not_overwrite_real_key(tmp_path, monkeypatch):
    """编辑弹窗用掩码（含 •）回显；即使误提交掩码也不能覆盖真实 Key。"""
    _isolate(tmp_path, monkeypatch)
    item = cm.add_model("https://open.bigmodel.cn/api/paas/v4", "sk-secret-abcd1234",
                        "glm-5.4", protocol="openai", activate=True)
    model_id = item["id"]
    masked = "•" * 32 + "1234"
    updated = cm.update_model(model_id, "https://open.bigmodel.cn/api/paas/v4",
                              api_key=masked, model="glm-5.4",
                              protocol="openai", timeout=45)
    assert updated["key_set"] is True
    assert updated["key_hint"] == "••••1234"
    assert cm._stored_key(model_id) == "sk-secret-abcd1234"

    # 编辑测试连接传空/掩码时，后端回退使用已保存 Key
    seen = {}

    def fake_list(base, key):
        seen["key"] = key
        return ["glm-5.4"], base

    monkeypatch.setattr(cm, "_list_openai", fake_list)
    res = cm.test_connection("https://open.bigmodel.cn/api/paas/v4",
                             api_key=masked, model_id=model_id,
                             protocol="openai", model="glm-5.4")
    assert res["ok"] is True
    assert seen["key"] == "sk-secret-abcd1234"


def test_model_without_key_reports_not_set(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    item = cm.add_model("http://127.0.0.1:11434", "", "qwen2.5",
                        protocol="ollama", activate=True)
    assert item["key_set"] is False
    assert item["key_hint"] == ""
