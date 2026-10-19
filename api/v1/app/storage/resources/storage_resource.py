from fastapi import APIRouter, UploadFile, File, HTTPException, status
from api.v1.utils.r2_client import r2_client
import uuid
import os

router = APIRouter(prefix="/api/v1/storage", tags=["storage"])

@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...), 
    bucket_type: str = "product",
    bucket_name: str = None,
    folder: str = None
):
    try:
        # Generate a unique file name to avoid collisions
        file_extension = os.path.splitext(file.filename)[1]
        unique_file_name = f"{uuid.uuid4()}{file_extension}"
        
        # Read file content
        file_content = await file.read()
        content_type = file.content_type
        
        # Upload to R2
        result = r2_client.upload_file(
            file_content, 
            unique_file_name, 
            content_type, 
            bucket_type=bucket_type,
            bucket_name=bucket_name,
            folder=folder
        )
        
        return {
            "message": "File uploaded successfully",
            "data": result
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upload file: {str(e)}"
        )

@router.delete("/delete/{file_name}")
async def delete_file(
    file_name: str, 
    bucket_type: str = "product",
    bucket_name: str = None,
    folder: str = None
):
    try:
        r2_client.delete_file(
            file_name, 
            bucket_type=bucket_type,
            bucket_name=bucket_name,
            folder=folder
        )
        return {"message": f"File {file_name} deleted successfully"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to delete file: {str(e)}"
        )
