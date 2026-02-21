from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_check():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_ingest_rejects_non_github_url():
    res = client.post("/api/ingest", json={"repo_url": "https://gitlab.com/owner/repo"})
    assert res.status_code == 400
    assert "GitHub" in res.json()["detail"]


def test_ingest_rejects_invalid_url():
    res = client.post("/api/ingest", json={"repo_url": "not-a-url"})
    assert res.status_code == 400


def test_query_rejects_empty_repo_name():
    res = client.post("/api/query", json={"repo_name": "  ", "question": "what does this do?"})
    assert res.status_code == 400
    assert "repo_name" in res.json()["detail"]


def test_query_rejects_empty_question():
    res = client.post("/api/query", json={"repo_name": "owner-repo", "question": "  "})
    assert res.status_code == 400
    assert "question" in res.json()["detail"]
