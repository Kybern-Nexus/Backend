import random
import string
from api.v1.database.db import SessionLocal
from api.v1.app.negotiation.negotiation_model import Negotiation

db = SessionLocal()
def generate_sku(prefix="PRD", length=8):
    """Generate a random SKU like SKU-ABC123"""
    random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=length))
    return f"{prefix}-{random_part}"

# products = db.query(Product).filter(Product.sku == None).all()
# for product in products:
#     new_sku = generate_sku()
#     while db.query(Product).filter(Product.sku == new_sku).first():
#         new_sku = generate_sku()  # Ensure uniqueness
#     product.sku = new_sku
#     db.add(product)
    
products = db.query(Negotiation).filter(Negotiation.negotiation_round == None).all()
for product in products:
    product.negotiation_round = 1
    db.add(product)
db.commit()
db.close()
