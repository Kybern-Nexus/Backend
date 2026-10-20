import boto3
from botocore.config import Config
from api.v1.utils.config import settings
import logging

logger = logging.getLogger(__name__)

class R2Client:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(R2Client, cls).__new__(cls)
            cls._instance._init_client()
        return cls._instance

    def _init_client(self):
        self.s3_client = None
        if not all((settings.R2_ENDPOINT_URL, settings.R2_ACCESS_KEY_ID.get_secret_value(), settings.R2_SECRET_ACCESS_KEY.get_secret_value())):
            return
        try:
            self.s3_client = boto3.client(
                's3',
                endpoint_url=settings.R2_ENDPOINT_URL,
                aws_access_key_id=settings.R2_ACCESS_KEY_ID.get_secret_value(),
                aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY.get_secret_value(),
                config=Config(signature_version='s3v4', connect_timeout=settings.IO_CONNECT_TIMEOUT_SECONDS, read_timeout=settings.IO_TIMEOUT_SECONDS, retries={'total_max_attempts': max(1, settings.IO_RETRY_ATTEMPTS + 1)}),
                verify=settings.SERVICE_CA_FILE or True,
                region_name=settings.STORAGE_REGION
            )
            self.bucket_name = settings.R2_BUCKET_NAME
            self.public_url_prefix = settings.R2_PUBLIC_URL_PREFIX
        except Exception as e:
            logger.error(f"Failed to initialize R2 client: {e}")
            raise

    def upload_file(self, file_content, file_name, content_type, bucket_type="product", bucket_name=None, folder=None):
        if self.s3_client is None:
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail="Cloudflare R2 is not configured for this environment.")
        try:
            # Determine which bucket to use
            if bucket_name:
                bucket = bucket_name
            elif isinstance(self.bucket_name, dict):
                bucket = self.bucket_name.get(bucket_type)
                if not bucket:
                    logger.warning(f"Bucket type '{bucket_type}' not found, falling back to 'product'")
                    bucket = self.bucket_name.get("product")
            else:
                bucket = self.bucket_name

            if not bucket:
                raise ValueError("No bucket name configured")

            # Handle folder/prefix
            if folder:
                key = f"{folder.strip('/')}/{file_name}"
            else:
                key = file_name

            self.s3_client.put_object(
                Bucket=bucket,
                Key=key,
                Body=file_content,
                ContentType=content_type
            )
            
            # Construct the public URL
            prefix = ""
            if isinstance(self.public_url_prefix, dict):
                prefix = self.public_url_prefix.get(bucket_type, "")

            if prefix:
                public_url = f"{prefix.rstrip('/')}/{key}"
            else:
                # If no public URL prefix is provided, we might use the endpoint URL
                # but Cloudflare R2 usually has a custom domain or a unique public URL
                public_url = f"{settings.R2_ENDPOINT_URL}/{bucket}/{key}"
            
            return {
                "file_name": file_name,
                "key": key,
                "url": public_url
            }
        except Exception as e:
            logger.error(f"Error uploading file to R2: {e}")
            raise

    def delete_file(self, file_name, bucket_type="product", bucket_name=None, folder=None):
        if self.s3_client is None:
            from fastapi import HTTPException
            raise HTTPException(status_code=503, detail="Cloudflare R2 is not configured for this environment.")
        try:
            # Determine which bucket to use
            if bucket_name:
                bucket = bucket_name
            elif isinstance(self.bucket_name, dict):
                bucket = self.bucket_name.get(bucket_type)
                if not bucket:
                    bucket = self.bucket_name.get("product")
            else:
                bucket = self.bucket_name

            if not bucket:
                raise ValueError("No bucket name configured")

            # Handle folder/prefix
            if folder:
                key = f"{folder.strip('/')}/{file_name}"
            else:
                key = file_name

            self.s3_client.delete_object(
                Bucket=bucket,
                Key=key
            )
            return True
        except Exception as e:
            logger.error(f"Error deleting file from R2: {e}")
            raise

r2_client = R2Client()
