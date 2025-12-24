#!/usr/bin/python3

import logging
import datetime
from sqlalchemy.orm import Session
from sqlalchemy import desc
from api.v1.app.store.models.product_model import Product
from api.v1.app.store.managers.product_manager import ProductManager
from api.v1.utils.decorators import service_handler

logger = logging.getLogger(__name__)

class HomepageManager:
    @staticmethod
    @service_handler("Get Homepage Feed")
    async def get_homepage_feed(db: Session):
        """Aggregate products for the homepage Sections."""
        # 1. Featured
        featured = db.query(Product).filter(Product.is_featured == True)\
            .order_by(desc(Product.featured_priority), desc(Product.updated_at))\
            .limit(10).all()
        
        # 2. Flash Sales (highest discount)
        now = datetime.datetime.now(datetime.timezone.utc)
        flash_sales = db.query(Product).filter(Product.discount_percentage > 0, (Product.flash_sale_end == None) | (Product.flash_sale_end > now))\
            .order_by(desc(Product.discount_percentage))\
            .limit(10).all()
        
        # 3. Trending (by sales_count)
        trending = db.query(Product).order_by(desc(Product.sales_count)).limit(10).all()
        
        # 4. New Arrivals
        new_arrivals = db.query(Product).order_by(desc(Product.created_at)).limit(10).all()

        return {
            "featured": [ProductManager._to_dict(p) for p in featured],
            "flash_sales": [ProductManager._to_dict(p) for p in flash_sales],
            "trending": [ProductManager._to_dict(p) for p in trending],
            "new_arrivals": [ProductManager._to_dict(p) for p in new_arrivals]
        }
