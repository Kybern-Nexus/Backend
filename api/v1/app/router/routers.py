#!/usr/bin/python3

from fastapi import APIRouter
from api.v1.app.user.resources import user_resources, anonymous_auth
from api.v1.app.store.resources import product_resource, store_resource, category_resource
from api.v1.app.homepage.resources import homepage_resource
from api.v1.app.notifications import notification_resource
from api.v1.app.cart.resources import negotiation_resource, cart_resource, order_resource
from api.v1.app.storage.resources import storage_resource

api_router = APIRouter()

# Include the routers for different resources
from api.infrastructure.identity.http import router as browser_router
api_router.include_router(browser_router)
api_router.include_router(user_resources.router)
api_router.include_router(anonymous_auth.router)
# api_router.include_router(google_auth_resource.router)
# Privileged workspace deferred to E-04; legacy bearer routes removed.
api_router.include_router(store_resource.router)
api_router.include_router(category_resource.router)
api_router.include_router(product_resource.router)
api_router.include_router(homepage_resource.router)
api_router.include_router(cart_resource.router)
api_router.include_router(order_resource.router)
api_router.include_router(negotiation_resource.router)
api_router.include_router(notification_resource.router)
api_router.include_router(storage_resource.router)
