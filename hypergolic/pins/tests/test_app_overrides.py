from hypergolic.harness.app.core import App
from hypergolic.harness.primitives.bundles import Role
from hypergolic.output import REVIEW_OUTPUT, TASK_OUTPUT
from hypergolic.pins.app_overrides import overridden_app


def _app() -> App:
    app = App(truncate_token_threshold=100)
    app.register_roles([Role(id="reviewer", name="Reviewer", prompt="r", output_format=REVIEW_OUTPUT)])
    return app


def test_override_sets_values_on_a_copy():
    base = _app()
    app = overridden_app(base, {"truncate_token_threshold": 7})
    assert app.truncate_token_threshold == 7
    assert base.truncate_token_threshold == 100
    assert app.roles is base.roles



def test_role_prompt_override_replaces_only_that_role():
    base = _app()
    base.register_roles([Role(id="worker", name="Worker", prompt="w", output_format=TASK_OUTPUT)])
    app = overridden_app(base, {"role_prompts": {"reviewer": "new"}})
    assert [r.prompt for r in app.roles] == ["new", "w"]
    assert [r.prompt for r in base.roles] == ["r", "w"]
    assert not hasattr(app, "role_prompts")
