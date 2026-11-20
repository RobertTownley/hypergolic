

from hypergolic.docs.operations import (
    slug_from_filename,
    title_from_content,
)


def test_slug_from_filename_readme():
    assert slug_from_filename("README.md") == "readme"


def test_slug_from_filename_regular():
    assert slug_from_filename("getting-started.md") == "getting-started"


def test_title_from_content_with_heading():
    content = "# My Title\n\nSome text here."
    assert title_from_content(content, "anything.md") == "My Title"


def test_title_from_content_no_heading_readme():
    content = "No heading in this file at all."
    assert title_from_content(content, "README.md") == "README"


def test_title_from_content_no_heading_regular():
    content = "No heading in this file at all."
    assert title_from_content(content, "my-doc.md") == "My Doc"


def test_list_docs_returns_entries(api_client):
    response = api_client.get("/api/docs/list")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) > 0
    first = data[0]
    assert "slug" in first
    assert "title" in first
    assert "filename" in first


def test_list_docs_includes_ordered_and_extra(api_client):
    response = api_client.get("/api/docs/list")
    data = response.json()
    slugs = [entry["slug"] for entry in data]
    # Ordered docs should be present (these files exist in the real docs dir)
    assert "readme" in slugs
    assert "installation" in slugs
    # Extra discovered docs (not in DOC_ORDER) should also appear
    assert any(s not in {
        "readme", "installation", "getting-started", "configuration",
        "tools", "workflows", "workflow-reference", "advanced-usage",
    } for s in slugs)


def test_read_doc_readme(api_client):
    response = api_client.get("/api/docs/read/readme")
    assert response.status_code == 200
    data = response.json()
    assert data["slug"] == "readme"
    assert "content" in data
    assert len(data["content"]) > 0


def test_read_doc_regular_slug(api_client):
    response = api_client.get("/api/docs/read/installation")
    assert response.status_code == 200
    data = response.json()
    assert data["slug"] == "installation"
    assert "title" in data
    assert "content" in data


def test_read_doc_not_found(api_client):
    response = api_client.get("/api/docs/read/nonexistent")
    assert response.status_code == 404
