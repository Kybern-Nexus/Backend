"""Verified-handover eligibility, immutable originals and scoped public threads."""

# ruff: noqa: F401,F811
from uuid import uuid4
from types import SimpleNamespace
import pytest
from fastapi import HTTPException, Response
from pydantic import ValidationError
from sqlalchemy import update, select
from sqlalchemy.exc import DBAPIError
from verification.test_receipt_confirmation import received
from verification.test_fulfilment_lifecycle import (
    funded,
    scenario,
    prepared,
    buyer_cart,
    chat,
    catalog,
    identity,
    work,
)
from api.modules.engagement import reviews
from api.modules.engagement.review_models import Review
from api.modules.commerce.ledger_models import LedgerItem
from api.v1.app.user.models.user_model import User

pytestmark = pytest.mark.integration


def test_verified_reviews_preserve_original_and_scope_followups(received):
    scope = received
    with scope.ctx[0].begin() as db:
        user = db.get(User, scope.ctx[2])
        order, items = reviews.eligible(db, user, scope.ident)
        product = items[0].terms["selection"]["product_id"]
        from uuid import UUID

        feedback = reviews.Feedback(
            rating=1, body="Wrong size arrived. I have asked the merchant for help."
        )
        row = reviews.create(db, user, order.id, "product", UUID(product), feedback)
        rid = row.id
        assert (
            reviews.create(db, user, order.id, "product", UUID(product), feedback).id
            == rid
        )
        with pytest.raises(HTTPException) as exc:
            reviews.create(
                db,
                user,
                order.id,
                "product",
                UUID(product),
                reviews.Feedback(rating=5, body="Changed feedback"),
            )
        assert exc.value.status_code == 409
        cmd = reviews.Comment(
            client_id=uuid4(), body="The merchant is arranging a replacement."
        )
        first = reviews.comment(db, user, rid, cmd)
        assert reviews.comment(db, user, rid, cmd).id == first.id
        merchant = db.get(User, scope.ctx[1])
        assert (
            reviews.comment(
                db,
                merchant,
                rid,
                reviews.Comment(client_id=uuid4(), body="We are resolving this."),
            ).role
            == "merchant"
        )
        with pytest.raises(HTTPException):
            reviews.comment(
                db,
                SimpleNamespace(id=uuid4()),
                rid,
                reviews.Comment(client_id=uuid4(), body="Not a participant"),
            )
        reviews.report(db, user, rid, "abuse")
        reviews.report(db, user, rid, "abuse")
        store = reviews.create(
            db,
            user,
            order.id,
            "store",
            order.store_id,
            reviews.Feedback(rating=2, body="Slow communication."),
        )
        assert store.target_kind == "store"
    with scope.ctx[0].begin() as db:
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(Review).where(Review.id == rid).values(body="Overwritten")
            )
        assert db.get(Review, rid).rating == 1


def test_reviews_require_owned_verified_handover(funded):
    ctx, order, *_ = funded
    from uuid import UUID

    with ctx[0]() as db:
        for user_id in [ctx[1], ctx[2]]:
            with pytest.raises(HTTPException) as exc:
                reviews.eligible(db, db.get(User, user_id), UUID(order["id"]))
            assert exc.value.status_code == (404 if user_id == ctx[1] else 409)


@pytest.mark.parametrize(
    "body", ["   ", "Contact buyer@example.test", "Call +234 801 234 5678"]
)
def test_public_feedback_rejects_blank_or_obvious_personal_data(body):
    with pytest.raises(ValidationError):
        reviews.Feedback(rating=1, body=body)
    with pytest.raises(ValidationError):
        reviews.Comment(client_id=uuid4(), body=body)


def test_review_moderation_is_privileged_auditable_and_reversible(
    received, monkeypatch
):
    from uuid import UUID
    from api.modules.engagement import moderation, reviews_http
    from api.modules.engagement.review_models import ReviewModeration

    scope = received
    with scope.ctx[0].begin() as db:
        buyer = db.get(User, scope.ctx[2])
        order, items = reviews.eligible(db, buyer, scope.ident)
        pid = UUID(items[0].terms["selection"]["product_id"])
        row = reviews.create(
            db,
            buyer,
            order.id,
            "product",
            pid,
            reviews.Feedback(
                rating=1, body="Poor experience. Please improve communication."
            ),
        )
        cmd = moderation.Decision(
            command_id=uuid4(),
            review_id=row.id,
            staff_subject="synthetic-staff",
            evidence_ref="synthetic-reviewed-evidence",
            action="hide",
            reason="abuse",
        )
        with pytest.raises(HTTPException) as exc:
            moderation.apply(db, cmd)
        assert exc.value.status_code == 403
        assert reviews_http.listing("product", pid, 1, 20, db)["count"] == 1

        class Authority:
            def verify(self, db, decision):
                return decision.staff_subject == "synthetic-staff"

        monkeypatch.setattr(moderation, "AUTHORITY", Authority())
        event = moderation.apply(db, cmd)
        assert moderation.apply(db, cmd).id == event.id
        assert reviews_http.listing("product", pid, 1, 20, db)["count"] == 0
        permission = reviews_http.participant(row.id, Response(), buyer, db)
        assert permission == {
            "hidden": True,
            "can_add_photo": False,
            "can_comment": False,
        }
        with pytest.raises(HTTPException):
            reviews.comment(
                db,
                buyer,
                row.id,
                reviews.Comment(client_id=uuid4(), body="Hidden review follow-up."),
            )
        assert (
            db.get(Review, row.id).body
            == "Poor experience. Please improve communication."
        )
        restore = cmd.model_copy(update={"command_id": uuid4(), "action": "restore"})
        moderation.apply(db, restore)
        assert reviews_http.listing("product", pid, 1, 20, db)["count"] == 1
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(ReviewModeration)
                .where(ReviewModeration.id == event.id)
                .values(reason="spam")
            )
        comment = reviews.comment(
            db,
            buyer,
            row.id,
            reviews.Comment(client_id=uuid4(), body="Follow-up details."),
        )
        moderation.apply(
            db, cmd.model_copy(update={"command_id": uuid4(), "comment_id": comment.id})
        )
        assert reviews_http.comments(row.id, 1, 20, db)["items"] == []


def test_open_dispute_never_blocks_honest_review(received):
    from uuid import UUID
    from api.modules.commerce import disputes
    from api.modules.commerce.receipts import Selection

    scope = received
    with scope.ctx[0].begin() as db:
        buyer = db.get(User, scope.ctx[2])
        disputes.open_case(
            db,
            buyer.id,
            scope.ident,
            disputes.OpenCase(
                client_id=uuid4(),
                items=[Selection(item_id=scope.item_id, quantity="0.5")],
                reason="incorrect",
                detail="The item received was the wrong selection.",
            ),
        )
        order, items = reviews.eligible(db, buyer, scope.ident)
        pid = UUID(items[0].terms["selection"]["product_id"])
        row = reviews.create(
            db,
            buyer,
            order.id,
            "product",
            pid,
            reviews.Feedback(
                rating=1, body="Wrong item received. The dispute is still open."
            ),
        )
        assert row.rating == 1


def test_database_rejects_forged_review_without_handover(funded):
    from uuid import UUID

    ctx, order, *_ = funded
    with ctx[0].begin() as db:
        item = db.scalar(
            __import__("sqlalchemy")
            .select(LedgerItem)
            .where(LedgerItem.order_id == UUID(order["id"]))
        )
        from api.modules.commerce.order_models import CheckoutOrder

        purchase = db.get(CheckoutOrder, UUID(order["id"]))
        with pytest.raises(DBAPIError), db.begin_nested():
            db.add(
                Review(
                    order_id=purchase.id,
                    buyer_id=purchase.buyer_id,
                    store_id=purchase.store_id,
                    product_id=UUID(item.terms["selection"]["product_id"]),
                    target_kind="product",
                    target_id=UUID(item.terms["selection"]["product_id"]),
                    rating=5,
                    body="Forged purchase claim.",
                )
            )
            db.flush()


def test_photo_followups_are_bounded_owned_and_immutable(
    received, tmp_path, monkeypatch, browser_redis_lifespan
):
    from io import BytesIO
    from PIL import Image
    from uuid import UUID
    from api.modules.engagement import photos
    from api.modules.engagement.review_models import ReviewPhoto, ReviewComment
    from api.modules.media import service as media
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    scope = received
    image = BytesIO()
    Image.new("RGB", (32, 24), "red").save(image, format="PNG")
    raw = image.getvalue()
    with scope.ctx[0].begin() as db:
        buyer = db.get(User, scope.ctx[2])
        order, items = reviews.eligible(db, buyer, scope.ident)
        pid = UUID(items[0].terms["selection"]["product_id"])
        review = reviews.create(
            db,
            buyer,
            order.id,
            "product",
            pid,
            reviews.Feedback(
                rating=2, body="The purchased item had a visible problem."
            ),
        )
        command = reviews.Comment(client_id=uuid4(), body="Photo of the received item.")
        first = photos.upload(db, buyer, review.id, command, raw)
        assert photos.upload(db, buyer, review.id, command, raw).id == first.id
        with Image.open(BytesIO(photos.public(db, first.id, 768))) as normalized:
            assert normalized.format == "WEBP" and not normalized.getexif()
        assert media.key(first.id, 768, namespace="reviews") != media.key(first.id, 768)
        with pytest.raises(HTTPException):
            photos.upload(db, db.get(User, scope.ctx[1]), review.id, command, raw)
        with pytest.raises(HTTPException):
            photos.upload(db, buyer, review.id, command, b"different bytes")
        for _ in range(2):
            photos.upload(
                db,
                buyer,
                review.id,
                reviews.Comment(client_id=uuid4(), body="Another view of the item."),
                raw,
            )
        with pytest.raises(HTTPException) as exc:
            photos.upload(
                db,
                buyer,
                review.id,
                reviews.Comment(client_id=uuid4(), body="Extra view."),
                raw,
            )
        assert exc.value.status_code == 409
        assert (
            db.get(Review, review.id).body
            == "The purchased item had a visible problem."
        )
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(
                update(ReviewPhoto)
                .where(ReviewPhoto.id == first.id)
                .values(source_sha256="0" * 64)
            )
        from api.modules.engagement import moderation

        class Authority:
            def verify(self, db, decision):
                return True

        monkeypatch.setattr(moderation, "AUTHORITY", Authority())
        event = moderation.Decision(
            command_id=uuid4(),
            review_id=review.id,
            comment_id=first.comment_id,
            staff_subject="synthetic-staff",
            evidence_ref="synthetic-photo-review",
            action="hide",
            reason="personal_information",
        )
        moderation.apply(db, event)
        with pytest.raises(HTTPException) as exc:
            photos.public(db, first.id, 768)
        assert exc.value.status_code == 404
        moderation.apply(
            db, event.model_copy(update={"command_id": uuid4(), "action": "restore"})
        )
        assert photos.public(db, first.id, 768).startswith(b"RIFF")


def test_invalid_photo_never_creates_comment_or_public_object(
    received, tmp_path, monkeypatch, browser_redis_lifespan
):
    from uuid import UUID
    from api.modules.engagement import photos
    from api.modules.engagement.review_models import ReviewComment
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    scope = received
    with scope.ctx[0].begin() as db:
        buyer = db.get(User, scope.ctx[2])
        order, items = reviews.eligible(db, buyer, scope.ident)
        row = reviews.create(
            db,
            buyer,
            order.id,
            "product",
            UUID(items[0].terms["selection"]["product_id"]),
            reviews.Feedback(rating=3, body="My purchase feedback."),
        )
        with pytest.raises(HTTPException):
            photos.upload(
                db,
                buyer,
                row.id,
                reviews.Comment(client_id=uuid4(), body="Photo caption."),
                b'<svg onload="alert(1)"></svg>',
            )
        assert (
            db.scalar(select(ReviewComment).where(ReviewComment.review_id == row.id))
            is None
        )
        assert not list(tmp_path.rglob("*.webp"))


def test_review_s3_media_requires_separate_private_bucket(monkeypatch):
    from api.modules.media import service as media
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "MEDIA_PUBLIC_BUCKET", "catalog-public")
    for value in ["", "catalog-public"]:
        monkeypatch.setattr(settings, "MEDIA_REVIEW_PRIVATE_BUCKET", value)
        with pytest.raises(HTTPException):
            media.bucket("reviews")
    monkeypatch.setattr(settings, "MEDIA_REVIEW_PRIVATE_BUCKET", "review-private")
    assert media.bucket("reviews") == "review-private"
    assert media.bucket("catalog") == "catalog-public"
    with pytest.raises(HTTPException):
        media.key(uuid4(), 768, namespace="../private")


def test_review_photo_upload_envelope_is_bounded_before_multipart(monkeypatch):
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "MEDIA_MAX_BYTES", 1024)
    app = FastAPI()
    app.add_middleware(BrowserBoundary)

    @app.post("/api/v1/reviews/threads/{review_id}/photos")
    async def receive(review_id: str, request: Request):
        await request.body()
        return {"unexpected": True}

    path = f"/api/v1/reviews/threads/{uuid4()}/photos"
    with TestClient(app) as client:
        assert client.post(path, content=b"x" * 70000).status_code == 413
        assert (
            client.post(path, content=iter([b"x" * 35000, b"x" * 35000])).status_code
            == 413
        )


def test_simultaneous_photo_and_text_followups_use_consistent_locks(
    received, tmp_path, monkeypatch, browser_redis_lifespan
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from io import BytesIO
    from PIL import Image
    from uuid import UUID
    from sqlalchemy import func
    from api.modules.engagement import photos
    from api.modules.engagement.review_models import ReviewComment, ReviewPhoto
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    scope = received
    image = BytesIO()
    Image.new("RGB", (20, 20), "blue").save(image, format="PNG")
    with scope.ctx[0].begin() as db:
        buyer = db.get(User, scope.ctx[2])
        order, items = reviews.eligible(db, buyer, scope.ident)
        row = reviews.create(
            db,
            buyer,
            order.id,
            "product",
            UUID(items[0].terms["selection"]["product_id"]),
            reviews.Feedback(rating=3, body="My experience with this purchase."),
        )
        rid = row.id
    barrier = Barrier(2)

    def append(photo):
        with scope.ctx[0].begin() as db:
            buyer = db.get(User, scope.ctx[2])
            barrier.wait(timeout=10)
            command = reviews.Comment(
                client_id=uuid4(),
                body="Buyer photo." if photo else "Buyer text follow-up.",
            )
            return (
                photos.upload(db, buyer, rid, command, image.getvalue()).id
                if photo
                else reviews.comment(db, buyer, rid, command).id
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(append, kind) for kind in [True, False]]
        assert all(job.result(timeout=20) for job in jobs)
    with scope.ctx[0]() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReviewComment)
                .where(ReviewComment.review_id == rid)
            )
            == 2
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ReviewPhoto)
                .where(ReviewPhoto.review_id == rid)
            )
            == 1
        )


def test_actual_multipart_photo_contract_with_cookie_and_csrf(
    received, tmp_path, monkeypatch, browser_redis_lifespan
):
    from io import BytesIO
    from PIL import Image
    from uuid import UUID
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.modules.engagement import reviews_http
    from api.infrastructure.identity import sessions
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.v1.database.db import get_db
    from api.v1.utils.config import settings

    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    scope = received
    app = FastAPI(lifespan=browser_redis_lifespan)
    app.include_router(reviews_http.router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def database():
        with scope.ctx[0]() as db:
            yield db

    app.dependency_overrides[get_db] = database
    with scope.ctx[0].begin() as db:
        buyer = db.get(User, scope.ctx[2])
        order, items = reviews.eligible(db, buyer, scope.ident)
        row = reviews.create(
            db,
            buyer,
            order.id,
            "product",
            UUID(items[0].terms["selection"]["product_id"]),
            reviews.Feedback(rating=2, body="The wrong item was received."),
        )
        rid = row.id
        pair = sessions.create(db, buyer, settings)
    image = BytesIO()
    Image.new("RGB", (32, 24), "red").save(image, format="PNG")
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        response = client.post(
            f"/api/v1/reviews/threads/{rid}/photos",
            headers={"X-CSRF-Token": token},
            files={"file": ("received.png", image.getvalue(), "image/png")},
            data={
                "client_id": str(uuid4()),
                "caption": "Photo of the received item.",
                "acknowledged": "true",
            },
        )
        assert response.status_code == 200, response.text
        assert client.get(response.json()["url"]).content.startswith(b"RIFF")
