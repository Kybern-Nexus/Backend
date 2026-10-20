"""product manager."""

import logging
from fastapi import HTTPException, status
from api.v1.utils.check_stock import check_many_items, check_single_list
from api.v1.utils.sku import generate_sku
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.product_model import Product
from api.v1.utils.check_stock import check_many_items, check_single_list
from api.v1.utils.sku import generate_sku
from api.v1.utils.decorators import service_handler
import logging
from fastapi import HTTPException, status
import uuid

logger = logging.getLogger(__name__)


from api.v1.app.store.models.product_image_model import ProductImage
from sqlalchemy import desc

class ProductManager:
    """product manager class."""

    @staticmethod
    @service_handler("Upload product")
    async def upload_product(user_id, product_data, db: Session):
        """upload product."""
        store = db.query(Store).filter(Store.owner_id == user_id).first()

        if not store:
            raise HTTPException(status_code=404, detail="Store not found for the user.")
        
        if store.store_status == StoreStatus.SUSPENDED:
            raise HTTPException(status_code=403, detail="Your store is suspended.")
            
        store_id = store.id

        if not isinstance(product_data, list):
            product_data = [product_data]

        created_products = []
        for p_data in product_data:
            # SKU generation
            if not p_data.get("sku"):
                prefix = (p_data.get("category") or "PRD")[:3].upper()
                sku = generate_sku(prefix)
                while db.query(Product).filter(Product.sku == sku).first():
                    sku = generate_sku(prefix)
                p_data["sku"] = sku
            else:
                if db.query(Product).filter(Product.sku == p_data['sku']).first():
                    raise HTTPException(
                        status_code=400,
                        detail=f"SKU {p_data['sku']} already exists.",
                    )

            # Pricing & Discount Logic
            price = p_data.get("price")
            discount_price = p_data.get("discount_price")
            discount_percentage = None
            if discount_price and price > 0:
                discount_percentage = int(((price - discount_price) / price) * 100)

            # Negotiation validation
            if p_data.get("negotiable"):
                if not p_data.get("least_accepted_price"):
                    raise HTTPException(status_code=400, detail="Minimum acceptable price required.")
                if p_data.get("least_accepted_price") >= price:
                    raise HTTPException(status_code=400, detail="Minimum price must be less than original price.")
            else:
                p_data["least_accepted_price"] = None

            new_product = Product(
                store_id=store_id,
                owner_id=user_id,
                name=p_data.get("name"),
                description=p_data.get("description"),
                price=price,
                stock=p_data.get("stock", 0),
                category=p_data.get("category"),
                category_id=p_data.get("category_id"),
                image_url=p_data.get("image_url"), # Fallback
                sku=p_data.get("sku"),
                negotiable=p_data.get("negotiable", False),
                least_accepted_price=p_data.get("least_accepted_price"),
                product_status=p_data.get("product_status", "available"),
                discount_price=discount_price,
                discount_percentage=discount_percentage,
                is_featured=p_data.get("is_featured", False),
                featured_priority=p_data.get("featured_priority", 0),
                tags=p_data.get("tags", []),
                attributes=p_data.get("attributes", {}),
                flash_sale_end=p_data.get("flash_sale_end")
            )
            
            db.add(new_product)
            db.flush() # Get product_id

            # Handle Multiple Images
            images_data = p_data.get("images", [])
            for img in images_data:
                new_img = ProductImage(
                    product_id=new_product.product_id,
                    url=img.get("url"),
                    is_primary=img.get("is_primary", False),
                    alt_text=img.get("alt_text")
                )
                db.add(new_img)

            created_products.append(new_product)

        try:
            db.commit()
            for p in created_products:
                db.refresh(p)
        except Exception as e:
            db.rollback()
            logger.error(f"Error uploading products: {str(e)}")
            raise HTTPException(status_code=500, detail="Failed to upload products.")

        return check_single_list(
            {"message": "Product(s) uploaded successfully.", "data": [ProductManager._to_dict(p) for p in created_products]}
        )

    @staticmethod
    def _to_dict(product: Product):
        """Helper to convert product and its images to dict."""
        p_dict = {c.name: getattr(product, c.name) for c in product.__table__.columns}
        p_dict["images"] = [
            {"url": img.url, "is_primary": img.is_primary, "alt_text": img.alt_text}
            for img in product.images
        ]
        # Include store info for homepage compatibility
        if product.store:
            p_dict["store"] = {"id": str(product.store.id), "name": product.store.store_name}
        return p_dict

    @staticmethod
    @service_handler("Get all products")
    async def get_all_products(user_id, db: Session):
        products = db.query(Product).filter(Product.owner_id == user_id).all()
        return check_many_items({
            "message": "Products fetched successfully.",
            "count": len(products),
            "data": [ProductManager._to_dict(p) for p in products],
        })

    @staticmethod
    @service_handler("Get product by ID")
    async def get_product_with_id(product_id, db: Session):
        product = db.query(Product).filter(Product.product_id == product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")
        return check_single_list({"message": "Product fetched", "data": [ProductManager._to_dict(product)]})

    @staticmethod
    @service_handler("Delete product")
    async def delete_product(product_id, user_id, db: Session):
        product = db.query(Product).filter(Product.product_id == product_id, Product.owner_id == user_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")
        db.delete(product)
        db.commit()
        return {"message": "Product deleted successfully."}

    @staticmethod
    @service_handler("Update product")
    async def update_product(product_id, user_id, product_data, db: Session):
        product = db.query(Product).filter(Product.product_id == product_id, Product.owner_id == user_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")
            
        # Check if store is suspended
        if product.store and product.store.store_status == StoreStatus.SUSPENDED:
             raise HTTPException(status_code=403, detail="Your store is suspended.")
        
        # Pricing Logic
        if "price" in product_data or "discount_price" in product_data:
            price = product_data.get("price", product.price)
            discount_price = product_data.get("discount_price", product.discount_price)
            if discount_price and price > 0:
                product.discount_percentage = int(((price - discount_price) / price) * 100)
            elif discount_price is None:
                product.discount_percentage = None

        # Images update logic (replaces all images for simplicity in MVP)
        if "images" in product_data:
            db.query(ProductImage).filter(ProductImage.product_id == product_id).delete()
            for img in product_data["images"]:
                new_img = ProductImage(
                    product_id=product_id,
                    url=img.get("url"),
                    is_primary=img.get("is_primary", False),
                    alt_text=img.get("alt_text")
                )
                db.add(new_img)

        for key, value in product_data.items():
            if key not in ["images"]:
                setattr(product, key, value)
        
        db.commit()
        db.refresh(product)
        return check_single_list({"message": "Product updated", "data": [ProductManager._to_dict(product)]})

    @staticmethod
    async def filter_product(
        name, category, price_min, price_max, user_id, sku, negotiable, db: Session,
        page=1, size=20, category_id=None
    ):
        # 1. If filtering by specific seller (store), check status first to notify user
        if user_id:
            store_check = db.query(Store).filter(Store.owner_id == user_id).first()
            if store_check and store_check.store_status == StoreStatus.SUSPENDED:
                raise HTTPException(status_code=403, detail="This store has been suspended.")
        
        query = db.query(Product).join(Product.store) # Join with store to check status
        
        # 2. General Public Search: Filter out products from suspended/inactive stores
        query = query.filter(Store.store_status == StoreStatus.ACTIVE)
        
        if user_id: query = query.filter(Product.owner_id == user_id)
        if name: query = query.filter(or_(Product.name.ilike(f"%{name}%"), Product.description.ilike(f"%{name}%")))
        if category: query = query.filter(Product.category.ilike(f"%{category}%"))
        if category_id: query = query.filter(Product.category_id == category_id)
        if price_min is not None: query = query.filter(Product.price >= price_min)
        if price_max is not None: query = query.filter(Product.price <= price_max)
        if sku: query = query.filter(Product.sku == sku)
        if negotiable is not None: query = query.filter(Product.negotiable == negotiable)

        total = query.count()
        products = query.order_by(desc(Product.created_at)).offset((page-1)*size).limit(size).all()
        
        return {
            "message": "Products fetched",
            "total": total,
            "page": page,
            "size": size,
            "data": [ProductManager._to_dict(p) for p in products]
        }
