"""No remote services: media isolation, transport and shared decoder budget."""

from io import BytesIO
from threading import BoundedSemaphore
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from botocore.exceptions import ClientError
from api.modules.media import service
from api.v1.utils.config import settings


@pytest.mark.parametrize("environment", ["development", "test", "production"])
@pytest.mark.parametrize("private_bucket", ["", "public-catalog"])
def test_private_review_bucket_never_falls_back_to_public(
    monkeypatch, environment, private_bucket
):
    monkeypatch.setattr(settings, "ENVIRONMENT", environment)
    monkeypatch.setattr(settings, "MEDIA_PUBLIC_BUCKET", "public-catalog")
    monkeypatch.setattr(settings, "MEDIA_REVIEW_PRIVATE_BUCKET", private_bucket)
    with pytest.raises(HTTPException) as error:
        service.bucket("reviews")
    assert error.value.status_code == 503
    assert service.bucket("catalog") == "public-catalog"


def test_s3_region_signature_ca_and_credentials_remain_configurable(monkeypatch):
    import boto3

    captured = {}

    def client(kind, **kwargs):
        captured.update(kind=kind, **kwargs)
        return "configured-client"

    monkeypatch.setattr(boto3, "client", client)
    monkeypatch.setattr(settings, "MEDIA_S3_REGION", "eu-west-1")
    monkeypatch.setattr(
        settings, "MEDIA_S3_ENDPOINT", "https://objects.synthetic.invalid"
    )
    monkeypatch.setattr(settings, "SERVICE_CA_FILE", "/synthetic/ca.pem")
    assert service.s3() == "configured-client"
    assert captured["region_name"] == "eu-west-1"
    assert captured["verify"] == "/synthetic/ca.pem"
    assert captured["config"].signature_version == "s3v4"
    assert captured["endpoint_url"] == "https://objects.synthetic.invalid"


def test_s3_media_read_closes_stream_and_missing_keys_are_not_server_errors(
    monkeypatch,
):
    monkeypatch.setattr(settings, "MEDIA_DRIVER", "s3")
    monkeypatch.setattr(settings, "MEDIA_PUBLIC_BUCKET", "public-catalog")
    body = BytesIO(b"synthetic-webp")
    monkeypatch.setattr(
        service,
        "s3",
        lambda: SimpleNamespace(get_object=lambda **kwargs: {"Body": body}),
    )
    assert service.read(uuid4(), 320) == b"synthetic-webp"
    assert body.closed

    def missing(**kwargs):
        raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

    monkeypatch.setattr(service, "s3", lambda: SimpleNamespace(get_object=missing))
    with pytest.raises(FileNotFoundError):
        service.read(uuid4(), 320)

    def denied(**kwargs):
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")

    monkeypatch.setattr(service, "s3", lambda: SimpleNamespace(get_object=denied))
    with pytest.raises(ClientError):
        service.read(uuid4(), 320)


def test_catalog_and_review_transforms_share_the_bounded_budget(monkeypatch):
    from api.modules.engagement import photos
    from api.modules.media import http

    monkeypatch.setattr(service, "processing", BoundedSemaphore(1))
    monkeypatch.setattr(settings, "MEDIA_TRANSFORM_WAIT_SECONDS", 0)
    assert photos.media is service and http.service is service
    assert service.acquire_transform()
    try:
        assert not photos.media.acquire_transform()
        assert not http.service.acquire_transform()
    finally:
        service.processing.release()
    assert service.acquire_transform()
    service.processing.release()
