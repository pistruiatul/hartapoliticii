from fastapi import APIRouter, Depends, Request

from app.auth import require_bearer_token
from app.schemas import CabinetBatchRequest, CabinetBatchResponse

router = APIRouter(
    prefix="/v1/cabinet",
    tags=["cabinet"],
    dependencies=[Depends(require_bearer_token)],
)


@router.post("/members", response_model=CabinetBatchResponse)
def upsert_cabinet_members(
    req: CabinetBatchRequest, request: Request
) -> CabinetBatchResponse:
    repos = request.app.state.repos
    return repos.cabinet_repo.upsert_batch(req, repos.people_index)
