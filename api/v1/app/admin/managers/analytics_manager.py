#!/usr/bin/python3

from sqlalchemy.orm import Session
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.models.product_model import Product
from api.v1.app.enums.enums import RoleType
from api.v1.utils.decorators import service_handler
import logging

logger = logging.getLogger(__name__)

class AdminAnalyticsManager:
    @staticmethod
    @service_handler("Get Platform Overview Stats")
    async def get_overview_stats(db: Session):
        """Aggregate high-level platform statistics."""
        total_users = db.query(User).count()
        total_merchants = db.query(User).filter(User.role == RoleType.MERCHANT).count()
        total_buyers = db.query(User).filter(User.role == RoleType.BUYER).count()
        
        total_stores = db.query(Store).count()
        total_products = db.query(Product).count()
        
        # In a real app, we would include total sales/revenue from a Transaction model
        # For now, let's return these core metrics
        return {
            "users": {
                "total": total_users,
                "merchants": total_merchants,
                "buyers": total_buyers
            },
            "stores": {
                "total": total_stores
            },
            "products": {
                "total": total_products
            },
            "timestamp": None # Could add server time here
        }
