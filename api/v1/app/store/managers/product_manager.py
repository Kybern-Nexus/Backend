"""product manager."""

import logging
from fastapi import HTTPException, status
from api.v1.utils.check_stock import check_many_items, check_single_list
from api.v1.utils.sku import generate_sku
from api.supabase.supabase_client import supabase
from api.v1.utils.decorators import service_handler

logger = logging.getLogger(__name__)


class ProductManager:
    """product manager class."""

    @staticmethod
    @service_handler("Upload product")
    async def upload_product(user_id, product_data):
        """upload product."""
        store = supabase.table("stores").select("*").eq("owner_id", user_id).execute()

        if not store.data:
            raise HTTPException(status_code=404, detail="Store not found for the user.")
        store_id = store.data[0].get("id")

        if not isinstance(product_data, list):
            product_data = [product_data]

        for product in product_data:
            product["store_id"] = store_id
            product["owner_id"] = user_id

            if not product.get("sku"):
                prefix = product.get("category", "PRD")[:3].upper()
                sku = generate_sku(prefix)
                existing_sku = (
                    supabase.table("products").select("sku").eq("sku", sku).execute()
                )
                while existing_sku.data:
                    sku = generate_sku(prefix)
                    existing_sku = (
                        supabase.table("products")
                        .select("sku")
                        .eq("sku", sku)
                        .execute()
                    )
                product["sku"] = sku
            else:
                existing_sku = (
                    supabase.table("products")
                    .select("sku")
                    .eq("sku", product["sku"])
                    .execute()
                )
                if existing_sku.data:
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

        response = supabase.table("products").insert(product_data).execute()
        return check_single_list(
            {"message": "Product(s) uploaded successfully.", "data": response.data}
        )

    @staticmethod
    @service_handler("Get all products")
    async def get_all_products(user_id):
        """get all products."""
        result = (
            supabase.table("products").select("*").eq("owner_id", user_id).execute()
        )
        if not result.data:
            raise HTTPException(
                status_code=404, detail="You have no products at the moment."
            )
        return check_many_items(
            {
                "message": "Products fetched successfully.",
                "count": len(result.data),
                "data": result.data,
            }
        )

    @staticmethod
    @service_handler("Get product by ID")
    async def get_product_with_id(product_id):
        """get product with ID."""
        result = (
            supabase.table("products")
            .select("*")
            .eq("product_id", product_id)
            .execute()
        )
        if not result.data:
            raise HTTPException(status_code=404, detail="You don't have such product.")
        return check_single_list(
            {"message": "Product fetched successfully.", "data": result.data}
        )

    @staticmethod
    @service_handler("Delete product")
    async def delete_product(product_id, user_id):
        """delete product."""
        result = (
            supabase.table("products")
            .select("*")
            .eq("product_id", product_id)
            .eq("owner_id", user_id)
            .execute()
        )
        if not result.data:
            raise HTTPException(status_code=404, detail="You don't have such product.")
        deleted = (
            supabase.table("products").delete().eq("product_id", product_id).execute()
        )
        return {"message": "Product deleted successfully."}

    @staticmethod
    @service_handler("Update product")
    async def update_product(product_id, user_id, product_data):
        """update product."""
        result = (
            supabase.table("products")
            .select("*")
            .eq("owner_id", user_id)
            .eq("product_id", product_id)
            .single()
            .execute()
        )
        if not result.data:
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
        response = (
            supabase.table("products")
            .update(product_data)
            .eq("product_id", product_id)
            .execute()
        )
        return check_single_list(
            {"message": "Product updated successfully", "data": response.data}
        )

    @staticmethod
    @service_handler("Filter products")
    async def filter_product(
        name, category, price_min, price_max, user_id, sku, negotiable
    ):
        """filter product."""
        query = supabase.table("products").select("*").eq("owner_id", user_id)
        if name:
            query = query.ilike("name", f"%{name}%")
        if category:
            query = query.ilike("category", f"%{category}%")
        if price_min is not None:
            query = query.gte("price", price_min)
        if price_max is not None:
            query = query.lte("price", price_max)
        if sku:
            query = query.eq("sku", sku)
        if negotiable is not None:
            query = query.eq("negotiable", negotiable)

        response = query.execute()
        if not response.data:
            raise HTTPException(
                status_code=404, detail="No products found matching the criteria."
            )
        return check_single_list(
            {"message": "Product fetched successfully.", "data": response.data}
        )
