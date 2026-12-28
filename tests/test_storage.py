import httpx
import pytest

from app.errors import RepoNotIngestedError
from app.services import embeddings, retriever
from conftest import collection_names, fake_ollama, make_chunks


def test_store_and_search(db):
    embeddings.embed_and_store("owner--repo", make_chunks(3))
    results = retriever.search_chunks("owner--repo", "what?", n_results=2)
    assert len(results) == 2
    assert results[0]["metadata"]["file_path"] == "main.py"


def test_reingest_replaces_old_data(db):
    embeddings.embed_and_store("owner--repo", make_chunks(5))
    embeddings.embed_and_store("owner--repo", make_chunks(2))
    assert embeddings.find_collection("owner--repo").count() == 2


def test_failed_embedding_leaves_no_partial_collection(db, monkeypatch):
    calls = []

    def fails_in_second_batch(url, json, **kwargs):
        calls.append(url)
        if len(calls) > 150:
            raise httpx.ConnectError("ollama went away")
        return fake_ollama(url, json)

    monkeypatch.setattr("httpx.post", fails_in_second_batch)
    with pytest.raises(Exception, match="ollama went away"):
        embeddings.embed_and_store("owner--repo", make_chunks(250))
    assert len(calls) == 151
    assert collection_names(db) == []


def test_searching_an_unknown_repo_does_not_create_it(db):
    with pytest.raises(RepoNotIngestedError):
        retriever.search_chunks("owner--unknown", "what?")
    assert collection_names(db) == []


def test_database_errors_are_not_reported_as_a_missing_repo(monkeypatch):
    class Broken:
        def get_collection(self, **kwargs):
            raise OSError("disk I/O error")
    monkeypatch.setattr(embeddings, "get_chroma_client", lambda: Broken())
    with pytest.raises(OSError):
        embeddings.find_collection("owner--repo")
