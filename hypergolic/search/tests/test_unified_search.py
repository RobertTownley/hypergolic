from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from hypergolic.files.schemas import FileSearchMatch
from hypergolic.sessions.schemas import SessionSearchMatch
from tests.conftest import make_project

ROUTER = "hypergolic.search.router"


@pytest.fixture(autouse=True)
def found():
    with (
        patch(f"{ROUTER}.search_file_names", return_value=[]) as names,
        patch(f"{ROUTER}.search_file_contents", return_value=[]) as contents,
        patch(f"{ROUTER}.search_sessions", return_value=[]) as sessions,
        patch(f"{ROUTER}.get_repo_root", return_value="/tmp") as repo_root,
    ):
        yield SimpleNamespace(names=names, contents=contents, sessions=sessions, repo_root=repo_root)


def _session_match(sid: str) -> SessionSearchMatch:
    return SessionSearchMatch(
        session_id=sid, project_id="proj-1", project_name="P", model="sonnet", created_at="",
        updated_at="", message_count=1, match_text="hit", match_role="user",
    )


def _search(api_client, **body):
    resp = api_client.post("/api/search", json={"query": "x", **body})
    assert resp.status_code == 200
    return resp.json()["matches"]


def test_blank_query_returns_nothing(api_client):
    assert _search(api_client, query="   ") == []


def test_files_mode_returns_name_matches(api_client, found):
    found.names.return_value = [FileSearchMatch(path="src/foo.py")]

    (match,) = _search(api_client, mode="files")

    assert match["type"] == "file"
    assert match["path"] == "src/foo.py"


def test_contents_mode_returns_line_matches(api_client, found):
    found.contents.return_value = [FileSearchMatch(path="src/bar.py", line=10, text="hello world")]

    (match,) = _search(api_client, mode="contents")

    assert (match["line"], match["text"]) == (10, "hello world")


def test_sessions_mode_searches_only_sessions(api_client, found):
    found.sessions.return_value = [_session_match("s1")]

    (match,) = _search(api_client, mode="sessions")

    assert match["type"] == "session"
    assert match["session_id"] == "s1"
    found.names.assert_not_called()
    found.contents.assert_not_called()


def test_all_mode_combines_file_and_session_matches(api_client, found):
    found.names.return_value = [FileSearchMatch(path="found.py")]
    found.sessions.return_value = [_session_match("s1")]

    assert [m["type"] for m in _search(api_client, mode="all")] == ["file", "session"]


def test_all_mode_gives_contents_the_budget_names_left(api_client, found):
    found.names.return_value = [FileSearchMatch(path=f"f{i}.py") for i in range(3)]

    _search(api_client, mode="all", max_file_results=5)

    assert found.contents.call_args.args[4] == 2


def test_all_mode_skips_contents_when_names_fill_the_budget(api_client, found):
    found.names.return_value = [FileSearchMatch(path=f"f{i}.py") for i in range(3)]

    _search(api_client, mode="all", max_file_results=3)

    found.contents.assert_not_called()


def test_unknown_project_is_404(api_client):
    resp = api_client.post("/api/search", json={"query": "foo", "mode": "files", "project_id": "nonexistent"})

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Project not found"


def test_project_id_scopes_the_search_to_its_path(api_client, found):
    make_project("p1", "MyProject", "/tmp/myproject")

    _search(api_client, mode="files", project_id="p1")

    found.repo_root.assert_called_once_with(Path("/tmp/myproject"))
