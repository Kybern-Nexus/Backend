#!/usr/bin/python3

import logging
from fastapi import HTTPException, status
from ....v1.utils.check_stock import check_many_items, check_single_list
from ....v1.utils.sku import generate_sku
from ....supabase.supabase_client import supabase

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)  # Change to DEBUG for more verbosity

class ProductManager:

    @staticmethod
    async def upload_product(user_id, product_data):
        try:
            logger.info(f"Uploading product for user_id: {user_id}")
            store = supabase.table("stores").select('*').eq("owner_id", user_id).execute()

            if not store.data:
                logger.warning(f"No store found for user {user_id}")
                raise HTTPException(status_code=404, detail="Store not found for the user.")

            store_id = store.data[0].get("id")
            product_data["store_id"] = store_id
            product_data["owner_id"] = user_id

            # Handle SKU
            if not product_data.get("sku"):
                prefix = product_data.get("category", "PRD")[:3].upper()
                sku = generate_sku(prefix)
                existing_sku = supabase.table("products").select("sku").eq("sku", sku).execute()
                while existing_sku.data:
                    sku = generate_sku(prefix)
                    existing_sku = supabase.table("products").select("sku").eq("sku", sku).execute()
                product_data["sku"] = sku
            else:
                existing_sku = supabase.table("products").select("sku").eq("sku", product_data["sku"]).execute()
                if existing_sku.data:
                    logger.warning(f"Duplicate SKU: {product_data['sku']}")
                    raise HTTPException(status_code=400, detail="SKU already exists. Please provide a unique SKU.")

            response = supabase.table("products").insert(product_data).execute()
            logger.info(f"Product uploaded successfully for user_id: {user_id}")
            return check_single_list({"message": "Product uploaded successfully.", "data": response.data})

        except HTTPException as http_exc:
            logger.error(f"HTTP error in upload_product: {http_exc.detail}")
            raise http_exc
        except Exception as ex:
            logger.exception("Unhandled exception in upload_product")
            raise HTTPException(status_code=500, detail="An error occurred while uploading the product.")

    @staticmethod
    async def get_all_products(user_id):
        try:
            logger.info(f"Fetching all products for user_id: {user_id}")
            result = supabase.table("products").select("*").eq("owner_id", user_id).execute()

            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="You have no products at the moment."
                )
            return check_many_items({"data": result.data})
        except HTTPException:
            raise
        except Exception as ex:
            logger.exception("Unhandled exception in get_all_products")
            raise HTTPException(status_code=500, detail="Failed to retrieve products.")

    @staticmethod
    async def get_product_with_id(product_id):
        try:
            result = supabase.table("products").select("*").eq("product_id", product_id).execute()
            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Product not found."
                )
            return check_single_list({"data": result.data})
        except HTTPException:
            raise
        except Exception:
            logger.exception("Unhandled exception in get_product_with_id")
            raise HTTPException(status_code=500, detail="Failed to retrieve product.")

    @staticmethod
    async def delete_product(product_id, user_id):
        try:
            result = supabase.table("products").select("*").eq("product_id", product_id).eq("owner_id", user_id).execute()
            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Product not found or unauthorized."
                )
            deleted = supabase.table('products').delete().eq('product_id', product_id).execute()
            logger.info(f"Deleted product_id={product_id} by user_id={user_id}")
            return deleted
        except HTTPException:
            raise
        except Exception:
            logger.exception("Unhandled exception in delete_product")
            raise HTTPException(status_code=500, detail="Failed to delete product.")

    @staticmethod
    async def update_product(product_id, user_id, product_data):
        try:
            result = supabase.table("products").select("*").eq("owner_id", user_id).eq("product_id", product_id).single().execute()
            if not result.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Product not found or unauthorized."
                )

            response = supabase.table("products").update(product_data).eq("product_id", product_id).execute()
            return check_single_list({"message": f"Product {product_id} updated successfully", "data": response.data})
        except HTTPException:
            raise
        except Exception:
            logger.exception("Unhandled exception in update_product")
            raise HTTPException(status_code=500, detail="Failed to update product.")

    @staticmethod
    async def filter_product(name, category, price_min, price_max, user_id, sku):
        try:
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

            response = query.execute()
            if not response.data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No products found matching the criteria."
                )
            return check_single_list({"data": response.data})
        except HTTPException:
            raise
        except Exception:
            logger.exception("Unhandled exception in filter_product")
            raise HTTPException(status_code=500, detail="Failed to filter products.")
