#!/usr/bin/python3

from fastapi import HTTPException, status
# from api.v1.utils.upload_product_img import upload_product_img
from ...app.schemas.requests.product import UploadProductDb, ProductCreate
from ....supabase.supabase_client import supabase, service_client


class ProductManager:

    @staticmethod
    async def upload_product(user_id, product_data):

        store_id = supabase.table("stores").select('*').eq("owner_id", user_id).execute()
        # Extract the data from the response
        if store_id.data:
            store_id = store_id.data[0].get("id")  # Assuming the store ID is in the "id" field
        else:
            raise HTTPException(
                status_code=404,
                detail="Store not found for the this user."
            )
        product_data["store_id"] = store_id
        product_data["owner_id"] = user_id
        # Log the data for debugging
        print("Product Data:", product_data)

        response = service_client.table("products").insert(product_data).execute()
        return response

    # if file == None:
    #     pass
    # response = await upload_product_img(file=file)
    # if response["data"]["error"] == "null":
    #     raise HTTPException(status_code=status.HTTP_409_CONFLICT,
    #                         detail="We are not able to upload the image, try again")
    # img_url = response["data"]["fullPath"]

    # validate the data to be uploaded to the db and the image_url
    # print(type(product_data))

    # product_payload = UploadProductDb(
    #     name=product_data.name,
    #     description=product_data.description,
    #     price=product_data.price,
    #     stock=product_data.stock,
    #     category=product_data.category,
    #     image_url=product_data.image_url,
    #     user_id=user_id
    # )
    # payload = product_data

    # print()
    @staticmethod
    async def get_all_products(user_id):
        result = service_client.table("products").select("*").eq("owner_id", user_id).execute()

        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You have no products at the moment."
            )
        return result

    @staticmethod
    async def get_product_with_id(product_id):
        result = service_client.table("products").select("*").eq("product_id", product_id).execute()
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such product, we can't delete."
            )
        return result

    @staticmethod
    async def delete_product(product_id):
        result = service_client.table("products").select("*").eq("product_id", product_id).execute()
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such product, we can't delete."
            )
        response = service_client.table('products').delete().eq('product_id', product_id).execute()
        return response

    @staticmethod
    async def update_product(product_id, user_id, product_data):
        result = (service_client.table("products").select("*").eq("owner_id", user_id)
                  .eq("product_id", product_id).single().execute())
        if not result.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="You don't have such product, we can't update."
            )

        response = service_client.table("products").update(product_data).eq("product_id", product_id).execute()
        return response
