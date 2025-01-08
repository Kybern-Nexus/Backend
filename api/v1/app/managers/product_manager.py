#!/usr/bin/python3

from fastapi import HTTPException, status
from api.v1.utils.upload_product_img import upload_product_img
from ...app.schemas.requests.product import UploadProductDb
from ....supabase.supabase_client import supabase

class ProductManager:

    @staticmethod
    async def upload_product(file, user_id, product_data):
        if file == None:
            pass
        response = await upload_product_img(file=file)
        if response["data"]["error"] == "null":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="We are not able to upload the image, try again")
        img_url = response["data"]["fullPath"]

        # validate the data to be uploaded to the db and the image_url

        product_payload = UploadProductDb(
            name=product_data.name,
            description=product_data.description,
            price=product_data.price,
            stock=product_data.stock,
            categoty=product_data.category,
            img_url=img_url,
            user_id=user_id
        )
        print(product_payload)
        response = supabase.table("products").insert(product_payload).execute()
        return response

