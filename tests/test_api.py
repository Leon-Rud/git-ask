import logging

import httpx
import pytest

from app.errors import RepoTooLargeError
from app.routers import ingest
from app.services import embeddings, retriever
from conftest import collection_names, fake_ollama, make_chunks

URL = "https://github.com/owner/repo"


@pytest.fixture
def cloned(tmp_path, monkeypatch):
    """Skip the network: every clone returns this local folder."""
    repo = tmp_path / "clone"
    repo.mkdir()
    calls = []

    def fake_clone(url, token=None):
        calls.append((url, token))
        return str(repo)
    monkeypatch.setattr(ingest, "clone_repo", fake_clone)
    monkeypatch.setattr(ingest, "cleanup_repo", lambda path: None)
    return repo, calls


# --- ingest ---

def test_ingest_status_query_round_trip(client, db, cloned):
    repo, calls = cloned
    (repo / "main.py").write_text("def hello():\n    return 'hi there'\n")

    res = client.post("/api/ingest", json={"repo_url": "https://github.com/vercel/next.js/tree/main", "token": "abc"})
    assert res.status_code == 200
    assert res.json()["repo_name"] == "vercel--next.js"
    assert calls == [("https://github.com/vercel/next.js", "abc")]

    res = client.get("/api/status/vercel--next.js")
    assert res.json() == {"repo_name": "vercel--next.js", "ingested": True, "chunk_count": 1}

    res = client.post("/api/query", json={"repo_name": "vercel--next.js", "question": "what?"})
    assert res.status_code == 200
    assert res.json()["answer"] == "the answer"
    assert res.json()["sources"][0]["file_path"] == "main.py"


def test_similar_repo_names_do_not_share_data(client, db, cloned):
    repo, _ = cloned
    (repo / "main.py").write_text("def hello():\n    return 'hi there'\n")
    first = client.post("/api/ingest", json={"repo_url": "https://github.com/a-b/c"}).json()["repo_name"]
    second = client.post("/api/ingest", json={"repo_url": "https://github.com/a/b-c"}).json()["repo_name"]
    assert first != second
    assert sorted(collection_names(db)) == sorted([first, second])


def test_ingest_bad_token_is_400(client):
    res = client.post("/api/ingest", json={"repo_url": URL, "token": "bad token"})
    assert res.status_code == 400
    assert "bad token" not in res.text


@pytest.mark.parametrize("files", [{}, {"a.py": "x"}])
def test_ingest_with_nothing_to_index_is_400(client, db, cloned, files):
    repo, _ = cloned
    for name, text in files.items():
        (repo / name).write_text(text)
    res = client.post("/api/ingest", json={"repo_url": URL})
    assert res.status_code == 400
    assert client.get("/api/status/owner--repo").json()["ingested"] is False


def test_ingest_too_large_is_413(client, cloned, monkeypatch):
    def too_large(path):
        raise RepoTooLargeError("Repository is too large.")
    monkeypatch.setattr(ingest, "collect_files", too_large)
    res = client.post("/api/ingest", json={"repo_url": URL})
    assert res.status_code == 413
    assert "too large" in res.json()["detail"]


@pytest.mark.parametrize("error", [httpx.ConnectError, RuntimeError, ValueError])
def test_ingest_hides_internal_errors(client, db, cloned, monkeypatch, error):
    repo, _ = cloned
    (repo / "main.py").write_text("def hello():\n    return 'hi there'\n")

    def fails(*args, **kwargs):
        raise error("http://ollama.internal:11434 refused")
    monkeypatch.setattr("httpx.post", fails)
    res = client.post("/api/ingest", json={"repo_url": URL})
    assert res.status_code == 500
    assert "ollama.internal" not in res.text
    assert client.get("/api/status/owner--repo").json()["ingested"] is False


# --- query ---

@pytest.mark.parametrize("n, status", [(0, 422), (-1, 422), (21, 422), (1, 200), (20, 200)])
def test_query_limits_n_results(client, db, n, status):
    embeddings.embed_and_store("owner--repo", make_chunks(25))
    res = client.post("/api/query", json={"repo_name": "owner--repo", "question": "q", "n_results": n})
    assert res.status_code == status
    if status == 200:
        assert len(res.json()["sources"]) == n


@pytest.mark.parametrize("length, status", [(4000, 200), (4001, 400)])
def test_query_limits_question_length(client, db, length, status):
    embeddings.embed_and_store("owner--repo", make_chunks(1))
    res = client.post("/api/query", json={"repo_name": "owner--repo", "question": "q" * length})
    assert res.status_code == status


@pytest.mark.parametrize("name", ["ab", "a b c", "-abc", "abc-", "a..b", "a/b/c", "x" * 513])
def test_query_rejects_invalid_repo_name(client, name):
    res = client.post("/api/query", json={"repo_name": name, "question": "q"})
    assert res.status_code == 400
    assert "repo_name" in res.json()["detail"]


def test_query_unknown_repo_is_404_and_creates_nothing(client, db):
    res = client.post("/api/query", json={"repo_name": "owner--unknown", "question": "q"})
    assert res.status_code == 404
    assert res.json()["detail"] == "Repository 'owner--unknown' has not been ingested yet. Please ingest it first."
    assert collection_names(db) == []


@pytest.mark.parametrize("failing_path", ["/api/embed", "/api/generate"])
def test_query_hides_internal_errors(client, db, monkeypatch, failing_path):
    embeddings.embed_and_store("owner--repo", make_chunks(1))

    def fails(url, json, **kwargs):
        if url.endswith(failing_path):
            raise httpx.ConnectError(f"{url} refused")
        return fake_ollama(url, json)
    monkeypatch.setattr("httpx.post", fails)
    res = client.post("/api/query", json={"repo_name": "owner--repo", "question": "q"})
    assert res.status_code == 500
    assert "http" not in res.text and "11434" not in res.text


def test_openai_errors_are_hidden(client, db, monkeypatch):
    embeddings.embed_and_store("owner--repo", make_chunks(1))
    monkeypatch.setattr(retriever, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(retriever, "OPENAI_API_KEY", "sk-example")

    def fails(url, json, **kwargs):
        if "openai" in url:
            raise httpx.ConnectError(f"{url} rejected sk-example")
        return fake_ollama(url, json)
    monkeypatch.setattr("httpx.post", fails)
    res = client.post("/api/query", json={"repo_name": "owner--repo", "question": "q"})
    assert res.status_code == 500
    assert "sk-example" not in res.text and "http" not in res.text


def test_question_text_is_not_logged(client, db, caplog):
    embeddings.embed_and_store("owner--repo", make_chunks(1))
    retriever.log.addHandler(caplog.handler)
    caplog.set_level(logging.DEBUG, logger=retriever.log.name)
    try:
        client.post("/api/query", json={"repo_name": "owner--repo", "question": "my private question"})
    finally:
        retriever.log.removeHandler(caplog.handler)
    assert "Query for 'owner--repo'" in caplog.text
    assert "my private question" not in caplog.text


# --- status ---

def test_status_of_unknown_repo_creates_nothing(client, db):
    assert client.get("/api/status/owner--unknown").json()["ingested"] is False
    assert collection_names(db) == []


def test_status_rejects_invalid_repo_name(client):
    assert client.get("/api/status/-bad-").status_code == 400
