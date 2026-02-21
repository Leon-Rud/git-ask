import requests

from app.config import OLLAMA_BASE_URL, OLLAMA_MODEL
from app.services.embeddings import get_or_create_collection
from app.logger import log


def search_chunks(repo_name: str, query: str, n_results: int = 5) -> list[dict]:
    """Search ChromaDB for chunks relevant to the query.

    Returns the top matching chunks with their metadata and distance scores.
    ChromaDB handles embedding the query automatically using the same
    Ollama embedding function we used during ingestion.
    """
    collection = get_or_create_collection(repo_name)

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


def build_prompt(query: str, chunks: list[dict]) -> str:
    """Build the prompt that goes to the LLM with the retrieved context."""
    context_parts = []
    for chunk in chunks:
        meta = chunk["metadata"]
        header = f"--- {meta['file_path']} (lines {meta['start_line']}-{meta['end_line']}) ---"
        context_parts.append(f"{header}\n{chunk['content']}")

    context = "\n\n".join(context_parts)

    prompt = f"""You are a helpful assistant that answers questions about a code repository.
                Use the code snippets below to answer the user's question. 
                If the answer isn't in the provided code, say so.
                Reference specific files and line numbers when possible.

CODE CONTEXT:
{context}

QUESTION: {query}"""

    return prompt


def ask_llm(prompt: str) -> str:
    """Send a prompt to Ollama and get the response."""
    url = f"{OLLAMA_BASE_URL}/api/generate"

    try:
        resp = requests.post(url, json={
            "model": OLLAMA_MODEL,
            "prompt": prompt,
            "stream": False,
        }, timeout=120)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.error(f"Ollama request failed: {e}")
        raise RuntimeError(f"Failed to get response from Ollama: {e}")

    return resp.json()["response"]


def query_repo(repo_name: str, question: str, n_results: int = 5) -> dict:
    """Full RAG pipeline: retrieve relevant chunks and generate an answer."""
    log.info(f"Query for '{repo_name}': {question}")

    chunks = search_chunks(repo_name, question, n_results=n_results)

    if not chunks:
        return {
            "answer": "No relevant code found for your question. Make sure the repository has been ingested first.",
            "sources": [],
        }

    prompt = build_prompt(question, chunks)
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
