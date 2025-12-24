#!/usr/bin/python3

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from ..managers.analytics_manager import AdminAnalyticsManager
from api.v1.utils.auth2 import oauth2_schema, is_admin

router = APIRouter(prefix="/api/v1/admin/analytics", tags=["Admin Analytics"])

@router.get("/overview")
async def get_platform_overview(
    db: Session = Depends(get_db),
    current_user = Depends(oauth2_schema)
):
    """Get high-level statistics for the admin dashboard."""
    is_admin(current_user)
    return await AdminAnalyticsManager.get_overview_stats(db)
