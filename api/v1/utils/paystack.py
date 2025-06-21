import requests
from .config import settings

class PaystackService:
    BASE_URL = "https://api.paystack.co"
    SECRET_KEY = settings.PAYSTACK_SECRET_KEY

    @classmethod
    def _headers(cls):
        return {"Authorization": f"Bearer {cls.SECRET_KEY}"}

    @classmethod
    async def initiate_payment(cls, email: str, amount: float, metadata: dict):
        url = f"{cls.BASE_URL}/transaction/initialize"
        payload = {
            "email": email,
            "amount": int(amount * 100),  # Paystack expects amount in kobo
            "metadata": metadata
        }
        response = requests.post(url, headers=cls._headers(), json=payload)
        res_json = response.json()
        return res_json["data"]["authorization_url"], res_json["data"]["reference"]

    @classmethod
    async def verify_payment(cls, reference: str):
        url = f"{cls.BASE_URL}/transaction/verify/{reference}"
        response = requests.get(url, headers=cls._headers())
        return response.json()