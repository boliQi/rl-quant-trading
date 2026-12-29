"""All Studio tests use a temporary workspace and reject live feed traffic."""

from datetime import datetime

import pytest
from fixtures_market import NOW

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


@pytest.fixture(autouse=True)
def fixed_publication_clock(monkeypatch):
    """Use the fixture's clock for the post-calculation close check as well as data collection."""

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    monkeypatch.setattr("rl_quant_trading.studio.engine.datetime", Clock)
