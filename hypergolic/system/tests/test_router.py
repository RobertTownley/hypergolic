"""Tests for the /api/system router."""

from calendar import Day
from datetime import time
from unittest.mock import patch

from hypergolic import App, Bedrock, Model, Pricing
from hypergolic.config.models import DEFAULT_MODELS, WEEKDAYS, WorkingHours
from hypergolic.harness.app import state as app_state
from hypergolic.sessions.usage import SessionUsage, set_session_usage


def test_open_url_http_invokes_webbrowser(api_client):
    with patch("hypergolic.system.router.webbrowser.open", return_value=True) as mock_open:
        resp = api_client.post("/api/system/open-url", json={"url": "http://example.com"})
    assert resp.status_code == 200
    assert resp.json() == {"opened": True}
    mock_open.assert_called_once_with("http://example.com")


def test_open_url_https_invokes_webbrowser(api_client):
    with patch("hypergolic.system.router.webbrowser.open", return_value=True) as mock_open:
        resp = api_client.post("/api/system/open-url", json={"url": "https://example.com/path?q=1"})
    assert resp.status_code == 200
    assert resp.json() == {"opened": True}
    mock_open.assert_called_once_with("https://example.com/path?q=1")


def test_open_url_strips_whitespace(api_client):
    with patch("hypergolic.system.router.webbrowser.open", return_value=True) as mock_open:
        resp = api_client.post("/api/system/open-url", json={"url": "  https://example.com  "})
    assert resp.status_code == 200
    mock_open.assert_called_once_with("https://example.com")


def test_open_url_rejects_non_http_scheme(api_client):
    with patch("hypergolic.system.router.webbrowser.open") as mock_open:
        resp = api_client.post("/api/system/open-url", json={"url": "file:///etc/passwd"})
    assert resp.status_code == 400
    mock_open.assert_not_called()


def test_open_url_rejects_javascript_scheme(api_client):
    with patch("hypergolic.system.router.webbrowser.open") as mock_open:
        resp = api_client.post("/api/system/open-url", json={"url": "javascript:alert(1)"})
    assert resp.status_code == 400
    mock_open.assert_not_called()


def test_open_url_returns_opened_false_when_webbrowser_fails(api_client):
    with patch("hypergolic.system.router.webbrowser.open", return_value=False):
        resp = api_client.post("/api/system/open-url", json={"url": "https://example.com"})
    assert resp.status_code == 200
    assert resp.json() == {"opened": False}


def test_get_system_config_lists_default_models(api_client):
    resp = api_client.get("/api/system/config")
    assert resp.status_code == 200
    data = resp.json()
    assert [m["key"] for m in data["models"]] == ["sonnet", "haiku", "opus", "fable"]
    assert [m["key"] for m in data["models"] if m["is_default"]] == ["sonnet"]
    assert data["default_role"] == "generalist"
    assert data["default_project"] is None
    assert isinstance(data["truncate_token_threshold"], int)


def test_get_system_config_reflects_app_setting(api_client, monkeypatch):
    class _FakeApp:
        default_model = "opus"
        truncate_token_threshold = 42_000
        working_hours = None
        models = DEFAULT_MODELS

    monkeypatch.setattr(app_state, "_current_app", _FakeApp())
    resp = api_client.get("/api/system/config")
    assert resp.status_code == 200
    assert [m["key"] for m in resp.json()["models"] if m["is_default"]] == ["opus"]
    assert resp.json()["truncate_token_threshold"] == 42_000


def test_get_system_config_omits_unset_working_hours(api_client):
    assert api_client.get("/api/system/config").json()["working_hours"] is None


def test_get_system_config_serializes_working_hours(api_client, monkeypatch):
    class _FakeApp:
        def __init__(self) -> None:
            self.default_model = "sonnet"
            self.truncate_token_threshold = 42_000
            self.working_hours = (
                WorkingHours(start=time(12), end=time(17), days=WEEKDAYS),
                WorkingHours(start=time(22), end=time(1), days=frozenset({Day.SATURDAY})),
            )
            self.working_hours_message = "Not now"
            self.models = DEFAULT_MODELS

    monkeypatch.setattr(app_state, "_current_app", _FakeApp())
    config = api_client.get("/api/system/config").json()["working_hours"]
    assert config["message"] == "Not now"
    first, second = config["windows"]
    assert (first["start"], first["end"], sorted(first["days"])) == ("12:00:00", "17:00:00", [0, 1, 2, 3, 4])
    assert (second["start"], second["end"], second["days"]) == ("22:00:00", "01:00:00", [5])


def test_get_system_config_describes_each_model(api_client, monkeypatch):
    neon = Pricing(input=3.0, output=15.0, cache_write=3.0, cache_read=0.15)
    app = App(
        models=[
            Model(key="neon", label="Neon", id="gemini-4-neon", pricing=neon, effort="medium"),
            Model(key="br", label="Bedrock Opus", id="b-1", provider=Bedrock(), pricing=neon),
            Model(key="fast", label="Fast", id="f-1", pricing=neon, adaptive_thinking=False),
        ],
        default_model="br",
        utility_model="neon",
    )
    monkeypatch.setattr(app_state, "_current_app", app)
    models = api_client.get("/api/system/config").json()["models"]
    assert models == [
        {
            "key": "br",
            "label": "Bedrock Opus",
            "provider": "Bedrock",
            "pricing": neon.model_dump(),
            "is_default": True,
            "default_effort": None,
            "supported_efforts": ["low", "medium", "high", "xhigh", "max"],
        },
        {
            "key": "neon",
            "label": "Neon",
            "provider": "Anthropic",
            "pricing": neon.model_dump(),
            "is_default": False,
            "default_effort": "medium",
            "supported_efforts": ["low", "medium", "high"],
        },
        {
            "key": "fast",
            "label": "Fast",
            "provider": "Anthropic",
            "pricing": neon.model_dump(),
            "is_default": False,
            "default_effort": None,
            "supported_efforts": [],
        },
    ]


def test_get_system_config_orders_models_by_default_then_usage_and_returns_defaults(api_client, monkeypatch):
    app = App(default_model="haiku", default_role="researcher", default_project="proj-x")
    monkeypatch.setattr(app_state, "_current_app", app)
    set_session_usage(SessionUsage(models={"fable": 5, "opus": 2, "sonnet": 10}))

    data = api_client.get("/api/system/config").json()
    assert [m["key"] for m in data["models"]] == ["haiku", "sonnet", "fable", "opus"]
    assert data["default_role"] == "researcher"
    assert data["default_project"] == "proj-x"
