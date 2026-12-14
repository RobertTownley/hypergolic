import logging

import pytest

from hypergolic import EFFORT_LEVELS, App, BedrockConverse, Gemini, Model, Pricing
from hypergolic.config.models import GEMINI_EFFORT_LEVELS, resolve_model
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


def test_supported_efforts_by_provider_and_thinking():
    assert _NEON.supported_efforts() == EFFORT_LEVELS
    no_think = _NEON.model_copy(update={"adaptive_thinking": False})
    assert no_think.supported_efforts() == ()
    converse = Model(key="c", label="C", id="ergo-1", provider=BedrockConverse(aws_region="us-east-1"), pricing=_PRICING)
    assert converse.supported_efforts() == ()
    gemini_native = Model(key="g", label="G", id="g-1", provider=Gemini(), pricing=_PRICING)
    assert gemini_native.supported_efforts() == GEMINI_EFFORT_LEVELS
    gemini_proxy = Model(key="gp", label="GP", id="gemini-4-neon", pricing=_PRICING)
    assert gemini_proxy.supported_efforts() == GEMINI_EFFORT_LEVELS
    explicit = Model(key="e", label="E", id="e-1", pricing=_PRICING, efforts=("low", "high"))
    assert explicit.supported_efforts() == ("low", "high")


def test_model_validates_effort_in_explicit_efforts():
    with pytest.raises(ValueError, match="not in efforts"):
        Model(key="e", label="E", id="e-1", pricing=_PRICING, effort="max", efforts=("low", "high"))


def test_adapt_effort_and_output_config():
    gemini = Model(key="gp", label="GP", id="gemini-4-neon", pricing=_PRICING, effort="medium")
    assert gemini.adapt_effort(None) is None
    assert gemini.adapt_effort("low") == "low"
    assert gemini.adapt_effort("max") == "high"
    assert gemini.output_config() == {"effort": "medium"}
    assert gemini.output_config("low") == {"effort": "low"}

    no_think = _NEON.model_copy(update={"adaptive_thinking": False})
    assert no_think.adapt_effort("high") is None
    assert no_think.output_config("high") is None

    mid_only = Model(key="m", label="M", id="m-1", pricing=_PRICING, efforts=("medium", "high"))
    assert mid_only.adapt_effort("low") == "medium"


def test_model_validates_effort_against_supported_efforts():
    with pytest.raises(ValueError, match="not in efforts"):
        Model(key="g", label="G", id="gemini-4-neon", pricing=_PRICING, effort="max")
    with pytest.raises(ValueError, match="not in efforts"):
        Model(key="nt", label="NT", id="nt-1", pricing=_PRICING, adaptive_thinking=False, effort="high")


def test_model_and_pricing_forbid_extra_fields():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Pricing.model_validate({"input": 1.0, "output": 2.0, "cache_write": 1.0, "cache_read": 0.1, "bogus": 1.0})
    with pytest.raises(ValidationError):
        Model.model_validate({"key": "x", "label": "X", "id": "x-1", "pricing": _PRICING, "bogus": "nope"})
