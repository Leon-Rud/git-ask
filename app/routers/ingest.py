import traceback

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.errors import InvalidInputError, UserFacingError
from app.logger import log
from app.services.repo_url import collection_name, parse_repo_url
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


@router.post("/ingest", response_model=IngestResponse)
def ingest_repo(request: IngestRequest):
    """Clone a repo, chunk the files, embed them, and store in ChromaDB."""

    repo_path = None
    try:
        owner, repo = parse_repo_url(request.repo_url)
        repo_name = collection_name(owner, repo)

        repo_path = clone_repo(f"https://github.com/{owner}/{repo}", token=request.token)

        files = collect_files(repo_path)
        if not files:
            raise InvalidInputError("No supported files found in repo")

        chunks = chunk_files(files)
        if not chunks:
            raise InvalidInputError("The files in this repo are too short to index")

        embed_and_store(repo_name, chunks)

        log.info(f"Ingest complete for {repo_name}: {len(files)} files, {len(chunks)} chunks")

        return IngestResponse(
            repo_name=repo_name,
            files_collected=len(files),
            chunks_stored=len(chunks),
            message="Repository ingested successfully",
        )

    except UserFacingError as e:
        log.error(f"Ingest failed: {e}")
        raise HTTPException(status_code=e.status_code, detail=str(e))
    except Exception as e:
        log.error(f"Unexpected error during ingest: {e}\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail="Something went wrong during ingestion")
    finally:
        if repo_path:
            cleanup_repo(repo_path)
