

def test_delete_session_nonexistent(api_client):
    assert api_client.delete("/api/sessions/does-not-exist").status_code == 200
