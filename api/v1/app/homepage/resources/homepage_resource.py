#!/usr/bin/python3

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.v1.app.homepage.managers.homepage_manager import HomepageManager

router = APIRouter(prefix="/api/v1/homepage", tags=["Homepage Feed"])

@router.get("/")
async def get_homepage(db: Session = Depends(get_db)):
    """
    Get aggregated sections for the homepage:
    - Featured Products
    - Flash Sales
    - Trending Products
    - New Arrivals
    """
    return await HomepageManager.get_homepage_feed(db)
