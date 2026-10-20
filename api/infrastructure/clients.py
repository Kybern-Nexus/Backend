"""SDK construction belongs here, never in business policy."""

from redis import asyncio as redis


def create_redis_client(settings):
    options = dict(
        decode_responses=True,
        socket_timeout=settings.IO_TIMEOUT_SECONDS,
        socket_connect_timeout=settings.IO_CONNECT_TIMEOUT_SECONDS,
    )
    if settings.REDIS_URL.get_secret_value():
        if settings.REDIS_URL.get_secret_value().startswith("rediss:"):
            options.update(
                ssl_cert_reqs="required",
                ssl_check_hostname=True,
                ssl_ca_certs=settings.SERVICE_CA_FILE,
            )
        return redis.from_url(settings.REDIS_URL.get_secret_value(), **options)
    if settings.REDIS_TLS:
        options.update(
            ssl=True,
            ssl_cert_reqs="required",
            ssl_check_hostname=True,
            ssl_ca_certs=settings.SERVICE_CA_FILE,
        )
    return redis.Redis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        db=settings.REDIS_DB,
        username=settings.REDIS_USERNAME,
        password=settings.REDIS_PASSWORD.get_secret_value() or None,
        **options,
    )
