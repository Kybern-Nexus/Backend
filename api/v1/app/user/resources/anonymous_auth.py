"""Legacy entry point shares safe idempotent browser guest initialization."""

from fastapi import APIRouter, Depends, Response, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from api.v1.database.db import get_db
from api.infrastructure.identity import guest_browser
from api.infrastructure.identity.http import PRIVATE

router = APIRouter(prefix="/api/v1/auth", tags=["Anonymous Authentication Flow"])


@router.post("/create")
async def create_anony_user(
    request: Request, response: Response, db: Session = Depends(get_db)
):
    guest = await guest_browser.ensure(request, response, db)
    result = {"user": {"id": str(guest.id), "is_anonymous": True}}
    await run_in_threadpool(db.commit)
    response.headers.update(PRIVATE)
    return result
