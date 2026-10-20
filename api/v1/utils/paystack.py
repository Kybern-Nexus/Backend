import requests
from .config import settings

class PaystackService:
    BASE_URL = settings.PAYSTACK_BASE_URL.rstrip("/")
    SECRET_KEY = settings.PAYSTACK_SECRET_KEY

    @classmethod
    def _headers(cls):
        if not cls.SECRET_KEY.get_secret_value():
            from fastapi import HTTPException
            raise HTTPException(503, 'Payment integration is not configured')
        return {"Authorization": f"Bearer {cls.SECRET_KEY.get_secret_value()}"}

    @classmethod
    async def initiate_payment(cls, email: str, amount: float, metadata: dict):
        url = f"{cls.BASE_URL}/transaction/initialize"
        payload = {
            "email": email,
            "amount": int(amount * 100),  # Paystack expects amount in kobo
            "metadata": metadata
        }
        response = requests.post(url, headers=cls._headers(), json=payload, timeout=(settings.IO_CONNECT_TIMEOUT_SECONDS, settings.IO_TIMEOUT_SECONDS), verify=settings.SERVICE_CA_FILE or True)
        res_json = response.json()
        return res_json["data"]["authorization_url"], res_json["data"]["reference"]

    @classmethod
    async def verify_payment(cls, reference: str):
        url = f"{cls.BASE_URL}/transaction/verify/{reference}"
        response = requests.get(url, headers=cls._headers(), timeout=(settings.IO_CONNECT_TIMEOUT_SECONDS, settings.IO_TIMEOUT_SECONDS), verify=settings.SERVICE_CA_FILE or True)
        return response.json()
