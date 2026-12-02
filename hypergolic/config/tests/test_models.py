import logging

import pytest

from hypergolic import App, Model, Pricing
from hypergolic.config.models import resolve_model
from hypergolic.harness.app.state import app_context

_PRICING = Pricing(input=1.0, output=2.0, cache_write=1.0, cache_read=0.1)
_NEON = Model(key="neon", label="Neon", id="neon-1", pricing=_PRICING)
_ARGON = Model(key="argon", label="Argon", id="argon-1", pricing=_PRICING)


@pytest.fixture
def app():
    with app_context(App(models=[_NEON, _ARGON], default_model="argon", utility_model="argon")) as a:
        yield a


def test_resolve_model_returns_configured_model(app):
    assert resolve_model("neon") is _NEON


def test_resolve_model_falls_back_to_default_for_unconfigured_key(app, caplog):
    with caplog.at_level(logging.WARNING, logger="hypergolic.config.models"):
        assert resolve_model("High") is _ARGON
    assert "'High' is not configured" in caplog.text
