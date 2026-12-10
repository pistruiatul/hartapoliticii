from fastapi import APIRouter, Depends, Request

from app.auth import require_bearer_token
from app.schemas import NewsBatchRequest, NewsBatchResponse

router = APIRouter(
    prefix="/v1/news",
    tags=["news"],
    dependencies=[Depends(require_bearer_token)],
)


@router.post("/articles", response_model=NewsBatchResponse)
def upsert_news_articles(
    req: NewsBatchRequest, request: Request
) -> NewsBatchResponse:
    return request.app.state.repos.news_repo.upsert_batch(req.articles)
