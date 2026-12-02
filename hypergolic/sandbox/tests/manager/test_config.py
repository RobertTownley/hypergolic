import re

import pytest

from hypergolic.sandbox.manager.provisioning import (
    _compose_project_name,
    _expose_targets,
    _external_volume_names,
    _find_default_service,
    _inject_dynamic_port_publishing,
    _label_value,
)
from hypergolic.sandbox.manager.types import ComposeConfig, ComposeService, SandboxError


@pytest.mark.parametrize("session_id, sandbox_id, expected", [
    ("abc123-def456", "my-tool", "hgmytoolabc123def456"),
    ("CXPP279VEF4K", "python_lab", "hgpythonlabcxpp279vef4k"),
    ("a" * 40, "tool", "hgtool" + "a" * 12),
    ("abc123", "python_lab_uv", "hgpythonlabuvabc123"),
])
def test_compose_project_name(session_id, sandbox_id, expected):
    name = _compose_project_name(session_id, sandbox_id)
    assert name == expected
    assert re.match(r"^[a-z0-9]+$", name)


@pytest.mark.parametrize("app_labels, proxy_labels", [
    ({"hypergolic.default": "true"}, None),
    (["hypergolic.default=true"], None),
    (None, {"hypergolic.role": "proxy"}),
    (None, ["hypergolic.role=proxy"]),
])
def test_find_default_service_resolves_app(app_labels, proxy_labels):
    services: dict[str, ComposeService] = {}
    if proxy_labels is not None:
        services["proxy"] = {"image": "nginx", "labels": proxy_labels}
    app: ComposeService = {"image": "ubuntu"}
    if app_labels:
        app["labels"] = app_labels
    services["app"] = app
    services.setdefault("db", {"image": "postgres"})
    assert _find_default_service({"services": services}) == "app"


@pytest.mark.parametrize("services", [
    {},
    {"proxy1": {"image": "nginx", "labels": {"hypergolic.role": "proxy"}}},
])
def test_find_default_service_no_suitable_service(services):
    with pytest.raises(SandboxError, match="No suitable service"):
        _find_default_service({"services": services})


def test_expose_targets_and_publishing():
    config: ComposeConfig = {"services": {
        "api": {"labels": {"hypergolic.expose": "api=8000,metrics=9000"}},
        "db": {"labels": {"hypergolic.description": "db"}},
    }}
    targets = _expose_targets(config)
    assert targets == {"api": ("api", 8000), "metrics": ("api", 9000)}
    _inject_dynamic_port_publishing(config, targets)
    ports = config["services"]["api"]["ports"]
    assert "127.0.0.1::8000" in ports and "127.0.0.1::9000" in ports
    assert "ports" not in config["services"]["db"]
    assert _expose_targets({"services": {"a": {"labels": {}}}}) == {}


def test_label_value_handles_list_and_dict():
    assert _label_value({"k": "v"}, "k") == "v"
    assert _label_value(["k=v", "x=y"], "x") == "y"
    assert _label_value(["k=v"], "missing") is None


def test_external_volume_names():
    config: ComposeConfig = {"volumes": {
        "uv-cache": {"name": "hypergolic-shared-uv-cache", "external": True},
        "unnamed-ext": {"external": True},
        "scratch": {},
        "bare": None,
    }}
    assert _external_volume_names(config) == ["hypergolic-shared-uv-cache", "unnamed-ext"]
    assert _external_volume_names({}) == []
