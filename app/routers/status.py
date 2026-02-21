from fastapi import APIRouter

from app.services.embeddings import get_chroma_client
from app.logger import log

router = APIRouter()


@router.get("/status/{repo_name}")
def get_status(repo_name: str):
    """Check if a repo has been ingested and how many chunks are stored."""
    client = get_chroma_client()

    try:
        collection = client.get_collection(repo_name)
        count = collection.count()
        log.info(f"Status check for '{repo_name}': {count} chunks")
        return {"repo_name": repo_name, "ingested": True, "chunk_count": count}
    except Exception:
        return {"repo_name": repo_name, "ingested": False, "chunk_count": 0}
