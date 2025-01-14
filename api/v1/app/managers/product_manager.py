#!/usr/bin/python3

from fastapi import HTTPException, status

from ....supabase.supabase_client import supabase
from ....v1.utils.check_stock import check_many_items, check_single_list


class ProductManager:

    @staticmethod
    async def upload_product(user_id, product_data):

        store_id = supabase.table("stores").select('*').eq("owner_id", user_id).execute()
        # Extract the data from the response
        if store_id.data:
            store_id = store_id.data[0].get("id")
        else:
            raise HTTPException(
                status_code=404,
                detail="Store not found for the this user."
            )
        product_data["store_id"] = store_id
        product_data["owner_id"] = user_id

        response = supabase.table("products").insert(product_data).execute()
        result = check_single_list(response)
        return result

    @staticmethod
    async def get_all_products(user_id):
        result = supabase.table("products").select("*").eq("owner_id", user_id).execute()

        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You have no products at the moment."
            )
        response = check_many_items(result.model_dump())
        return response

    @staticmethod
    async def get_product_with_id(product_id):
        result = supabase.table("products").select("*").eq("product_id", product_id).execute()
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such product, we can't delete."
            )
        response = check_single_list(result.model_dump())
        return response

    @staticmethod
    async def delete_product(product_id, user):
        result = supabase.table("products").select("*").eq("product_id", product_id).eq("user_id", user).execute()
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such product, we can't delete."
            )
        response = supabase.table('products').delete().eq('product_id', product_id).execute()
        # result = check_stock_availability(response.model_dump())
        return response

    @staticmethod
    async def update_product(product_id, user_id, product_data):

        result = (supabase.table("products").select("*").eq("owner_id", user_id)
                  .eq("product_id", product_id).single().execute())
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such product, we can't update."
            )

        response = supabase.table("products").update(product_data).eq("product_id", product_id).execute()
        result = check_single_list(response.model_dump())
        return result

    @staticmethod
    async def filter_product(name, category, price_min, price_max, user_id):
        try:
            query = supabase.table("products").select("*").eq("owner_id", user_id)
            if name:
                # Case-insensitive match for name
                query = query.ilike("name", f"%{name}%")

            if category:
                # Case-insensitive match for category
                query = query.ilike("category", f"%{category}%")

            if price_min is not None:
                query = query.gte("price", price_min)

            if price_max is not None:
                query = query.lte("price", price_max)

                # Execute the final query
            response = query.execute()

            if response.data:
                result = check_single_list(response.model_dump())
                return result
            else:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No products found matching the criteria."
                )
        except Exception as ex:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(ex)
            )
