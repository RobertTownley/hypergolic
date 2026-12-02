from unittest.mock import patch

import hypergolic.auth as auth_module


@patch("hypergolic.projects.operations.latest_session_times", return_value={})
def test_readonly_token_allows_get_denies_mutation(_, unauth_client):
    from hypergolic.auth import mint_readonly_token


    tok = mint_readonly_token("s1")
    try:
        unauth_client.cookies.set("h_token", tok)
        assert unauth_client.get("/api/projects").status_code != 403
        assert unauth_client.post("/api/projects", json={}).status_code == 403
    finally:
        auth_module._readonly_token = ""


def test_readonly_token_is_confined_to_its_session(unauth_client):
    from hypergolic.auth import mint_readonly_token


    tok = mint_readonly_token("s1")
    try:
        unauth_client.cookies.set("h_token", tok)
        allowed = [
            "/api/sessions/s1/messages",
            "/api/files/tree?session_id=s1",
            "/api/artifacts?session_id=s1",
        ]
        allowed += [
            "/api/sessions/roles",
            "/api/files/raw/resolve?session_id=s1&path=%2Ftmp%2Fx.html",
        ]
        denied = [
            "/api/sessions/s2/messages",
            "/api/files/tree?session_id=s2",
            "/api/files/raw/s2/x.html",
            "/api/artifacts",
            "/api/artifacts/1?session_id=s1",
            "/api/artifacts?session_id=s1&session_id=",
            "/api/harness/files/read?path=hypergolic.db",
            "/api/harness/files/tree",
        ]
        for path in allowed:
            assert unauth_client.get(path).status_code != 403, path
        for path in denied:
            assert unauth_client.get(path).status_code == 403, path
    finally:
        auth_module._readonly_token = ""


def test_no_token_denied(unauth_client):
    assert unauth_client.get("/api/projects").status_code == 403
