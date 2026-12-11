from fastapi import APIRouter, Depends, Query, Request

from app.auth import require_bearer_token
from app.schemas import (
    NewsBatchRequest,
    NewsBatchResponse,
    NewsSentimentBatchRequest,
    NewsSentimentBatchResponse,
    NewsSentimentPendingResponse,
)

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


@router.get("/sentiment/pending", response_model=NewsSentimentPendingResponse)
def get_pending_news_sentiment(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    rubric_version: str = Query(default="v1", min_length=1, max_length=32),
    reclassify: bool = Query(default=False),
    since_days: int = Query(default=30, ge=0, le=3650),
) -> NewsSentimentPendingResponse:
    return request.app.state.repos.news_repo.get_pending_sentiment(
        limit=limit,
        rubric_version=rubric_version,
        reclassify=reclassify,
        since_days=since_days,
    )


@router.post("/sentiment", response_model=NewsSentimentBatchResponse)
def upsert_news_sentiment(
    req: NewsSentimentBatchRequest, request: Request
) -> NewsSentimentBatchResponse:
    return request.app.state.repos.news_repo.upsert_sentiment_batch(req.items)
