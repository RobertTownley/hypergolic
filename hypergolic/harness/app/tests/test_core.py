"""Tests for hypergolic.harness.app.core."""

from datetime import time
from unittest.mock import patch

import pytest

from hypergolic.config.models import DEFAULT_MODELS, Model, Pricing, WorkingHours
from hypergolic.config.settings import DEFAULT_TRUNCATE_TOKEN_THRESHOLD
from hypergolic.harness.app.core import App
from hypergolic.harness.primitives.bundles import Role
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.project import Project
from tests._factories import build_skill, build_workflow


async def _noop(inp, ctx):
    return "ok"


def _tool(tid: str = "t1") -> Tool:
    return Tool(approval="ALLOW", id=tid, name=tid, description="d", run=_noop)


def _role(rid: str = "r1") -> Role:
    return Role(id=rid, name=rid, prompt="test")


def _project(pid: str = "p1") -> Project:
    return Project(id=pid, name=pid, description="d", git_root="/tmp/p1")


def test_app_default_construction():
    app = App()
    assert app.truncate_token_threshold == DEFAULT_TRUNCATE_TOKEN_THRESHOLD
    assert app.default_model == "sonnet"
    assert app.default_role == "generalist"
    assert app.default_project is None
    assert app.utility_model == "haiku"
    assert app.models == DEFAULT_MODELS
    assert app.projects == []
    assert app.tools == []
    assert app.roles == []
    assert app.skills == []
    assert app.workflows == []
    assert app._mcp_servers == {}


def test_app_custom_construction():
    app = App(
        truncate_token_threshold=100_000,
        default_model="opus",
        default_role="reviewer",
        default_project="proj-a",
    )
    assert app.truncate_token_threshold == 100_000
    assert app.default_model == "opus"
    assert app.default_role == "reviewer"
    assert app.default_project == "proj-a"


_PRICING = Pricing(input=1.0, output=2.0, cache_write=1.0, cache_read=0.1)


def _model(key: str) -> Model:
    return Model(key=key, label=key.title(), id=f"{key}-id", pricing=_PRICING)


def test_app_models_replace_defaults():
    models = [_model("a"), _model("b"), _model("c"), _model("d"), _model("e")]
    app = App(models=models, default_model="e", utility_model="a")
    assert [m.key for m in app.models] == ["a", "b", "c", "d", "e"]
    assert app.find_model("e") is models[4]
    assert app.find_model("sonnet") is None


@pytest.mark.parametrize(
    "kwargs,match",
    [
        ({"models": []}, "non-empty"),
        ({"models": [_model("a"), _model("a")], "default_model": "a", "utility_model": "a"},
         "Duplicate model key 'a'"),
        ({"models": [_model("a")], "utility_model": "a"}, "default_model 'sonnet' is not a configured model"),
        ({"models": [_model("a")], "default_model": "a"}, "utility_model 'haiku' is not a configured model"),
        ({"default_model": "nope"}, "default_model 'nope'"),
    ],
)
def test_app_rejects_invalid_models(kwargs, match):
    with pytest.raises(ValueError, match=match):
        App(**kwargs)


# Entity types whose getter returns ``None`` for a missing id. ``get_role`` /
# ``get_skill`` share the same register-then-lookup contract. (``get_project``
# is stricter — it raises on an unknown id — and is covered separately below.)
_GETTER_CASES = [
    pytest.param("roles", "register_role", "register_roles",
                 "get_role", _role, id="role"),
    pytest.param("skills", "register_skill", "register_skills",
                 "get_skill", build_skill, id="skill"),
]


@pytest.mark.parametrize("attr, reg_one, reg_many, getter, factory", _GETTER_CASES)
def test_register_and_get_entity(attr, reg_one, reg_many, getter, factory):
    app = App()
    one = factory("a")
    getattr(app, reg_one)(one)
    assert getattr(app, attr) == [one]
    assert getattr(app, getter)("a") == one
    assert getattr(app, getter)("nonexistent") is None

    getattr(app, reg_many)([factory("b"), factory("c")])
    assert len(getattr(app, attr)) == 3


def test_modify_role_leaves_registered_source_untouched():
    source = _role("a")
    app = App()
    app.register_role(source)
    app.modify_role("a", add_dispatch_targets=["worker"])
    assert source.dispatch_targets == []
    assert app.roles[0].dispatch_targets == ["worker"]


def test_get_project_raises_on_unknown_id():
    """A session always references a registered project, so ``get_project``
    raises (rather than returning ``None``) for an unknown id, surfacing a real
    harness bug. ``find_project`` is the soft variant for existence checks."""
    app = App()
    project = _project("a")
    app.register_project(project)

    assert app.get_project("a") is project
    assert app.find_project("a") is project
    assert app.find_project("nonexistent") is None
    with pytest.raises(KeyError):
        app.get_project("nonexistent")

    app.register_projects([_project("b"), _project("c")])
    assert len(app.projects) == 3


# Tools and workflows have no getter; only register-one / register-many.
@pytest.mark.parametrize("attr, reg_one, reg_many, factory", [
    pytest.param("tools", "register_tool", "register_tools", _tool, id="tool"),
    pytest.param("workflows", "register_workflow", "register_workflows",
                 build_workflow, id="workflow"),
])
def test_register_entity_without_getter(attr, reg_one, reg_many, factory):
    app = App()
    getattr(app, reg_one)(factory("a"))
    assert getattr(app, attr)[0].id == "a"
    getattr(app, reg_many)([factory("b"), factory("c")])
    assert len(getattr(app, attr)) == 3


def test_register_mcp_server():
    app = App()
    app.register_mcp_server("my-mcp", url="http://localhost:8080", token="abc")
    assert "my-mcp" in app._mcp_servers
    assert app._mcp_servers["my-mcp"]["url"] == "http://localhost:8080"


def test_validate_delegates_to_validate_app():
    with patch("hypergolic.harness.app.core.validate_app", return_value=[]) as mock:
        app = App()
        result = app._validate()
    mock.assert_called_once_with(app)
    assert result == []


def test_expand_paths_delegates():
    with patch("hypergolic.harness.app.core.expand_paths") as mock:
        app = App()
        app._expand_paths()
    mock.assert_called_once_with(app)


def test_call_delegates_to_run_app():
    with patch("hypergolic.harness.app.core.run_app") as mock:
        app = App()
        app()
    mock.assert_called_once_with(app)


def test_working_hours_accepts_list():
    hours = WorkingHours(start=time(12), end=time(17))
    assert App(working_hours=[hours]).working_hours == (hours,)


@pytest.mark.parametrize(
    "value",
    [[], WorkingHours(start=time(12), end=time(17)), (w for w in ["12:00"])],
    ids=["empty", "bare-window", "generator-of-non-windows"],
)
def test_working_hours_rejects_empty_or_bare_window(value):
    with pytest.raises(ValueError):
        App(working_hours=value)


def test_working_hours_accepts_generator():
    hours = WorkingHours(start=time(12), end=time(17))
    assert App(working_hours=(w for w in [hours])).working_hours == (hours,)


def _test_model(key: str, *, model_id: str | None = None) -> Model:
    return Model(
        key=key,
        label=key.title(),
        id=model_id or f"{key}-1",
        pricing=Pricing(input=1.0, output=2.0, cache_write=1.0, cache_read=0.1),
    )


def test_register_models_replace_and_defaults():
    app = App()
    updated_sonnet = _test_model("sonnet", model_id="claude-sonnet-custom")
    extra = _test_model("neon", model_id="gemini-4-neon")

    app.register_models([updated_sonnet, extra], replace=True, default_model="neon", utility_model="haiku")

    keys = [m.key for m in app.models]
    assert keys.index("sonnet") == [m.key for m in DEFAULT_MODELS].index("sonnet")
    assert keys[-1] == "neon"
    assert app.find_model("sonnet") == updated_sonnet
    assert app.default_model == "neon"
    assert app.utility_model == "haiku"


def test_register_models_rejects_duplicate_in_incoming_batch():
    app = App()
    with pytest.raises(ValueError, match="Duplicate model key"):
        app.register_models([_test_model("x"), _test_model("x")], replace=True)


def test_register_model_and_override_model():
    app = App()
    neon = _test_model("neon", model_id="gemini-4-neon")
    app.register_model(neon)
    assert app.find_model("neon") == neon

    updated = app.override_model("neon", effort="high", label="Neon High")
    assert updated.effort == "high"
    assert updated.label == "Neon High"
    assert app.find_model("neon") == updated

    with pytest.raises(KeyError, match="not configured"):
        app.override_model("missing", effort="low")
    with pytest.raises(ValueError, match="Cannot change model key"):
        app.override_model("neon", key="other")
    with pytest.raises(ValueError, match="not in efforts"):
        app.override_model("neon", effort="max")


def test_remove_model_and_set_defaults():
    app = App(models=[_test_model("a"), _test_model("b"), _test_model("c")], default_model="a", utility_model="b")
    app.remove_model("c")
    assert [m.key for m in app.models] == ["a", "b"]

    with pytest.raises(KeyError, match="not configured"):
        app.remove_model("c")
    with pytest.raises(ValueError, match="default_model"):
        app.remove_model("a")
    with pytest.raises(ValueError, match="utility_model"):
        app.remove_model("b")

    app.set_default_model("b")
    assert app.default_model == "b"
    app.remove_model("a")
    assert [m.key for m in app.models] == ["b"]

    with pytest.raises(ValueError, match="last configured model"):
        app.remove_model("b")

    with pytest.raises(ValueError, match="not a configured model"):
        app.set_utility_model("missing")
