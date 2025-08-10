# resources/negotiation.py

from fastapi import APIRouter, Depends, status, Path
from ..schemas.requests.negotiation import NegotiationCreate, NegotiationBidCreate
from ..managers.negotiation_manager import NegotiationManager
from ...utils.auth2 import oauth2_schema
from typing import Optional

router = APIRouter(prefix="/api/v1/negotiations", tags=["Negotiations"])

@router.post("", status_code=status.HTTP_201_CREATED)
async def create_negotiation(negotiation: NegotiationCreate, current_user=Depends(oauth2_schema)):
    return await NegotiationManager.create_negotiation({
        **negotiation.model_dump(),
        "buyer_id": current_user.id
    })

@router.post("/{negotiation_id}/bid", status_code=status.HTTP_200_OK)
async def submit_bid(
    negotiation_id: str = Path(..., description="ID of the negotiation"),
    bid: NegotiationBidCreate = ...,
    current_user=Depends(oauth2_schema)
):
    return await NegotiationManager.submit_bid(negotiation_id, {
        **bid.model_dump(),
        "sender_id": current_user.id  # override just in case
    })

@router.post("/{negotiation_id}/finalize", status_code=status.HTTP_200_OK)
async def finalize_negotiation(
    negotiation_id: str,
    current_user=Depends(oauth2_schema)
):
    return await NegotiationManager.finalize_negotiation(negotiation_id, str(current_user.id))

from fastapi import Query

@router.get(
    "/history",
    status_code=status.HTTP_200_OK,
    summary="Fetch negotiation history",
    description="Retrieves the negotiation history for the authenticated user, with optional filtering by status and pagination."
)
async def negotiation_history(
    current_user=Depends(oauth2_schema),
    status: Optional[str] = Query(None, description="Filter by status (e.g., active, concluded)"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0)
):
    return await NegotiationManager.get_user_negotiation_history(
        user_id=str(current_user.id),
        status=status,
        limit=limit,
        offset=offset
    )
