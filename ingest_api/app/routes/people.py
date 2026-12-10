from fastapi import APIRouter, Depends, Request

from app.auth import require_bearer_token
from app.schemas import PeopleResolveRequest, PeopleResolveResponse

router = APIRouter(
    prefix="/v1/people",
    tags=["people"],
    dependencies=[Depends(require_bearer_token)],
)


@router.post("/resolve", response_model=PeopleResolveResponse)
def resolve_people(
    req: PeopleResolveRequest, request: Request
) -> PeopleResolveResponse:
    index = request.app.state.repos.people_index
    matches, ambiguous, unmatched = index.resolve_batch(req.names)
    return PeopleResolveResponse(
        matches=matches,
        ambiguous=ambiguous,
        unmatched=unmatched,
    )
