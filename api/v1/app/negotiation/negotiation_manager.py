"""negotiation module."""
# managers/negotiation_manager.py

import logging, random
from fastapi import HTTPException
from uuid import uuid4
from datetime import datetime
from api.supabase.supabase_client import supabase
from api.v1.utils.decorators import service_handler
from api.v1.app.models.enums import NegotiationStatus
from typing import Optional
from api.v1.app.notifications.notification_manager import NotificationManager

logger = logging.getLogger(__name__)


class NegotiationManager:
    """negotiation manager class."""

    @staticmethod
    @service_handler("Create Negotiation")
    async def create_negotiation(data: dict) -> dict:
        """create negotiation."""
        product_id = str(data["product_id"])
        buyer_id = str(data["buyer_id"])
        offer_price = data["initial_offer"]

        # Fetch product info
        product_resp = (
            supabase.table("products")
            .select("*")
            .eq("product_id", product_id)
            .single()
            .execute()
        )
        product = product_resp.data
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")

        if not product["negotiable"]:
            raise HTTPException(
                status_code=400, detail="This product is not open for negotiation."
            )

        # Check for existing active negotiation
        existing_neg = (
            supabase.table("negotiations")
            .select("*")
            .eq("product_id", product_id)
            .eq("buyer_id", buyer_id)
            .eq("status", NegotiationStatus.ACTIVE.value.upper())
            .execute()
        )
        if existing_neg.data:
            raise HTTPException(
                status_code=400,
                detail="You already have an active negotiation for this product.",
            )

        # Prepare negotiation record
        negotiation_id = str(uuid4())
        negotiation_data = {
            "negotiation_id": negotiation_id,
            "product_id": product_id,
            "buyer_id": buyer_id,
            "status": NegotiationStatus.ACTIVE.value.upper(),
            "current_offer": offer_price,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        # Prepare initial bid
        bid_data = {
            "bid_id": str(uuid4()),
            "negotiation_id": negotiation_id,
            "sender_id": buyer_id,
            "offer_price": offer_price,
            "is_auto_generated": False,
            "created_at": datetime.now().isoformat(),
        }

        # Auto-accept if offer >= LAP
        if offer_price >= product["least_accepted_price"]:
            negotiation_data["status"] = NegotiationStatus.CONCLUDED.value.upper()
            negotiation_data["finalized_price"] = offer_price
            negotiation_data["negotiation_round"] = 1
            # Finalize cart logic here if needed

            supabase.table("negotiations").insert(negotiation_data).execute()
            supabase.table("negotiation_bids").insert(bid_data).execute()
            await NotificationManager.create_notification(
                {
                    "user_id": product["owner_id"],
                    "title": "Negotiation Accepted Automatically",
                    "body": f"The buyer offered ₦{offer_price} which met your minimum price for {product['name']}.",
                    "type": "negotiation",
                }
            )

            await NotificationManager.create_notification(
                {
                    "user_id": buyer_id,
                    "title": "Offer Accepted",
                    "body": f"Your offer of ₦{offer_price} for {product['name']} was accepted automatically.",
                    "type": "negotiation",
                }
            )
            logger.info(
                f"Negotiation auto-accepted: {negotiation_id} for product {product_id}"
            )

            return {
                "message": "Offer accepted and negotiation concluded automatically.",
                "status": "accepted",
                "final_price": offer_price,
            }

        # Auto-counter if enabled
        if product.get("auto_counter_enabled", False):
            counter_offer = NegotiationManager._generate_counter_offer(
                product, offer_price, round_number=1
            )

            # Add both bids (buyer + auto-counter)
            auto_bid_data = {
                "bid_id": str(uuid4()),
                "negotiation_id": negotiation_id,
                "sender_id": product["owner_id"],
                "offer_price": counter_offer,
                "is_auto_generated": True,
                "created_at": datetime.now().isoformat(),
            }

            negotiation_data["current_offer"] = counter_offer
            negotiation_data["negotiation_round"] = 1
            supabase.table("negotiations").insert(negotiation_data).execute()
            supabase.table("negotiation_bids").insert(
                [bid_data, auto_bid_data]
            ).execute()

            await NotificationManager.create_notification(
                {
                    "user_id": buyer_id,
                    "title": "Counter Offer Generated",
                    "body": f"The system countered your ₦{offer_price} with ₦{counter_offer} for {product['name']}.",
                    "type": "negotiation",
                }
            )

            logger.info(
                f"Counteroffer generated: {counter_offer} for negotiation {negotiation_id}"
            )
            return {
                "message": "Counteroffer generated by system.",
                "status": "countered",
                "your_offer": offer_price,
                "counter_offer": counter_offer,
            }

        # Fallback: Manual seller interaction
        supabase.table("negotiations").insert(negotiation_data).execute()
        supabase.table("negotiation_bids").insert(bid_data).execute()

        await NotificationManager.create_notification(
            {
                "user_id": product["owner_id"],
                "title": "New Negotiation Received",
                "body": f"A buyer offered ₦{offer_price} for {product['name']}. Awaiting your response.",
                "type": "negotiation",
            }
        )
        logger.info(f"Negotiation created: {negotiation_id} for product {product_id}")

        return {
            "message": "Negotiation started. Awaiting seller response.",
            "status": "pending",
            "your_offer": offer_price,
        }

    @staticmethod
    def _generate_counter_offer(product, buyer_offer, round_number=1):
        """generate counter offer."""
        original_price = product["price"]
        lap = product["least_accepted_price"]

        # Start high, reduce more slowly as rounds increase
        base_step = max(500, (original_price - lap) // (4 + round_number))

        # Add a random variation to make it less mechanical
        variation = random.randint(-100, 100)
        total_step = max(300, base_step + variation)

        # Calculate the next counter offer
        counter_offer = original_price - total_step * round_number

        return max(counter_offer, lap)

    @staticmethod
    @service_handler("Submit Negotiation Bid")
    async def submit_bid(negotiation_id: str, bid_data: dict) -> dict:
        """submit bid."""
        # Get negotiation
        negotiation_resp = (
            supabase.table("negotiations")
            .select("*")
            .eq("negotiation_id", negotiation_id)
            .single()
            .execute()
        )
        negotiation = negotiation_resp.data
        if not negotiation:
            raise HTTPException(status_code=404, detail="Negotiation not found.")

        if negotiation["status"] != NegotiationStatus.ACTIVE.value.upper():
            raise HTTPException(
                status_code=400, detail="This negotiation is no longer active."
            )

        # Get product
        product_id = negotiation["product_id"]
        product_resp = (
            supabase.table("products")
            .select("*")
            .eq("product_id", product_id)
            .single()
            .execute()
        )
        product = product_resp.data
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")

        offer_price = bid_data["offer_price"]
        sender_id = str(bid_data["sender_id"])

        # Build bid
        new_bid = {
            "bid_id": str(uuid4()),
            "negotiation_id": negotiation_id,
            "sender_id": sender_id,
            "offer_price": offer_price,
            "is_auto_generated": False,
            "created_at": datetime.now().isoformat(),
        }

        # Determine new round
        round_number = negotiation.get("negotiation_round", 1) + 1

        # Auto-accept if ≥ LAP
        if offer_price >= product["least_accepted_price"]:
            supabase.table("negotiation_bids").insert(new_bid).execute()
            supabase.table("negotiations").update(
                {
                    "status": NegotiationStatus.CONCLUDED.value.upper(),
                    "finalized_price": offer_price,
                    "current_offer": offer_price,
                    "negotiation_round": round_number,
                    "updated_at": datetime.now().isoformat(),
                }
            ).eq("negotiation_id", negotiation_id).execute()

            await NotificationManager.create_notification(
                {
                    "user_id": product["owner_id"],
                    "title": "Negotiation Finalized",
                    "body": f"The buyer accepted with ₦{offer_price} on {product['name']}.",
                    "type": "negotiation",
                }
            )
            await NotificationManager.create_notification(
                {
                    "user_id": sender_id,
                    "title": "Offer Accepted",
                    "body": f"Your bid of ₦{offer_price} was accepted. {product['name']} deal is finalized.",
                    "type": "negotiation",
                }
            )

            return {
                "message": "Offer accepted and negotiation finalized.",
                "status": "accepted",
                "final_price": offer_price,
            }

        # Auto-counter enabled?
        if product.get("auto_counter_enabled"):
            counter_price = NegotiationManager._generate_counter_offer(
                product, offer_price, round_number
            )

            auto_bid = {
                "bid_id": str(uuid4()),
                "negotiation_id": negotiation_id,
                "sender_id": str(product["owner_id"]),
                "offer_price": counter_price,
                "is_auto_generated": True,
                "created_at": datetime.now().isoformat(),
            }

            # Update negotiation
            supabase.table("negotiations").update(
                {
                    "current_offer": counter_price,
                    "negotiation_round": round_number,
                    "updated_at": datetime.now().isoformat(),
                }
            ).eq("negotiation_id", negotiation_id).execute()

            # Insert both bids
            supabase.table("negotiation_bids").insert([new_bid, auto_bid]).execute()

            await NotificationManager.create_notification(
                {
                    "user_id": sender_id,
                    "title": "Counter Offer",
                    "body": f"The system countered with ₦{counter_price} for {product['name']}.",
                    "type": "negotiation",
                }
            )

            return {
                "message": "Counteroffer generated.",
                "status": "countered",
                "your_offer": offer_price,
                "counter_offer": counter_price,
            }

        # Manual seller response
        supabase.table("negotiation_bids").insert(new_bid).execute()
        supabase.table("negotiations").update(
            {
                "negotiation_round": round_number,
                "updated_at": datetime.now().isoformat(),
            }
        ).eq("negotiation_id", negotiation_id).execute()

        await NotificationManager.create_notification(
            {
                "user_id": product["owner_id"],
                "title": "New Offer Received",
                "body": f"A buyer submitted ₦{offer_price} for {product['name']}.",
                "type": "negotiation",
            }
        )

        return {
            "message": "Offer submitted. Awaiting seller response.",
            "status": "pending",
            "your_offer": offer_price,
        }

    @staticmethod
    @service_handler("Finalize Negotiation")
    async def finalize_negotiation(negotiation_id: str, user_id: str) -> dict:
        """finalize negotiation."""
        # Get negotiation
        negotiation_resp = (
            supabase.table("negotiations")
            .select("*")
            .eq("negotiation_id", negotiation_id)
            .single()
            .execute()
        )
        negotiation = negotiation_resp.data
        if not negotiation:
            raise HTTPException(status_code=404, detail="Negotiation not found.")

        if negotiation["status"] != NegotiationStatus.ACTIVE.value.upper():
            raise HTTPException(
                status_code=400, detail="Negotiation is already finalized or inactive."
            )

        # Only buyer or seller can finalize
        product_resp = (
            supabase.table("products")
            .select("*")
            .eq("product_id", negotiation["product_id"])
            .single()
            .execute()
        )
        product = product_resp.data
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")

        is_buyer = str(negotiation["buyer_id"]) == user_id
        is_seller = str(product["owner_id"]) == user_id
        if not (is_buyer or is_seller):
            raise HTTPException(
                status_code=403,
                detail="You are not authorized to finalize this negotiation.",
            )

        final_price = negotiation.get("current_offer")
        if final_price is None:
            raise HTTPException(
                status_code=400, detail="No current offer available to finalize."
            )

        # Finalize
        supabase.table("negotiations").update(
            {
                "status": NegotiationStatus.CONCLUDED.value.upper(),
                "finalized_price": final_price,
                "updated_at": datetime.now().isoformat(),
            }
        ).eq("negotiation_id", negotiation_id).execute()

        # Create in-app notifications
        await NotificationManager.create_notification(
            {
                "user_id": product["owner_id"],
                "title": "Negotiation Finalized",
                "body": f"Deal on {product['name']} was finalized at ₦{final_price}.",
                "type": "negotiation",
            }
        )
        await NotificationManager.create_notification(
            {
                "user_id": negotiation["buyer_id"],
                "title": "Negotiation Successful",
                "body": f"You secured {product['name']} at ₦{final_price}.",
                "type": "negotiation",
            }
        )

        # Email notifications via abstraction
        await NotificationManager.send_email_notification(
            user_id=negotiation["buyer_id"],
            subject="Your Offer Was Accepted 🎉",
            body=f"Your offer for '{product['name']}' at ₦{final_price} was accepted. Visit your dashboard to proceed.",
        )
        await NotificationManager.send_email_notification(
            user_id=product["owner_id"],
            subject="Negotiation Finalized 🛍️",
            body=f"The buyer accepted the final price of ₦{final_price} for '{product['name']}'.",
        )

        return {
            "message": "Negotiation finalized successfully.",
            "final_price": final_price,
        }

    @staticmethod
    @service_handler("Fetch Negotiation History")
    async def get_user_negotiation_history(
        user_id: str, status: Optional[str] = None, limit: int = 20, offset: int = 0
    ):
        """get user negotiation history."""
        # Get all negotiations where user is buyer or seller
        buyer_filter = f"buyer_id=eq.{user_id}"
        seller_filter = f"owner_id=eq.{user_id}"

        # Step 1: Fetch product IDs owned by this user (to know which they are seller in)
        seller_products = (
            supabase.table("products")
            .select("product_id")
            .eq("owner_id", user_id)
            .execute()
        )
        product_ids = [p["product_id"] for p in seller_products.data]

        # Step 2: Build base query
        query = (
            supabase.table("negotiations").select("*").order("updated_at", desc=True)
        )

        # Step 3: OR condition — user is either buyer or owns the product
        conditions = [f"buyer_id.eq.{user_id}"]
        if product_ids:
            product_list = ",".join(product_ids)
            conditions.append(f"product_id.in.({product_list})")
        query = query.or_(",".join(conditions))

        # Step 4: Optional status filter
        if status:
            query = query.eq("status", status.upper())

        # Step 5: Pagination
        query = query.range(offset, offset + limit - 1)

        # Execute
        result = query.execute()

        return {
            "message": "Negotiation history retrieved successfully.",
            "count": len(result.data),
            "negotiations": result.data,
        }
