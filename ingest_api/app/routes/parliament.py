from fastapi import APIRouter, Depends, Request

from app.auth import require_bearer_token
from app.schemas import ParliamentBatchRequest, ParliamentBatchResponse

router = APIRouter(
    prefix="/v1/parliament",
    tags=["parliament"],
    dependencies=[Depends(require_bearer_token)],
)


@router.post("/members", response_model=ParliamentBatchResponse)
def upsert_parliament_members(
    req: ParliamentBatchRequest, request: Request
) -> ParliamentBatchResponse:
    repos = request.app.state.repos
    return repos.parliament_repo.upsert_batch(req, repos.people_index)
