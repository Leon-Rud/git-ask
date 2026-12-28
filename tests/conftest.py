import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import embeddings


class FakeResponse:
    status_code = 200
    text = ""

    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def fake_ollama(url, json, **kwargs):
    """Stands in for Ollama: a small vector per text, and a fixed answer."""
    if url.endswith("/api/embed"):
        return FakeResponse({"embeddings": [[len(t) % 7 + 1.0, 1.0, 0.5] for t in json["input"]]})
    return FakeResponse({"response": "the answer"})


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def db(tmp_path, monkeypatch):
    """An empty ChromaDB in a temp folder, with Ollama faked."""
    monkeypatch.setattr(embeddings, "CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr("httpx.post", fake_ollama)
    return embeddings.get_chroma_client()


def make_chunks(n, path="main.py"):
    return [
        {"content": f"def f{i}(): return {i}", "file_path": path, "extension": ".py",
         "start_line": i + 1, "end_line": i + 1}
        for i in range(n)
    ]


def collection_names(db):
    # list_collections returns names or objects depending on the ChromaDB version
    return [getattr(c, "name", c) for c in db.list_collections()]
