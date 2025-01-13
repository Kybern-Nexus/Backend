from fastapi import HTTPException, status
from starlette.responses import JSONResponse

from api.supabase.supabase_client import service_client


async def upload_product_img(file):
    bucket_name = "product_images"
    file_name = f"public/{file.filename}"

    try:
        # Read file content as binary
        file_content = await file.read()

        # Detect MIME type from UploadFile
        content_type = file.content_type
        print(f"Detected content type: {content_type}")

        # Upload the file to Supabase storage
        response = service_client.storage.from_(bucket_name).upload(
            path=file_name,
            file=file_content,
        )

        # Check the response for errors
        if response.get("error"):
            raise HTTPException(
                status_code=400,
                detail=f"Supabase error: {response['error']['message']}"
            )

        # Log and return successful upload details
        print(f"Upload response: {response}")
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={"message": "File uploaded successfully", "data": response["data"]}
        )

    except Exception as e:
        # Log the exception for debugging
        print(f"Exception occurred: {e}")
        raise HTTPException(status_code=500, detail=str(e))
