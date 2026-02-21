import re
import shutil
import traceback

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.logger import log
from app.services.github import clone_repo, collect_files, cleanup_repo
from app.services.chunker import chunk_files
from app.services.embeddings import embed_and_store

router = APIRouter()


class IngestRequest(BaseModel):
    repo_url: str
    token: Optional[str] = None


class IngestResponse(BaseModel):
    repo_name: str
    files_collected: int
    chunks_stored: int
    message: str


def extract_repo_name(repo_url: str) -> str:
    """Pull 'owner-repo' from a GitHub URL to use as collection name."""
    match = re.search(r"github\.com/([^/]+)/([^/.]+)", repo_url)
    if not match:
        raise ValueError(f"Couldn't parse repo name from URL: {repo_url}")
    return f"{match.group(1)}-{match.group(2)}"


@router.post("/ingest", response_model=IngestResponse)
def ingest_repo(request: IngestRequest):
    """Clone a repo, chunk the files, embed them, and store in ChromaDB."""

    repo_url = request.repo_url.strip()
    if not repo_url.startswith("https://github.com/"):
        raise HTTPException(status_code=400, detail="Only GitHub HTTPS URLs are supported")

    try:
        repo_name = extract_repo_name(repo_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    repo_path = None
    try:

        repo_path = clone_repo(repo_url, token=request.token)

        files = collect_files(repo_path)
        if not files:
            raise HTTPException(status_code=400, detail="No supported files found in repo")

        chunks = chunk_files(files)

        embed_and_store(repo_name, chunks)

        log.info(f"Ingest complete for {repo_name}: {len(files)} files, {len(chunks)} chunks")

        return IngestResponse(
            repo_name=repo_name,
            files_collected=len(files),
            chunks_stored=len(chunks),
            message="Repository ingested successfully",
        )

    except HTTPException:
        raise
    except RuntimeError as e:
        log.error(f"Ingest failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        log.error(f"Unexpected error during ingest: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Something went wrong during ingestion")
    finally:
        if repo_path:
            cleanup_repo(repo_path)
