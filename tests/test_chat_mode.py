import pytest
from pydantic import ValidationError

from app.api.server import ChatRequest


def test_chat_mode_accepts_supported_values():
    quick = ChatRequest(question="什么是药物相互作用？", mode="quick")
    professional = ChatRequest(question="什么是药物相互作用？", mode="professional")

    assert quick.mode == "quick"
    assert professional.mode == "professional"


def test_chat_mode_defaults_to_quick():
    assert ChatRequest(question="布洛芬怎么用？").mode == "quick"


def test_chat_mode_rejects_unknown_value():
    with pytest.raises(ValidationError):
        ChatRequest(question="测试", mode="invalid")
