from ....supabase.supabase_client import supabase
from ...utils.decorators import service_handler
import logging
from ...utils.exceptions import WalletNotFound

logger = logging.getLogger(__name__)

class WalletManager:
    @staticmethod
    @service_handler("Credit Wallet")
    async def credit_wallet(user_id: str, amount: float, reference: str, description: str = "Order payout"):
        # Get or create wallet
        wallet_res = supabase.table("wallets").select("*").eq("user_id", user_id).single().execute()

        if not wallet_res.data:
            supabase.table("wallets").insert({
                "user_id": user_id,
                "balance": amount,
                "currency": "NGN"
            }).execute()
        else:
            balance = wallet_res.data["balance"] + amount
            supabase.table("wallets").update({"balance": balance}).eq("user_id", user_id).execute()

        # Log transaction
        supabase.table("wallet_transactions").insert({
            "wallet_id": wallet_res.data["id"],
            "amount": amount,
            "type": "credit",
            "description": description,
            "reference": reference
        }).execute()