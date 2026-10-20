"""Legacy product upload entry point backed by the configured R2 storage."""
from api.v1.utils.r2_client import r2_client
from uuid import uuid4
from pathlib import Path


async def upload_product_img(file):
    result = r2_client.upload_file(
        await file.read(), f"{uuid4()}{Path(file.filename or '').suffix}",
        file.content_type, bucket_type="product",
    )
    return {"message": "File uploaded successfully", "data": result}
