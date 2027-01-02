#!/usr/bin/python3

from fastapi import APIRouter
from api.v1.app.user.resources import user_resources, anonymous_auth
from api.v1.app.store.resources import store_resource, category_resource
from api.v1.app.homepage.resources import homepage_resource
from api.v1.app.notifications import notification_resource
from api.v1.app.cart.resources import cart_resource, order_resource
from api.modules.conversations.http import router as conversation_router
from api.modules.conversations.realtime import router as conversation_ws_router
from api.modules.search.http import router as search_router
from api.modules.media.http import router as media_router
from api.modules.pricepal.http import router as pricepal_router

api_router = APIRouter()

# Include the routers for different resources
from api.infrastructure.identity.http import router as browser_router
api_router.include_router(browser_router)
api_router.include_router(user_resources.router)
api_router.include_router(anonymous_auth.router)
api_router.include_router(store_resource.router)
api_router.include_router(category_resource.router)
from api.modules.catalog.http import router as catalog_router
api_router.include_router(catalog_router)
api_router.include_router(homepage_resource.router)
from api.v1.utils.config import settings as _router_settings  # noqa: E402

if getattr(_router_settings, "ENVIRONMENT", "development") != "production":
    api_router.include_router(cart_resource.router, include_in_schema=False)
    api_router.include_router(order_resource.router, include_in_schema=False)
    # Legacy bargaining/finalization cannot bypass versioned store authority.
    # New authoritative offers and agreements arrive in P-01/P-03.
    api_router.include_router(notification_resource.router, include_in_schema=False)
api_router.include_router(conversation_router)
api_router.include_router(conversation_ws_router)
api_router.include_router(pricepal_router)
from api.modules.offers.http import router as offer_router
api_router.include_router(offer_router)
api_router.include_router(search_router)
api_router.include_router(media_router)

# Register legacy ORM relationships while their commerce modules are replaced.
from api.v1.database import registry  # noqa: F401,E402

from api.modules.commerce.http import router as marketplace_cart_router
api_router.include_router(marketplace_cart_router)
from api.modules.commerce.fulfilment_http import router as fulfilment_router
api_router.include_router(fulfilment_router)

from api.modules.discovery.http import router as discovery_router
api_router.include_router(discovery_router)

from api.modules.commerce.benefits_http import router as benefits_router
api_router.include_router(benefits_router)

from api.modules.commerce.promotions_http import router as promotion_router
api_router.include_router(promotion_router)

from api.modules.commerce.orders_http import router as checkout_orders_router
api_router.include_router(checkout_orders_router)

from api.modules.commerce.ledger_http import router as ledger_router
api_router.include_router(ledger_router)

from api.modules.commerce.shipment_http import router as shipment_router
api_router.include_router(shipment_router)

from api.modules.commerce.after_sales_http import router as after_sales_router
api_router.include_router(after_sales_router)

from api.modules.engagement.http import router as engagement_router
api_router.include_router(engagement_router)
from api.modules.engagement.reviews_http import router as reviews_router
api_router.include_router(reviews_router)

from api.modules.merchant_workspace.http import router as merchant_workspace_router
api_router.include_router(merchant_workspace_router)

from api.modules.support.http import router as support_router
api_router.include_router(support_router)

from api.modules.notifications.mobile_push import router as mobile_push_router
api_router.include_router(mobile_push_router)
from api.modules.admin.auth import router as admin_auth_router
from api.modules.admin.http import router as admin_router
from api.modules.mobile_auth.http import router as mobile_auth_router
api_router.include_router(admin_auth_router)
api_router.include_router(admin_router)
api_router.include_router(mobile_auth_router)

from api.infrastructure.payluk_http import router as payluk_staging_router
api_router.include_router(payluk_staging_router, prefix="/api/v1/integrations/payluk")
api_router.include_router(payluk_staging_router, prefix="/api/v1/integrations/payluk/staging")
from api.modules.buyer_wallet.http import router as buyer_wallet_router
api_router.include_router(buyer_wallet_router)
from api.infrastructure.payluk_seller_bank_http import router as seller_bank_router
api_router.include_router(seller_bank_router)

from api.modules.commerce.store_credit_http import router as store_credit_router
api_router.include_router(store_credit_router)

from api.infrastructure.payluk_checkout_http import router as payluk_checkout_router
api_router.include_router(payluk_checkout_router, prefix="/api/v1/commerce/payluk")
if getattr(_router_settings, "ENVIRONMENT", "development") != "production":
    api_router.include_router(payluk_checkout_router, prefix="/api/v1/commerce/payluk-test", include_in_schema=False)
import api.infrastructure.payluk_release  # noqa: F401
import api.infrastructure.payluk_payout  # noqa: F401

from api.modules.shipping.http import router as shipping_test_router
api_router.include_router(shipping_test_router, prefix="/api/v1/commerce/shipping")
if getattr(_router_settings, "ENVIRONMENT", "development") != "production":
    api_router.include_router(shipping_test_router, prefix="/api/v1/commerce/shipping-test", include_in_schema=False)

from api.modules.shipping.webhook import router as shipbubble_webhook_router
api_router.include_router(shipbubble_webhook_router)

from api.modules.shipping.rider_http import router as rider_link_router
api_router.include_router(rider_link_router)
from api.modules.admin.local_dispatch_http import router as admin_local_dispatch_router
api_router.include_router(admin_local_dispatch_router)

from api.modules.buyer_wallet.funding_http import router as refund_funding_router
api_router.include_router(refund_funding_router)
