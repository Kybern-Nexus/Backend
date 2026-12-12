"""Recognize explicit native credentials without overriding ambient browser cookies."""


def bearer_token(request):
    # Mixed transports always retain browser CSRF requirements. Native clients
    # send no cookies; a forged Authorization header cannot exempt a browser.
    if request.cookies:
        return None
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header.split(" ", 1)[1].strip()
    return None


def account_credentials(request, settings):
    from .sessions import cookie_names

    names = cookie_names(settings)
    return bool(
        request.cookies.get(names["access"])
        or request.cookies.get(names["refresh"])
        or bearer_token(request) is not None
    )
