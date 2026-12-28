import httpx

from app.errors import RepoNotIngestedError, UserFacingError
from app.config import (
    OLLAMA_BASE_URL, OLLAMA_MODEL,
    LLM_PROVIDER, OPENAI_API_KEY, OPENAI_MODEL,
)
from app.services.embeddings import find_collection
from app.logger import log


def search_chunks(repo_name: str, query: str, n_results: int = 5) -> list[dict]:
    """Search ChromaDB for chunks relevant to the query.

    Returns the top matching chunks with their metadata and distance scores.
    ChromaDB handles embedding the query automatically using the same
    Ollama embedding function we used during ingestion.
    """
    collection = find_collection(repo_name)

    if collection is None or collection.count() == 0:
        raise RepoNotIngestedError(f"Repository '{repo_name}' has not been ingested yet. Please ingest it first.")

    results = collection.query(
        query_texts=[query],
        n_results=n_results,
    )

    # ChromaDB returns lists of lists (one per query text), we only have one query
    chunks = []
    for i in range(len(results["ids"][0])):
        chunks.append({
            "content": results["documents"][0][i],
            "metadata": results["metadatas"][0][i],
            "distance": results["distances"][0][i],
        })

    return chunks


def build_prompt(query: str, chunks: list[dict], repo_name: str = "") -> str:
    """Build the prompt that goes to the LLM with the retrieved context."""
    context_parts = []
    for chunk in chunks:
        meta = chunk["metadata"]
        header = f"--- {meta['file_path']} (lines {meta['start_line']}-{meta['end_line']}) ---"
        context_parts.append(f"{header}\n{chunk['content']}")

    context = "\n\n".join(context_parts)

    repo_line = f"You are answering questions about the '{repo_name}' repository.\n" if repo_name else ""

    prompt = f"""{repo_line}Use the code snippets below to answer the user's question.
If the answer isn't in the provided code, say so honestly.
Reference specific files and line numbers when relevant.
Keep your answer concise and focused.

CODE CONTEXT:
{context}

QUESTION: {query}"""

    return prompt


def ask_llm(prompt: str) -> str:
    """Send a prompt to the configured LLM provider and get the response.

    Supports "ollama" (local, default) and "openai" (requires API key).
    Set LLM_PROVIDER in your .env file to switch.
    """
    if LLM_PROVIDER == "openai":
        return _ask_openai(prompt)
    return _ask_ollama(prompt)


def _ask_ollama(prompt: str) -> str:
    url = f"{OLLAMA_BASE_URL}/api/generate"
    try:
        resp = httpx.post(url, json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
        }, timeout=120)
        resp.raise_for_status()
    except httpx.HTTPError as e:
        log.error(f"Ollama request failed: {e}")
        raise UserFacingError("Failed to get response from Ollama. Make sure it is running and the model is pulled.") from e
    return resp.json()["response"]


def _ask_openai(prompt: str) -> str:
    if not OPENAI_API_KEY:
        raise UserFacingError("OPENAI_API_KEY is required when LLM_PROVIDER is 'openai'")

    try:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
            json={
                "model": OPENAI_MODEL,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
    except httpx.HTTPError as e:
        log.error(f"OpenAI request failed: {e}")
        raise UserFacingError("Failed to get response from OpenAI. Check the server log for details.") from e
    return resp.json()["choices"][0]["message"]["content"]


def query_repo(repo_name: str, question: str, n_results: int = 5) -> dict:
    """Full RAG pipeline: retrieve relevant chunks and generate an answer."""
    log.info(f"Query for '{repo_name}' ({len(question)} characters)")

    chunks = search_chunks(repo_name, question, n_results=n_results)

    if not chunks:
        return {
            "answer": "No relevant code found for your question. Make sure the repository has been ingested first.",
            "sources": [],
        }

    prompt = build_prompt(question, chunks, repo_name=repo_name)
    answer = ask_llm(prompt)

    sources = []
    for chunk in chunks:
        meta = chunk["metadata"]
        sources.append({
            "file_path": meta["file_path"],
            "start_line": meta["start_line"],
            "end_line": meta["end_line"],
            "distance": chunk["distance"],
        })

    log.info(f"Generated answer using {len(sources)} sources")

    return {
        "answer": answer,
        "sources": sources,
    }
