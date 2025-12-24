"""product manager."""

import logging
from fastapi import HTTPException, status
from api.v1.utils.check_stock import check_many_items, check_single_list
from api.v1.utils.sku import generate_sku
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_
from api.v1.app.store.models.store_model import Store
from api.v1.app.store.models.product_model import Product
from api.v1.utils.check_stock import check_many_items, check_single_list
from api.v1.utils.sku import generate_sku
from api.v1.utils.decorators import service_handler
import logging
from fastapi import HTTPException, status
import uuid

logger = logging.getLogger(__name__)


class ProductManager:
    """product manager class."""

    @staticmethod
    @service_handler("Upload product")
    async def upload_product(user_id, product_data, db: Session):
        """upload product."""
        store = db.query(Store).filter(Store.owner_id == user_id).first()

        if not store:
            raise HTTPException(status_code=404, detail="Store not found for the user.")
        store_id = store.id

        if not isinstance(product_data, list):
            product_data = [product_data]

        created_products = []
        for product in product_data:
            # We construct the model instance directly
            
            if not product.get("sku"):
                prefix = product.get("category", "PRD")[:3].upper()
                sku = generate_sku(prefix)
                while db.query(Product).filter(Product.sku == sku).first():
                    sku = generate_sku(prefix)
                product["sku"] = sku
            else:
                if db.query(Product).filter(Product.sku == product['sku']).first():
                    raise HTTPException(
                        status_code=400,
                        detail=f"SKU {product['sku']} already exists. Please provide a unique SKU.",
                    )

            # Validate pricing logic
            if product.get("negotiable"):
                if not product.get("least_accepted_price"):
                    raise HTTPException(
                        status_code=400,
                        detail="Minimum acceptable price required when negotiation is enabled.",
                    )
                if product.get("least_accepted_price") >= product.get("price"):
                    raise HTTPException(
                        status_code=400,
                        detail="Minimum price must be less than the original price.",
                    )
            else:
                product["least_accepted_price"] = None

            new_product = Product(
                store_id=store_id,
                owner_id=user_id,
                name=product.get("name"),
                description=product.get("description"),
                price=product.get("price"),
                stock=product.get("stock"),
                category=product.get("category"),
                image_url=str(product.get("image_url")),
                sku=product.get("sku"),
                negotiable=product.get("negotiable", False),
                least_accepted_price=product.get("least_accepted_price"),
                product_status=product.get("product_status", "available"),
                # Add other fields as necessary from product_data
            )
            
            db.add(new_product)
            created_products.append(new_product)

        try:
            db.commit()
            for p in created_products:
                db.refresh(p)
        except Exception as e:
            db.rollback()
            logger.error(f"Error uploading products: {str(e)}")
            raise HTTPException(status_code=500, detail="Failed to upload products.")

        # Convert SQLAlchemy objects to dictionaries
        products_dict = []
        for p in created_products:
            p_dict = {c.name: getattr(p, c.name) for c in p.__table__.columns}
            products_dict.append(p_dict)

        return check_single_list(
            {"message": "Product(s) uploaded successfully.", "data": products_dict}
        )

    @staticmethod
    @service_handler("Get all products")
    async def get_all_products(user_id, db: Session):
        """get all products."""
        products = db.query(Product).filter(Product.owner_id == user_id).all()
        if not products:
            raise HTTPException(
                status_code=404, detail="You have no products at the moment."
            )
        
        products_dict = []
        for p in products:
            p_dict = {c.name: getattr(p, c.name) for c in p.__table__.columns}
            products_dict.append(p_dict)
            
        return check_many_items(
            {
                "message": "Products fetched successfully.",
                "count": len(products),
                "data": products_dict,
            }
        )

    @staticmethod
    @service_handler("Get product by ID")
    async def get_product_with_id(product_id, db: Session):
        """get product with ID."""
        product = db.query(Product).filter(Product.product_id == product_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="You don't have such product.")
        
        product_dict = {c.name: getattr(product, c.name) for c in product.__table__.columns}
        
        return check_single_list(
            {"message": "Product fetched successfully.", "data": [product_dict]}
        )

    @staticmethod
    @service_handler("Delete product")
    async def delete_product(product_id, user_id, db: Session):
        """delete product."""
        product = db.query(Product).filter(Product.product_id == product_id, Product.owner_id == user_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="You don't have such product.")
        
        db.delete(product)
        db.commit()
        return {"message": "Product deleted successfully."}

    @staticmethod
    @service_handler("Update product")
    async def update_product(product_id, user_id, product_data, db: Session):
        """update product."""
        product = db.query(Product).filter(Product.product_id == product_id, Product.owner_id == user_id).first()
        if not product:
            raise HTTPException(status_code=404, detail="You don't have such product.")
        
        # Validate negotiation logic
        if product_data.get("negotiable"):
            if not product_data.get("least_accepted_price"):
                raise HTTPException(
                    status_code=400,
                    detail="Minimum acceptable price is required when negotiation is enabled.",
                )
            if product_data.get("least_accepted_price") >= product_data.get("price"):
                raise HTTPException(
                    status_code=400,
                    detail="Minimum price must be less than the listed price.",
                )
        else:
            product_data["least_accepted_price"] = None

        for key, value in product_data.items():
            if key == "image_url":
                setattr(product, key, str(value))
            else:
                setattr(product, key, value)
        
        db.commit()
        db.refresh(product)
        
        product_dict = {c.name: getattr(product, c.name) for c in product.__table__.columns}

        return check_single_list(
            {"message": "Product updated successfully", "data": [product_dict]}
        )

    @staticmethod
    @service_handler("Filter products")
    async def filter_product(
        name, category, price_min, price_max, user_id, sku, negotiable, db: Session
    ):
        """filter product."""
        query = db.query(Product).filter(Product.owner_id == user_id)
        
        if name:
            query = query.filter(Product.name.ilike(f"%{name}%"))
        if category:
            query = query.filter(Product.category.ilike(f"%{category}%"))
        if price_min is not None:
            query = query.filter(Product.price >= price_min)
        if price_max is not None:
            query = query.filter(Product.price <= price_max)
        if sku:
            query = query.filter(Product.sku == sku)
        if negotiable is not None:
            query = query.filter(Product.negotiable == negotiable)

        products = query.all()
        if not products:
            raise HTTPException(
                status_code=404, detail="No products found matching the criteria."
            )
            
        products_dict = []
        for p in products:
            p_dict = {c.name: getattr(p, c.name) for c in p.__table__.columns}
            products_dict.append(p_dict)

        return check_single_list(
            {"message": "Product fetched successfully.", "data": products_dict}
        )
