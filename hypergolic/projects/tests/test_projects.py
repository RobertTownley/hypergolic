from datetime import UTC, datetime

from hypergolic.harness.app.core import App
from hypergolic.harness.app.state import set_app
from hypergolic.projects.operations import (
    list_all_projects,
    project_name,
)
from hypergolic.sessions.usage import SessionUsage, set_session_usage
from tests.conftest import make_project

T0 = datetime(2024, 1, 1, tzinfo=UTC)


def test_list_all_projects_orders_by_default_then_usage_then_registration():
    set_app(App(default_project="p-c"))
    for pid, name in [("p-a", "Alpha"), ("p-b", "Bravo"), ("p-c", "Charlie"), ("p-d", "Delta")]:
        make_project(pid, name, f"/tmp/{pid}")
    set_session_usage(SessionUsage(projects={"p-b": 5, "p-d": 2}))

    assert [p.id for p in list_all_projects()] == ["p-c", "p-b", "p-d", "p-a"]


def test_list_all_projects_without_default_orders_by_usage_then_registration():
    for pid, name in [("p-c", "Charlie"), ("p-a", "Alpha"), ("p-b", "Bravo")]:
        make_project(pid, name, f"/tmp/{pid}")
    set_session_usage(SessionUsage(projects={"p-b": 4, "p-a": 1}))

    assert [p.id for p in list_all_projects()] == ["p-b", "p-a", "p-c"]


def test_project_name_resolves_registered_or_falls_back_to_id():
    make_project("p-named", "Pretty Name", "/tmp/named")
    assert project_name("p-named") == "Pretty Name"
    assert project_name("unregistered-id") == "unregistered-id"


def test_list_projects_endpoint(api_client):
    assert api_client.get("/api/projects").json() == []
    make_project("p-a", "Alpha", "/tmp/alpha")
    make_project("p-b", "Beta", "/tmp/beta")
    set_session_usage(SessionUsage(projects={"p-b": 3}, last_session_at={"p-b": T0}))
    data = api_client.get("/api/projects").json()
    assert [(p["name"], p["last_session_at"] is not None) for p in data] == [("Beta", True), ("Alpha", False)]


def test_project_branches_not_found(api_client):
    resp = api_client.get("/api/projects/nonexistent/branches")
    assert resp.status_code == 404
    assert "not found" in resp.json()["detail"].lower()
