"""Navigation-only courier contact details from retained provider evidence."""

import re
from urllib.parse import urlsplit

from pydantic import EmailStr, TypeAdapter, ValidationError

_EMAIL = TypeAdapter(EmailStr)


def details(source):
    source = source if isinstance(source, dict) else {}
    courier = source.get("courier")
    courier = courier if isinstance(courier, dict) else {}
    rider = courier.get("rider_info") or source.get("rider_info")
    rider = rider if isinstance(rider, dict) else {}
    phone = rider.get("phone") or courier.get("phone")
    if (
        isinstance(phone, str)
        and len(phone) <= 40
        and re.fullmatch(r"\+?[0-9 ()-]+", phone.strip())
    ):
        phone = re.sub(r"[ ()-]", "", phone.strip())
        phone = phone if re.fullmatch(r"\+?[0-9]{7,15}", phone) else None
    else:
        phone = None
    email = courier.get("email")
    try:
        email = (
            _EMAIL.validate_python(email)
            if isinstance(email, str) and len(email) <= 120
            else None
        )
    except ValidationError:
        email = None
    url = source.get("tracking_url")
    url = url.strip() if isinstance(url, str) else None
    try:
        if (
            not url
            or len(url) > 500
            or not url.isascii()
            or any(ord(c) <= 32 for c in url)
            or "\\" in url
        ):
            url = None
        else:
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.port == 0
            ):
                url = None
    except ValueError:
        url = None
    return {"courier_phone": phone, "courier_email": email, "tracking_url": url}
