from fastapi import APIRouter, Depends, Query, Request

from app.auth import require_bearer_token
from app.schemas import (
    DeclarationsBatchRequest,
    DeclarationsBatchResponse,
    DeclarationsCursorResponse,
)

router = APIRouter(
    prefix="/v1/declarations",
    tags=["declarations"],
    dependencies=[Depends(require_bearer_token)],
)


@router.get("/cursor", response_model=DeclarationsCursorResponse)
def get_declarations_cursor(
    request: Request,
    source_prefix: str = Query(
        default="https://www.cdep.ro/pls/steno/",
        min_length=1,
        max_length=200,
    ),
    check_url: list[str] = Query(default=[]),
) -> DeclarationsCursorResponse:
    return request.app.state.repos.declarations_repo.get_cursor(
        source_prefix=source_prefix,
        check_urls=check_url,
    )


@router.post("", response_model=DeclarationsBatchResponse)
def upsert_declarations(
    req: DeclarationsBatchRequest, request: Request
) -> DeclarationsBatchResponse:
    return request.app.state.repos.declarations_repo.upsert_batch(req)
