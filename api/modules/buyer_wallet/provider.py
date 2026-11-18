"""Staging-only, exact-money withdrawal adapter. Creating an intent is not payment."""

from decimal import Decimal

from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI, major_units
from api.infrastructure.payluk_json import canonical


class WalletAPI(StagingAPI):
    async def history_page(self, customer_id, page):
        if type(page) is not int or not 1 <= page <= 100:
            raise ValueError("Invalid history page")
        return await self._request(
            "GET",
            "/v1/payment/history",
            customer_id=customer_id,
            params={"page": page, "limit": 100},
        )

    async def refund(self, escrow_id):
        return await self._request(
            "POST",
            "/v1/escrow/dispute/resolve/" + escrow_id,
            files={
                k: (None, v)
                for k, v in {
                    "resolution": "Approved MartsPlaza order refund",
                    "status": "REFUNDED",
                    "additionalFeeRefundable": "true",
                }.items()
            },
        )

    async def dispute(self, token, customer_id):
        return await self._request(
            "POST",
            "/v1/escrow/submit-dispute/" + token,
            customer_id=customer_id,
            files={
                "message": (
                    None,
                    "Approved MartsPlaza order refund. Return the held funds to the buyer wallet.",
                )
            },
        )

    async def banks(self):
        data = await self._request("GET", "/v1/payment/bank-list")
        if not isinstance(data, list) or len(data) > 1000:
            raise PaylukAPIUnavailable()
        return data

    async def resolve(self, customer_id, bank_code, account_number):
        return await self._request(
            "POST",
            "/v1/payment/verify-account",
            customer_id=customer_id,
            json={"bankCode": bank_code, "accountNumber": account_number},
        )

    async def intent(self, customer_id, reference, amount_minor, bank):
        body = {
            "amount": Decimal(major_units(amount_minor)),
            "reference": reference,
            "transactionType": "withdrawal",
            "currency": "NGN",
            "withdrawalDetails": bank,
        }
        # _request owns headers. Supplying bytes preserves exact kobo, including
        # values beyond binary-float integer precision.
        return await self._request(
            "POST",
            "/v1/payment/create-intent",
            customer_id=customer_id,
            content=canonical(body).encode(),
            json_content=True,
        )

    async def execute(self, customer_id, reference):
        return await self._request(
            "POST",
            "/v1/payment/verify",
            customer_id=customer_id,
            json={"reference": reference},
        )

    async def history(self, customer_id, reference):
        return (await self.transaction(reference, customer_id=customer_id)).data
