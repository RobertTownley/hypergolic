



def test_git_status_requires_session_id(api_client):
    resp = api_client.get("/api/git/status")
    assert resp.status_code == 422


def test_git_status_unknown_session_returns_404(api_client):
    resp = api_client.get("/api/git/status", params={"session_id": "no-such"})
    assert resp.status_code == 404
    assert "session" in resp.json()["detail"].lower()
