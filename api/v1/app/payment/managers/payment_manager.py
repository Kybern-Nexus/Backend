from api.v1.utils.paystack import PaystackService
from api.supabase.supabase_client import supabase
from api.v1.utils.decorators import service_handler
import logging
from api.v1.app.payment.managers.wallet_manager import WalletManager
from fastapi import HTTPException
from uuid import UUID

logger = logging.getLogger(__name__)


class PaymentManager:
    @staticmethod
    @service_handler("Verify Payment")
    async def verify(reference: str):
        verification_data = await PaystackService.verify_payment(reference)
        if verification_data["data"]["status"] == "success":
            metadata = verification_data["data"]["metadata"]
            order_id = metadata["order_id"]
            user_id = metadata["user_id"]

            # Update order payment status
            supabase.table("orders").update({"payment_status": "confirmed"}).eq(
                "order_id", order_id
            ).execute()

            # Create transaction log (optional)
            supabase.table("transactions").insert(
                {
                    "reference": reference,
                    "order_id": order_id,
                    "user_id": user_id,
                    "status": "confirmed",
                    "amount": verification_data["data"]["amount"] / 100,
                }
            ).execute()

            return {"message": "Payment verified successfully", "order_id": order_id}
        else:
            return {
                "message": "Payment verification failed",
                "status": verification_data["data"]["status"],
            }

    @staticmethod
    @service_handler("Release Payment")
    async def release_payment(order_id: UUID, buyer_id: str):
        # Step 1: Fetch order
        order_res = (
            supabase.table("orders")
            .select("*")
            .eq("order_id", order_id)
            .eq("user_id", buyer_id)
            .single()
            .execute()
        )
        if not order_res.data:
            raise HTTPException(
                status_code=404, detail="Order not found or not authorized."
            )

        order = order_res.data
        if order["order_status"] == "completed":
            raise HTTPException(status_code=400, detail="Order already completed.")

        # Step 2: Get transaction for the order
        tx_res = (
            supabase.table("transactions")
            .select("*")
            .eq("order_id", order_id)
            .single()
            .execute()
        )
        if not tx_res.data:
            raise HTTPException(
                status_code=404, detail="No transaction found for this order."
            )

        transaction = tx_res.data
        if transaction["status"] == "released":
            raise HTTPException(status_code=400, detail="Funds already released.")

        # Step 3: Update order status → completed
        supabase.table("orders").update({"order_status": "completed"}).eq(
            "order_id", order_id
        ).execute()

        # Step 4: Update transaction status → released
        supabase.table("transactions").update({"status": "released"}).eq(
            "id", transaction["id"]
        ).execute()

        # Step 5: Get seller from order items (assuming one seller per order for now)
        first_item = order["items"][0]
        seller_id = first_item.get(
            "seller_id"
        )  # This field must exist in your order items

        if not seller_id:
            raise HTTPException(
                status_code=400, detail="Seller ID not found in order items."
            )

        # Step 6: Calculate commission and seller payout
        total_amount = transaction["amount"]
        commission = transaction.get("commission", 0.0)
        seller_payout = total_amount - commission

        # Step 7: Credit seller wallet
        await WalletManager.credit_wallet(
            user_id=seller_id,
            amount=seller_payout,
            reference=transaction["reference"],
            description=f"Payout for order {order_id}",
        )

        return {"message": "Payment released to seller successfully."}
