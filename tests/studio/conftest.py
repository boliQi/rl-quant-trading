"""All Studio tests use a temporary workspace and reject live feed traffic."""

import pytest

from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "studio")


@pytest.fixture(autouse=True)
def no_live_provider(monkeypatch):
    def block(*args, **kwargs):
        pytest.fail("A studio test attempted to access a public quote service")

    monkeypatch.setattr(Client, "get", block)
