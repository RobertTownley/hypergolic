
import pytest

from hypergolic.files.language import detect_language


def test_file_tree_requires_session_id(api_client):
    resp = api_client.get("/api/files/tree")
    assert resp.status_code == 422


def test_file_tree_unknown_session_returns_404(api_client):
    resp = api_client.get("/api/files/tree", params={"session_id": "no-such"})
    assert resp.status_code == 404
    assert "session" in resp.json()["detail"].lower()


@pytest.mark.parametrize(
    "filename,expected",
    [
        ("app.py", "python"),
        ("app.ts", "typescript"),
        ("style.css", "css"),
        ("config.yaml", "yaml"),
        ("Dockerfile", "docker"),
        ("Makefile", "makefile"),
        ("data.xml", "xml"),
        ("unknown.zzz", "text"),
    ],
)
def testdetect_language(filename, expected):
    assert detect_language(filename) == expected
