#!/usr/bin/python3

from fastapi import APIRouter
from ..resources import auth_resource, order_resource, product_resource, user_resources, anonymous_auth, cart_resource, negotiation_resource, notification_resource
from api.v1.app.store import store_resource
from ..resources import auth_resource, order_resource, product_resource, user_resources, store_resource, anonymous_auth, \
    negotiation_resource, notification_resource
from api.v1.app.cart import cart_resource
from ..admin.resources import admin

api_router = APIRouter()

# Include the routers for different resources
api_router.include_router(auth_resource.router)
api_router.include_router(user_resources.router)
api_router.include_router(anonymous_auth.router)
api_router.include_router(admin.router)
api_router.include_router(store_resource.router)
api_router.include_router(product_resource.router)
api_router.include_router(cart_resource.router)
api_router.include_router(order_resource.router)
api_router.include_router(negotiation_resource.router)
api_router.include_router(notification_resource.router)