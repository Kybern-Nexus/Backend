import random
import string
from api.v1.database.db import SessionLocal
from api.v1.app.cart.models.negotiation_model import Negotiation

def generate_sku(prefix="PRD", length=8):
    """Generate a random SKU like SKU-ABC123"""
    random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))
    return f"{prefix}-{random_part}"

def initialize_negotiation_rounds():
    """Initialize negotiation rounds for products without a round number.
    This function should be called during application startup, not at import time."""
    db = SessionLocal()
    try:
        products = db.query(Negotiation).filter(Negotiation.negotiation_round == None).all()
        for product in products:
            product.negotiation_round = 1
            db.add(product)
        db.commit()
    finally:
        db.close()
