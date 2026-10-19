"""Price negotiations using local, atomic database transactions."""
import random
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import or_

from api.v1.app.cart.models.negotiation_model import Negotiation, NegotiationBid
from api.v1.app.store.models.product_model import Product
from api.v1.app.enums.enums import NegotiationStatus
from api.v1.app.notifications.notification_manager import NotificationManager
from api.v1.database.transactions import transactional, identifier, record
from api.v1.utils.decorators import service_handler


class NegotiationManager:
    @staticmethod
    def _product(db, product_id):
        product = db.get(Product, identifier(product_id))
        if product is None or product.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Product not found.")
        return product

    @staticmethod
    def _active_negotiation(db, negotiation_id, user_id):
        negotiation = db.query(Negotiation).filter(
            Negotiation.negotiation_id == identifier(negotiation_id)
        ).with_for_update().first()
        if negotiation is None:
            raise HTTPException(status_code=404, detail="Negotiation not found.")
        product = NegotiationManager._product(db, negotiation.product_id)
        if identifier(user_id) not in (negotiation.buyer_id, product.owner_id):
            raise HTTPException(status_code=403, detail="You are not a participant in this negotiation.")
        if negotiation.status != NegotiationStatus.ACTIVE:
            raise HTTPException(status_code=400, detail="This negotiation is no longer active.")
        return negotiation, product

    @staticmethod
    def _generate_counter_offer(product, buyer_offer, round_number=1):
        original_price = product.price
        minimum = product.least_accepted_price
        base_step = max(500, (original_price - minimum) // (4 + round_number))
        total_step = max(300, base_step + random.randint(-100, 100))
        return max(original_price - total_step * round_number, minimum)

    @staticmethod
    async def _notify(db, user_id, title, body):
        await NotificationManager.create_notification(
            {"user_id": user_id, "title": title, "body": body, "type": "negotiation"}, db=db
        )

    @staticmethod
    async def _offer(db, negotiation, product, sender_id, price):
        if price <= 0:
            raise HTTPException(status_code=400, detail="Offer must be positive.")
        if product.least_accepted_price is None:
            raise HTTPException(status_code=400, detail="A minimum negotiation price has not been configured.")
        db.add(NegotiationBid(
            negotiation_id=negotiation.negotiation_id, sender_id=identifier(sender_id),
            offer_price=price, is_auto_generated=False,
        ))
        negotiation.current_offer = price
        negotiation.updated_at = datetime.now(timezone.utc)
        # Only buyer bids can trigger automatic acceptance or a seller counteroffer.
        is_buyer = identifier(sender_id) == negotiation.buyer_id
        if is_buyer and price >= product.least_accepted_price:
            negotiation.status = NegotiationStatus.CONCLUDED
            negotiation.finalized_price = price
            for user_id in (product.owner_id, negotiation.buyer_id):
                await NegotiationManager._notify(db, user_id, "Offer Accepted", f"Deal on {product.name} finalized at ₦{price}.")
            return {"message": "Offer accepted and negotiation finalized.", "status": "accepted", "final_price": price}
        if is_buyer and product.auto_counter_enabled:
            counter = NegotiationManager._generate_counter_offer(product, price, negotiation.negotiation_round)
            db.add(NegotiationBid(
                negotiation_id=negotiation.negotiation_id, sender_id=product.owner_id,
                offer_price=counter, is_auto_generated=True,
            ))
            negotiation.current_offer = counter
            await NegotiationManager._notify(db, negotiation.buyer_id, "Counter Offer", f"The system countered with ₦{counter} for {product.name}.")
            return {"message": "Counteroffer generated.", "status": "countered", "your_offer": price, "counter_offer": counter}
        recipient = product.owner_id if is_buyer else negotiation.buyer_id
        await NegotiationManager._notify(db, recipient, "New Offer Received", f"An offer of ₦{price} was submitted for {product.name}.")
        return {"message": "Offer submitted. Awaiting a response.", "status": "pending", "your_offer": price}

    @staticmethod
    @service_handler("Create negotiation")
    @transactional
    async def create_negotiation(data, *, db=None):
        # Serialize starts for the same product so duplicate active negotiations cannot race.
        product = db.query(Product).filter(Product.product_id == identifier(data["product_id"])).with_for_update().first()
        if product is None or product.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Product not found.")
        if not product.negotiable:
            raise HTTPException(status_code=400, detail="This product is not open for negotiation.")
        buyer_id = identifier(data["buyer_id"])
        if buyer_id == product.owner_id:
            raise HTTPException(status_code=400, detail="You cannot negotiate on your own product.")
        existing = db.query(Negotiation).filter(
            Negotiation.product_id == product.product_id, Negotiation.buyer_id == buyer_id,
            Negotiation.status == NegotiationStatus.ACTIVE,
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="You already have an active negotiation for this product.")
        negotiation = Negotiation(product_id=product.product_id, buyer_id=buyer_id, negotiation_round=1)
        db.add(negotiation)
        db.flush()
        result = await NegotiationManager._offer(db, negotiation, product, buyer_id, data["initial_offer"])
        db.flush()
        return {**result, "negotiation_id": str(negotiation.negotiation_id)}

    @staticmethod
    @service_handler("Submit negotiation bid")
    @transactional
    async def submit_bid(negotiation_id, bid_data, *, db=None):
        negotiation, product = NegotiationManager._active_negotiation(db, negotiation_id, bid_data["sender_id"])
        negotiation.negotiation_round += 1
        result = await NegotiationManager._offer(db, negotiation, product, bid_data["sender_id"], bid_data["offer_price"])
        db.flush()
        return result

    @staticmethod
    @transactional
    async def _finalize(negotiation_id, user_id, *, db=None):
        negotiation, product = NegotiationManager._active_negotiation(db, negotiation_id, user_id)
        if negotiation.current_offer is None:
            raise HTTPException(status_code=400, detail="No current offer available to finalize.")
        negotiation.status = NegotiationStatus.CONCLUDED
        negotiation.finalized_price = negotiation.current_offer
        negotiation.updated_at = datetime.now(timezone.utc)
        body = f"Deal on {product.name} finalized at ₦{negotiation.finalized_price}."
        for recipient in (product.owner_id, negotiation.buyer_id):
            await NegotiationManager._notify(db, recipient, "Negotiation Finalized", body)
        db.flush()
        return negotiation.finalized_price, [str(product.owner_id), str(negotiation.buyer_id)], body

    @staticmethod
    @service_handler("Finalize negotiation")
    async def finalize_negotiation(negotiation_id, user_id):
        price, recipients, body = await NegotiationManager._finalize(negotiation_id, user_id)
        # Email is an external side effect, after the database transaction commits.
        for recipient in recipients:
            await NotificationManager.send_email_notification(recipient, "Negotiation Finalized", body)
        return {"message": "Negotiation finalized successfully.", "final_price": price}

    @staticmethod
    @service_handler("Fetch negotiation history")
    @transactional
    async def get_user_negotiation_history(user_id, status=None, limit=20, offset=0, *, db=None):
        user_id = identifier(user_id)
        query = db.query(Negotiation).join(Product, Product.product_id == Negotiation.product_id).filter(
            or_(Negotiation.buyer_id == user_id, Product.owner_id == user_id)
        )
        if status:
            try:
                query = query.filter(Negotiation.status == NegotiationStatus(status.upper()))
            except ValueError:
                raise HTTPException(status_code=422, detail="Invalid negotiation status.")
        items = query.order_by(Negotiation.updated_at.desc()).offset(offset).limit(limit).all()
        return {"message": "Negotiation history retrieved successfully.", "count": len(items), "negotiations": [record(n) for n in items]}
