"""checkout manager."""

from api.v1.utils.paystack import PaystackService
from api.v1.app.cart.managers.order_manager import OrderManager
from api.v1.app.cart.schemas.responses.checkout import CheckoutResponse
from api.v1.utils.decorators import service_handler
import logging

logger = logging.getLogger(__name__)


class CheckoutManager:
    """checkout manager class."""

    @staticmethod
    @service_handler("Checkout order")
    async def checkout(user_id: str, data):
        """checkout order."""
        cart_items = data.items
        total_amount = data.total_amount

        order_payload = {
            "user_id": user_id,
            "total_amount": total_amount,
            "payment_status": "pending",
            "delivery_address": data.delivery_address,
            "payment_details": {},
            "items": cart_items,
        }

        order_response = await OrderManager.create_order(order_payload)
        order_id = order_response["data"][0]["order_id"]

        payment_url, reference = await PaystackService.initiate_payment(
            email=data.email,
            amount=total_amount,
            metadata={"order_id": order_id, "user_id": str(user_id)},
        )

        return CheckoutResponse(
            order_id=order_id,
            amount=total_amount,
            payment_url=payment_url,
            reference=reference,
        )
