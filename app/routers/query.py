from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.logger import log
from app.services.retriever import query_repo

router = APIRouter()


class QueryRequest(BaseModel):
    repo_name: str
    question: str
    n_results: int = 5


class Source(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    distance: float


class QueryResponse(BaseModel):
    answer: str
    sources: list[Source]


@router.post("/query", response_model=QueryResponse)
def query(request: QueryRequest):
    """Ask a question about an ingested repository."""

    repo_name=request.repo_name.strip()
    question=request.question.strip()
    n_results=request.n_results

    if not repo_name:
        raise HTTPException(status_code=400, detail="repo_name is required")
    if not question:
        raise HTTPException(status_code=400, detail="question is required")

    try:
        result = query_repo(
            repo_name=repo_name,
            question=question,
            n_results=n_results,
        )
        return QueryResponse(**result)

    except RuntimeError as e:
        log.error(f"Query failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    except ValueError as e:
        log.warning(f"Repository not found: {e}")
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        log.error(f"Unexpected error during query: {e}")
        raise HTTPException(status_code=500, detail="Something went wrong while processing your question")
