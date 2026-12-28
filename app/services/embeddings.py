import httpx
import chromadb
from chromadb.api.types import EmbeddingFunction, Documents, Embeddings

from app.config import OLLAMA_BASE_URL, OLLAMA_EMBED_MODEL, CHROMA_PERSIST_DIR
from app.logger import log


class OllamaEmbedder(EmbeddingFunction):
    """Call Ollama's /api/embed endpoint directly with httpx.

    ChromaDB's built-in OllamaEmbeddingFunction has compatibility issues
    between chromadb and ollama package versions, so we roll our own.
    """

    def __call__(self, input: Documents) -> Embeddings:
        # Ollama returns 400 if any input string is empty
        cleaned = [text if text.strip() else " " for text in input]
        # truncate any text that's too long for the model's context window
        cleaned = [text[:2000] for text in cleaned]

        # embed one at a time to avoid combined input exceeding context length
        all_embeddings = []
        for text in cleaned:
            resp = httpx.post(
                f"{OLLAMA_BASE_URL}/api/embed",
                json={"model": OLLAMA_EMBED_MODEL, "input": [text]},
                timeout=120,
            )
            if resp.status_code != 200:
                log.error(f"Ollama embed failed ({resp.status_code}): {resp.text[:200]}")
            resp.raise_for_status()
            all_embeddings.extend(resp.json()["embeddings"])
        return all_embeddings


def get_chroma_client():
    """Create a persistent ChromaDB client."""
    return chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)


def get_embedding_function():
    return OllamaEmbedder()


def get_or_create_collection(repo_name: str):
    """Get or create a ChromaDB collection for a repo.

    Each repo gets its own collection so data stays separate.
    The embedding function is attached to the collection — ChromaDB
    will automatically call Ollama to embed text when we add documents
    or run queries.
    """
    client = get_chroma_client()
    embedding_fn = get_embedding_function()

    collection = client.get_or_create_collection(
        name=repo_name,
        embedding_function=embedding_fn,
        metadata={"hnsw:space": "cosine"},
    )
    return collection


def _is_missing(error: Exception) -> bool:
    """True if ChromaDB is saying the collection doesn't exist.

    The exception class changed between ChromaDB versions, so check the message too.
    """
    return type(error).__name__ == "NotFoundError" or "does not exist" in str(error).lower()


def find_collection(repo_name: str):
    """Get an existing collection, or None. Never creates one."""
    client = get_chroma_client()
    try:
        return client.get_collection(
            name=repo_name,
            embedding_function=get_embedding_function(),
        )
    except Exception as e:
        if _is_missing(e):
            return None
        raise


def embed_and_store(repo_name: str, chunks: list[dict]):
    """Embed all chunks and store them in ChromaDB.

    Takes the output from chunker.chunk_files() and stores everything
    in a collection named after the repo. If the collection already exists,
    it gets deleted first so we start fresh (no stale data from old ingests).
    If embedding fails halfway, the partial collection is removed, so a repo
    is either fully stored or not stored at all.
    """
    chunks = [c for c in chunks if c is not None]
    if not chunks:
        log.warning("No chunks to embed")
        return

    log.info(f"Embedding {len(chunks)} chunks for repo '{repo_name}'")

    # wipe old data for this repo so re-ingesting is clean
    # in production I would do incremental updates — compare git SHAs,
    # find changed files, and only re-embed those instead of wiping everything
    client = get_chroma_client()
    try:
        client.delete_collection(repo_name)
        log.info(f"Deleted existing collection '{repo_name}'")
    except Exception as e:
        if not _is_missing(e):
            raise
        log.info("No collection to delete")

    collection = get_or_create_collection(repo_name)

    # ChromaDB needs: ids, documents, and metadatas
    # we pass documents (the text) and ChromaDB handles embedding via
    # the OllamaEmbeddingFunction we attached to the collection
    ids = []
    documents = []
    metadatas = []

    for i, chunk in enumerate(chunks):
        chunk_id = f"{repo_name}_{chunk['file_path']}_{i}"
        ids.append(chunk_id)
        documents.append(chunk["content"])
        metadatas.append({
            "file_path": chunk["file_path"],
            "extension": chunk["extension"],
            "start_line": chunk["start_line"],
            "end_line": chunk["end_line"],
        })

    # ChromaDB has a limit on how many we can add at once,
    # so we batch in groups of 100
    batch_size = 100
    try:
        for start in range(0, len(ids), batch_size):
            end = start + batch_size
            collection.add(
                ids=ids[start:end],
                documents=documents[start:end],
                metadatas=metadatas[start:end],
            )
            log.info(f"Stored batch {start // batch_size + 1} ({min(end, len(ids))}/{len(ids)} chunks)")
    except Exception:
        log.error(f"Embedding failed, removing partial collection '{repo_name}'")
        try:
            client.delete_collection(repo_name)
        except Exception as e:
            log.error(f"Could not remove partial collection: {e}")
        raise

    log.info(f"Done — stored {len(ids)} chunks in collection '{repo_name}'")
