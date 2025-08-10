import random
import string
from api.v1.database.db import SessionLocal
from api.v1.app.models.negotiation import Negotiation

def generate_sku(prefix="PRD", length=8):
    """Generate a random SKU like SKU-ABC123"""
    random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))
    return f"{prefix}-{random_part}"

def update_negotiation_rounds():
    """Update negotiation rounds for products that don't have them.
    This should be called manually when needed, not at module import.
    """
    db = SessionLocal()
    try:
        products = db.query(Negotiation).filter(Negotiation.negotiation_round == None).all()
        for product in products:
            product.negotiation_round = 1
            db.add(product)
        db.commit()
    finally:
        db.close()

# Commented out: This code was running at import time which is problematic
# To run this, call update_negotiation_rounds() explicitly
# products = db.query(Product).filter(Product.sku == None).all()
# for product in products:
#     new_sku = generate_sku()
#     while db.query(Product).filter(Product.sku == new_sku).first():
#         new_sku = generate_sku()  # Ensure uniqueness
#     product.sku = new_sku
#     db.add(product)
