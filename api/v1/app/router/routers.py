#!/usr/bin/python3

from fastapi import APIRouter
from ..resources import order_resource, product_resource, user_resources, auth
from ..admin.resources import admin
from ..resources.store_auth import router as store_router

api_router = APIRouter()

# Include the routers for different resources
api_router.include_router(auth.router)
api_router.include_router(user_resources.router)
api_router.include_router(admin.router)

# Update the tag to "Store" here for store_router
api_router.include_router(store_router, tags=["Store Management Endpoints"])  # Adding tag "Store" to the router



