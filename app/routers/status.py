from fastapi import APIRouter, HTTPException

from app.services.embeddings import find_collection
from app.services.repo_url import is_valid_collection_name
from app.logger import log

router = APIRouter()


@router.get("/status/{repo_name}")
def get_status(repo_name: str):
    """Check if a repo has been ingested and how many chunks are stored."""
    if not is_valid_collection_name(repo_name):
        raise HTTPException(status_code=400, detail="repo_name is not valid")

    try:
        collection = find_collection(repo_name)
        count = collection.count() if collection is not None else 0
    except Exception as e:
        log.error(f"Status check failed: {e}")
        raise HTTPException(status_code=500, detail="Could not read the database")

    log.info(f"Status check for '{repo_name}': {count} chunks")
    return {"repo_name": repo_name, "ingested": count > 0, "chunk_count": count}
