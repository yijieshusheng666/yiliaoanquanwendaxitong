import asyncio

import pytest

from app.core import service


def test_timeout_helper_success():
    async def run():
        async with service._timeout(1):
            await asyncio.sleep(0.01)
        return "ok"

    assert asyncio.run(run()) == "ok"


def test_timeout_helper_uses_python310_fallback(monkeypatch):
    monkeypatch.delattr(asyncio, "timeout", raising=False)

    async def run():
        async with service._timeout(0.02):
            await asyncio.sleep(0.2)

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(run())
