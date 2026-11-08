"""Isolated browser test process/fixtures. Never included in runtime Docker images."""

import argparse
import os
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from verification.isolation import isolated_environment, test_search_url


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=[
            "serve",
            "seed",
            "cleanup",
            "suspend",
            "project",
            "mail",
            "dialogue",
            "benefit",
            "fulfilment",
            "release",
            "payout",
            "human-case",
            "human-review",
            "human-redecide",
            "return-delivery",
            "refund-process",
            "support-moderation",
            "support-case",
            "support-invite",
            "support-revoke",
            "notifications",
            "web",
        ],
    )
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--guest-hashes-stdin", action="store_true")
    args = parser.parse_args()
    os.environ.update(isolated_environment(os.environ))
    os.environ.update(
        CORS_ORIGINS='["http://127.0.0.1:3011"]',
        FRONTEND_URL="http://127.0.0.1:3011",
        GOOGLE_CLIENT_ID="",
        GOOGLE_CLIENT_SECRET="",
        GEMINI_API_KEY="",
        SUPPORT_MFA_ENCRYPTION_KEYS='{"v1":"c3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3Nzc3M="}',
    )
    search_run = str(
        UUID(
            os.environ.get(
                "MARTSPLAZA_BROWSER_SEARCH_RUN", "00000000-0000-0000-0000-000000000003"
            )
        )
    )
    os.environ.update(
        SEARCH_URL=test_search_url(os.environ),
        SEARCH_INDEX="verify-browser-" + search_run,
        MEDIA_ROOT="/tmp/martsplaza-browser-media/" + search_run,
    )
    from api.v1.database import db as database
    from main import app

    assert database.engine.url.database == "backend_verify"
    if args.mode == "serve":
        if os.environ.get("MARTSPLAZA_BROWSER_PUSH_TESTS") == "1":
            import base64
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives import serialization
            from pydantic import SecretStr
            from api.v1.utils.config import settings
            key = ec.derive_private_key(17, ec.SECP256R1())
            public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            settings.WEB_PUSH_REGISTRATION_ENABLED = True
            settings.WEB_PUSH_VAPID_PUBLIC_KEY = base64.urlsafe_b64encode(public).decode().rstrip("=")
            settings.WEB_PUSH_ENCRYPTION_KEYS = SecretStr('{"v1":"eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHg="}')
            settings.WEB_PUSH_DELIVERY_ENABLED = False
        from verification.browser_refunds import install

        install()
        import aiosmtplib
        import httpx
        import requests
        import uvicorn

        def no_http(*args, **kwargs):
            raise RuntimeError("Live provider access disabled in verification")

        async def no_mail(*args, **kwargs):
            raise RuntimeError("Live email disabled in verification")

        requests.sessions.Session.request = no_http
        aiosmtplib.send = no_mail
        httpx.AsyncHTTPTransport.handle_async_request = no_mail
        import json
        import re

        from api.infrastructure.identity import recovery

        async def capture_mail(email, token, purpose):
            match = re.fullmatch(
                r"browser-registration-([0-9a-f-]{36})@example.com", email
            )
            if not match:
                return False
            ident = str(UUID(match.group(1)))
            path = Path("/tmp") / ("martsplaza-auth-mail-" + ident + ".json")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as output:
                json.dump({"token": token, "purpose": purpose}, output)
            return True

        recovery.deliver = capture_mail
        uvicorn.run(app, host="127.0.0.1", port=8011, access_log=False, log_config=None)
        return
    import json

    from sqlalchemy import delete, select

    from api.infrastructure.identity.models import (
        BrowserSession,
        IdentityCart,
        OAuthIdentity,
        RefreshCredential,
        SecurityAction,
    )
    from api.v1.app.enums.enums import RoleType
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.user.models.anonymous_user import AnonymousSession
    from api.v1.app.user.models.user_model import User
    from api.v1.utils.passwords import pwd_context

    run = str(UUID(args.run_id))
    if args.mode == "refund-process":
        import asyncio

        from api.modules.commerce import refund_runner
        from api.modules.commerce.after_sales_models import RefundOperation
        from api.modules.commerce.order_models import CheckoutOrder
        from verification.browser_refunds import install

        install()
        with database.SessionLocal() as db:
            order = db.get(CheckoutOrder, UUID(run))
            buyer = db.get(User, order.buyer_id) if order else None
            assert (
                buyer
                and buyer.email.startswith("browser-discovery-")
                and buyer.email.endswith("@example.com")
            )

        async def process():
            for _ in range(20):
                await refund_runner.prepare_order(database.SessionLocal, UUID(run))
                with database.SessionLocal() as db:
                    ids = list(
                        db.scalars(
                            select(RefundOperation.id).where(
                                RefundOperation.order_id == UUID(run),
                                RefundOperation.state.in_(
                                    ["prepared", "submitting", "pending", "unknown"]
                                ),
                            )
                        )
                    )
                if not ids:
                    break
                for ident in ids:
                    await refund_runner.execute(database.SessionLocal, ident)
            with database.SessionLocal() as db:
                rows = list(
                    db.scalars(
                        select(RefundOperation).where(
                            RefundOperation.order_id == UUID(run)
                        )
                    )
                )
                assert rows and all(r.state in {"succeeded", "cancelled"} for r in rows)
                print(
                    json.dumps(
                        {
                            "confirmed": sum(r.bank_paid_at is not None for r in rows),
                            "live_provider_calls": 0,
                        }
                    )
                )

        asyncio.run(process())
        return
    if args.mode == "return-delivery":
        from uuid import uuid4

        from api.infrastructure.jobs.models import utcnow
        from api.modules.commerce import disputes, returns
        from api.modules.commerce.return_models import ReturnEvent

        with database.SessionLocal.begin() as db:
            case = db.get(disputes.DisputeCase, UUID(run))
            buyer = db.get(User, case.buyer_id) if case else None
            assert (
                buyer
                and buyer.email.startswith("browser-discovery-")
                and buyer.email.endswith("@example.com")
            )
            accepted = db.scalar(
                select(ReturnEvent).where(
                    ReturnEvent.case_id == case.id, ReturnEvent.kind == "accepted"
                )
            )
            assert accepted

            class SyntheticReturnAuthority:
                def verify(self, db, row, arrangement, proof):
                    return row.id == case.id and arrangement.id == accepted.id

            returns.verify_delivery(
                db,
                case.id,
                accepted.id,
                returns.DeliveryProof(
                    client_id=uuid4(),
                    provider="synthetic",
                    evidence_reference="synthetic-return-delivery",
                    delivered_at=utcnow(),
                ),
                authority=SyntheticReturnAuthority(),
            )
            result = disputes.view(db, case)["return_flow"]
            print(
                json.dumps(
                    result,
                    default=lambda v: (
                        v.isoformat() if hasattr(v, "isoformat") else str(v)
                    ),
                )
            )
        return
    if args.mode == "support-moderation":
        from api.modules.engagement import reviews
        from api.modules.engagement.review_models import Review
        from api.modules.support import work

        with database.SessionLocal.begin() as db:
            review = db.get(Review, UUID(run))
            buyer = db.get(User, review.buyer_id)
            assert buyer.email.startswith(
                "browser-discovery-"
            ) and buyer.email.endswith("@example.com")
            actor = db.scalar(
                select(User).where(
                    User.email
                    == buyer.email.replace(
                        "browser-discovery-", "browser-returning-", 1
                    )
                )
            )
            store = db.get(Store, review.store_id)
            reviews.report(db, db.get(User, store.owner_id), review.id, "spam")
            from uuid import uuid4

            comment = reviews.comment(
                db,
                buyer,
                review.id,
                reviews.Comment(
                    client_id=uuid4(),
                    body="Synthetic spam promotion: repeated unwanted advertising.",
                ),
            )
            work.sync(db)
            from api.modules.support.models import StaffWork

            row = db.scalar(select(StaffWork).where(StaffWork.review_id == review.id))
            work.assign(db, row.reference, actor.id, "synthetic-browser-operator")
            from api.modules.commerce.payout_models import PayoutRequest
            from api.modules.commerce import finance_cases

            target = db.scalar(
                select(PayoutRequest)
                .where(PayoutRequest.store_id == review.store_id)
                .order_by(PayoutRequest.created_at.desc())
                .limit(1)
            )
            assert target and target.provider == "synthetic_browser"
            finance = finance_cases.open_case(
                db, "payout", target.id, "synthetic_support_review", financial_hold=True
            )
            work.sync(db)
            finance_work = db.scalar(
                select(StaffWork).where(StaffWork.finance_id == finance.id)
            )
            work.assign(
                db, finance_work.reference, actor.id, "synthetic-browser-operator"
            )
            print(
                json.dumps(
                    {
                        "reference": row.reference,
                        "comment_id": str(comment.id),
                        "finance_reference": finance_work.reference,
                    }
                )
            )
        return
    if args.mode in ("human-case", "human-review", "human-redecide", "support-case"):
        from uuid import uuid4

        from api.infrastructure.jobs.models import utcnow
        from api.modules.commerce import disputes
        from api.modules.commerce import human_decisions as human
        from api.modules.commerce.human_models import DisputeHumanEvent

        with database.SessionLocal.begin() as db:
            case = db.get(disputes.DisputeCase, UUID(run))
            buyer = db.get(User, case.buyer_id) if case else None
            assert (
                buyer
                and buyer.email.startswith("browser-discovery-")
                and buyer.email.endswith("@example.com")
            )
            actor = db.scalar(
                select(User).where(
                    User.email
                    == buyer.email.replace(
                        "browser-discovery-", "browser-returning-", 1
                    )
                )
            )
            assert actor and actor.id != case.buyer_id

            if args.mode == "support-case":
                from api.modules.support import access

                access.invite(
                    db,
                    actor.id,
                    sorted(access.PERMISSIONS),
                    "synthetic-browser-operator",
                )
                access.assign(db, actor.id, case.id, "synthetic-browser-operator")
                disputes.escalate(
                    db,
                    buyer,
                    case.order_id,
                    case.id,
                    disputes.Command(client_id=uuid4()),
                )
                print(json.dumps({"case_reference": case.reference}))
                return

            class SyntheticAuthority:
                def authorize(self, db, person, target, action):
                    return person.id == actor.id and target.id == case.id

            if args.mode in ("human-case", "human-redecide"):
                if human.latest(db, case.id) is None:
                    disputes.escalate(
                        db,
                        buyer,
                        case.order_id,
                        case.id,
                        disputes.Command(client_id=uuid4()),
                    )
                result = human.decide(
                    db,
                    actor,
                    case.id,
                    human.Decision(
                        client_id=uuid4(),
                        expected_version=human.version(db, case),
                        outcomes={
                            x.item_id: "keep_without_refund"
                            for x in db.scalars(
                                select(disputes.DisputeItem).where(
                                    disputes.DisputeItem.case_id == case.id
                                )
                            )
                        },
                        reason="Synthetic human reviewed the relevant case evidence and context",
                    ),
                    SyntheticAuthority(),
                )
            else:
                request = db.scalar(
                    select(DisputeHumanEvent)
                    .where(
                        DisputeHumanEvent.case_id == case.id,
                        DisputeHumanEvent.kind == "review_requested",
                    )
                    .order_by(DisputeHumanEvent.sequence.desc())
                    .limit(1)
                )
                assert request
                result = human.review(
                    db,
                    actor,
                    case.id,
                    request.id,
                    human.ReviewDecision(
                        client_id=uuid4(),
                        expected_version=human.version(db, case),
                        action="review_accepted",
                        reason="Synthetic human accepted the new evidence for further review",
                    ),
                    SyntheticAuthority(),
                )
            print(
                json.dumps(
                    result,
                    default=lambda value: (
                        value.isoformat() if hasattr(value, "isoformat") else str(value)
                    ),
                )
            )
        return
    if args.mode == "mail":
        print((Path("/tmp") / ("martsplaza-auth-mail-" + run + ".json")).read_text())
        return
    emails = {
        name: f"browser-{name}-{run}@example.com"
        for name in [
            "buyer",
            "merchant",
            "returning",
            "registration",
            "onboarding",
            "navigation",
            "discovery",
        ]
    }
    if args.mode == "dialogue":
        import asyncio

        from api.infrastructure.jobs.models import OutboxEvent
        from api.infrastructure.jobs.service import consume
        from api.modules.conversations.models import Conversation, ConversationMessage
        from api.modules.conversations.service import message_dict
        from api.modules.dialogue import queue, runner
        from api.modules.dialogue.adapter import ModelUnavailable
        from api.modules.dialogue.contracts import Interpretation
        from api.v1.utils.config import settings

        # This executable is excluded from runtime images. Fixed synthetic scope,
        # fixed messages, and a fake model; never a production backdoor/provider.
        settings.PRICEPAL_MODEL_PROVIDER = "gemini"
        settings.PRICEPAL_MODEL_CHAT_ENABLED = True
        from pydantic import SecretStr

        settings.PRICEPAL_MODEL_API_KEY = SecretStr("synthetic-browser-fixture-key")
        with database.SessionLocal.begin() as db:
            buyer = db.scalar(select(User).where(User.email == emails["returning"]))
            message = db.scalar(
                select(ConversationMessage)
                .join(
                    Conversation, Conversation.id == ConversationMessage.conversation_id
                )
                .where(
                    Conversation.buyer_id == buyer.id,
                    ConversationMessage.author_kind == "buyer",
                    ConversationMessage.negotiation_id.is_not(None),
                )
                .order_by(
                    ConversationMessage.created_at.desc(), ConversationMessage.id.desc()
                )
                .limit(1)
            )
            conv = db.get(Conversation, message.conversation_id)
            text = message_dict(conv, message)["text"]
            assert text in {
                "Can I have a price?",
                "Okay",
                "I'll take the deal",
                "simulate unavailable",
            }
            queue.queue_message(db, message, conv, db.get(Store, conv.store_id))
            eid = db.scalar(
                select(OutboxEvent.id).where(
                    OutboxEvent.event_type == "dialogue.respond",
                    OutboxEvent.refs["message_id"].astext == str(message.id),
                )
            )

        class SyntheticModel:
            async def interpret(self, context):
                if context.latest_buyer_text == "simulate unavailable":
                    raise ModelUnavailable("synthetic_timeout")
                # Deliberately misclassify Okay: the deterministic guard must
                # still clarify rather than prepare an acceptance summary.
                intent = (
                    "ask_price"
                    if context.latest_buyer_text == "Can I have a price?"
                    else "acceptance_clear"
                )
                return Interpretation(intent=intent, certainty="clear")

        assert (
            consume(
                database.SessionLocal, eid, {"dialogue.respond": queue.accept_event}
            )
            == "completed"
        )
        state = asyncio.run(
            runner.process_event(database.SessionLocal, eid, model=SyntheticModel())
        )
        print(json.dumps({"status": state, "live_model_calls": 0}))
        return
    if args.mode == "fulfilment":
        # Fixed synthetic scope in backend_verify only. Never a runtime HTTP
        # payment bypass: this executable is excluded from application images.
        from uuid import uuid4

        from api.infrastructure.jobs.models import utcnow
        from api.modules.commerce import payments
        from api.modules.commerce.order_models import CheckoutOrder
        from api.modules.commerce.payment_models import PaymentAttempt

        with database.SessionLocal.begin() as db:
            buyer = db.scalar(select(User).where(User.email == emails["discovery"]))
            merchant = db.scalar(select(User).where(User.email == emails["merchant"]))
            assert buyer and merchant
            store = db.scalar(select(Store).where(Store.owner_id == merchant.id))
            order = db.scalar(
                select(CheckoutOrder)
                .where(
                    CheckoutOrder.buyer_id == buyer.id,
                    CheckoutOrder.store_id == store.id,
                    CheckoutOrder.status == "unpaid",
                )
                .order_by(CheckoutOrder.created_at.desc())
                .limit(1)
                .with_for_update()
            )
            assert order and any(
                line["product_name"] == "Synthetic rice"
                for line in order.snapshot["items"]
            )
            keys = {line["key"]: 0 for line in order.snapshot["items"]}
            result = payments.create_attempt(
                db,
                buyer.id,
                order.id,
                uuid4(),
                payments.TrustedCheckoutQuote(
                    provider="synthetic_browser",
                    quote_id="synthetic-local-only",
                    protocol="capture_then_allocate_or_recover",
                    expires_at=order.expires_at,
                    provider_fees=keys,
                    buyer_taxes=keys,
                    seller_taxes=keys,
                ),
            )
            attempt = db.get(PaymentAttempt, UUID(result["id"]))
            now = utcnow()
            payments.observe(
                db,
                payments.TrustedObservation(
                    provider=attempt.provider,
                    reference=attempt.reference,
                    event_id=str(uuid4()),
                    charge_id=str(uuid4()),
                    outcome="captured",
                    amount_minor=attempt.quote["payable_total_minor"],
                    currency="NGN",
                    funded_at=now,
                ),
                now=now,
            )
            print(
                json.dumps(
                    {
                        "id": str(order.id),
                        "reference": order.reference,
                        "provider_calls": 0,
                    }
                )
            )
        return
    if args.mode == "release":
        # Private synthetic approval fixture only; never a public funding/release API.
        from uuid import uuid4, uuid5

        from api.infrastructure.jobs.models import utcnow
        from api.modules.commerce import item_release, receipts
        from api.modules.commerce.ledger_models import LedgerItem
        from api.modules.commerce.order_models import CheckoutOrder
        from api.modules.commerce.payment_models import PaymentAttempt

        with database.SessionLocal.begin() as db:
            buyer = db.scalar(select(User).where(User.email == emails["discovery"]))
            merchant = db.scalar(select(User).where(User.email == emails["merchant"]))
            assert buyer and merchant
            store = db.scalar(select(Store).where(Store.owner_id == merchant.id))
            order = db.scalar(
                select(CheckoutOrder)
                .where(
                    CheckoutOrder.buyer_id == buyer.id,
                    CheckoutOrder.store_id == store.id,
                    CheckoutOrder.status == "paid",
                )
                .order_by(CheckoutOrder.created_at.desc())
                .limit(1)
                .with_for_update()
            )
            assert order and receipts.handover(db, order.id)
            items = list(
                db.scalars(select(LedgerItem).where(LedgerItem.order_id == order.id))
            )
            assert items and all(
                i.terms["selection"]["product_name"] == "Synthetic rice"
                and receipts.confirmed(db, i.id) == i.quantity
                for i in items
            )
            for item in items:
                old = item_release.latest(db, item.id)
                if old and old.cumulative_quantity == item.quantity:
                    continue
                version = uuid5(item.id, "synthetic-browser-release")
                stamp = utcnow()

                class SyntheticCoverage:
                    def read(self, db, current, *, now):
                        assert current.id == item.id
                        return item_release.Coverage(
                            item.id,
                            store.id,
                            version,
                            stamp,
                            item.quantity,
                            item.quantity,
                            True,
                        )

                provider = db.get(PaymentAttempt, item.attempt_id).provider
                assert provider == "synthetic_browser"
                item_release.apply(
                    db,
                    item_release.TrustedRelease(
                        provider=provider,
                        event_id=str(uuid4()),
                        operation_id="synthetic-release-" + item.id.hex,
                        item_id=item.id,
                        coverage_version=version,
                        cumulative_quantity=str(item.quantity),
                        amount_minor=item.seller_net_minor
                        - (old.cumulative_minor if old else 0),
                        observed_at=stamp,
                    ),
                    SyntheticCoverage(),
                    now=stamp,
                )
            print(json.dumps({"recorded": True, "provider_calls": 0}))
        return
    if args.mode == "payout":
        # Isolated internal accounting fixture: no real provider or bank call.
        from datetime import timedelta
        from uuid import uuid4

        from api.infrastructure.jobs.models import utcnow
        from api.modules.commerce import payouts

        with database.SessionLocal.begin() as db:
            merchant = db.scalar(select(User).where(User.email == emails["merchant"]))
            assert merchant
            store = db.scalar(select(Store).where(Store.owner_id == merchant.id))
            assert store
            now = utcnow()
            beneficiary = "synthetic-browser-beneficiary"
            payouts.attest(
                db,
                payouts.TrustedEligibility(
                    store_id=store.id,
                    provider="synthetic_browser",
                    beneficiary_token=beneficiary,
                    event_id=str(uuid4()),
                    observed_at=now,
                    expires_at=now + timedelta(hours=1),
                    kyc_verified=True,
                    bank_verified=True,
                ),
                now=now,
            )
            for _ in range(21):
                quote = payouts.TrustedPayoutQuote(
                    store_id=store.id,
                    provider="synthetic_browser",
                    beneficiary_token=beneficiary,
                    quote_id=str(uuid4()),
                    amount_minor=1000,
                    fee_minor=10,
                    bank_net_minor=990,
                    min_amount_minor=1,
                    max_amount_minor=100000,
                    currency="NGN",
                    issued_at=now,
                    expires_at=now + timedelta(minutes=10),
                )
                payouts.request(
                    db,
                    merchant,
                    payouts.Request(client_id=uuid4(), amount_minor=1000),
                    quote,
                    now=now,
                )
            print(json.dumps({"recorded": True, "provider_calls": 0}))
        return
    if args.mode == "project":
        from api.modules.catalog.models import CatalogProduct
        from api.modules.search import pipeline
        from api.modules.search.adapter import Elasticsearch
        from api.v1.utils.config import settings

        adapter = Elasticsearch(settings)
        try:
            name = pipeline.ensure(database.SessionLocal, adapter)
            with database.SessionLocal() as db:
                own = list(
                    db.scalars(
                        select(CatalogProduct.id)
                        .join(Store, Store.id == CatalogProduct.store_id)
                        .join(User, User.id == Store.owner_id)
                        .where(User.email == emails["merchant"])
                    )
                )
            for ident in own:
                pipeline.deliver(database.SessionLocal, adapter, ident)
            adapter.refresh(name)
        finally:
            adapter.close()
        return
    with database.SessionLocal.begin() as db:
        if args.mode == "seed":
            users = {}
            for name, email in emails.items():
                if name == "registration":
                    continue  # Browser exercises real registration, not a pre-seeded user.
                user = User(
                    email=email,
                    first_name="Synthetic",
                    last_name="Browser",
                    email_verified=True,
                    role=RoleType.MERCHANT
                    if name in {"merchant", "onboarding"}
                    else RoleType.BUYER,
                    hashed_password=pwd_context.hash("SyntheticBrowserPassword!123"),
                )
                db.add(user)
                db.flush()
                users[name] = {"id": str(user.id), "email": email}
            print(json.dumps(users))
        elif args.mode in {"notifications", "web"}:
            from api.infrastructure.jobs.models import utcnow
            from datetime import timedelta
            from api.v1.app.notifications.notification_model import Notification
            from api.modules.conversations.models import Conversation
            buyer = db.scalar(select(User).where(User.email == emails["buyer"]))
            merchant = db.scalar(select(User).where(User.email == emails["merchant"]))
            other = db.scalar(select(User).where(User.email == emails["returning"]))
            store = Store(owner_id=merchant.id, store_name="Notification journey shop " + run[:8], address="Synthetic address", location="Akure")
            db.add(store)
            db.flush()
            conversation = Conversation(store_id=store.id, buyer_id=buyer.id)
            db.add(conversation)
            db.flush()
            now = utcnow()
            for index in range(28 if args.mode == "notifications" else 0):
                db.add(Notification(user_id=buyer.id, title="Conversation update" if index == 0 else f"Order update {index}",
                    body="A synthetic notification for your account.", type="conversation", read=False,
                    href=f"/messages?conversation_id={conversation.id}" if index == 0 else None,
                    created_at=now-timedelta(seconds=index)))
            db.add(Notification(user_id=other.id, title="Private other inbox", body="Not visible to this buyer", type="system", read=False))
            result = {"conversation_id": str(conversation.id), "store_name": store.store_name, "store_id": str(store.id)}
            if args.mode == "web":
                from api.modules.catalog import service as catalog, schemas
                from api.modules.catalog.models import CatalogUnit
                from api.modules.media.models import MediaAsset
                from api.modules.media import service as media
                from PIL import Image
                from io import BytesIO
                from uuid import uuid4
                for index in range(105):
                    product = catalog.create_product(db, merchant, schemas.ProductCreate(
                        name=f"Journey cotton shirt {index + 1}", description="A comfortable everyday cotton shirt from this independent store.",
                        category="Fashion", asking_price_minor=1000000, negotiable=True, private_minimum_minor=800000))
                    variant = catalog.add_variant(db, merchant, product.id, schemas.VariantCreate(
                        sku=f"shirt-{index}", attributes={"size": "M"}, units=[schemas.UnitCreate(name="item", base_units_per_unit="1")]))
                    unit = db.scalar(select(CatalogUnit).where(CatalogUnit.variant_id == variant.id))
                    catalog.move_stock(db, merchant, variant.id, schemas.MovementCreate(command_id=uuid4(), unit_id=unit.id, kind="restock", quantity="10", reason="Synthetic opening stock"))
                    product.state = "published"
                    product.created_at = now + timedelta(microseconds=index)
                    catalog.validate_publication(db, product)
                    if index == 104:
                        stream = BytesIO()
                        Image.new("RGB", (1600, 1200), "#af552c").save(stream, format="PNG")
                        asset = MediaAsset(id=uuid4(), store_id=store.id, product_id=product.id)
                        media.put(asset.id, media.transform(stream.getvalue()))
                        db.add(asset)
                        product.image_url = media.url(asset.id)
                        result.update(product_id=str(product.id), image_url=product.image_url)
            print(json.dumps(result))
        elif args.mode in {"support-invite", "support-revoke"}:
            from api.modules.support import access

            user = db.scalar(select(User).where(User.email == emails["discovery"]))
            if args.mode == "support-invite":
                access.invite(db, user.id, ["cases.read"], "synthetic-browser-operator")
            else:
                access.revoke(db, user.id, "synthetic-browser-operator")
            print("Synthetic staff access change committed")
        elif args.mode == "benefit":
            from datetime import timedelta

            from api.infrastructure.jobs.models import utcnow
            from api.modules.commerce.benefits import record_waitlist_entry

            record_waitlist_entry(
                db,
                email=emails["merchant"],
                joined_at=utcnow() - timedelta(days=1),
                source_ref="synthetic-browser-benefit-" + run,
            )
        elif args.mode == "suspend":
            user = db.execute(
                select(User).where(User.email == emails["buyer"]).with_for_update()
            ).scalar_one()
            user.is_active = False
        else:
            ids = set(
                db.execute(
                    select(User.id).where(User.email.in_(emails.values()))
                ).scalars()
            )
            from api.modules.commerce.benefit_models import (
                MerchantActivation,
                WaitlistEntry,
            )

            db.execute(
                delete(MerchantActivation).where(
                    MerchantActivation.merchant_id.in_(ids)
                )
            )
            db.execute(
                delete(WaitlistEntry).where(
                    WaitlistEntry.source_ref == "synthetic-browser-benefit-" + run
                )
            )
            guests = set(
                db.execute(
                    select(AnonymousSession.id).where(
                        AnonymousSession.linked_user_id.in_(ids)
                    )
                ).scalars()
            )
            if args.guest_hashes_stdin:
                import re

                hashes = json.loads(sys.stdin.read())
                if (
                    not isinstance(hashes, list)
                    or len(hashes) > 100
                    or any(
                        not isinstance(h, str) or not re.fullmatch(r"[0-9a-f]{64}", h)
                        for h in hashes
                    )
                ):
                    raise ValueError("Expected bounded synthetic guest hashes")
                guests.update(
                    db.scalars(
                        select(AnonymousSession.id).where(
                            AnonymousSession.token_hash.in_(hashes),
                            AnonymousSession.linked_user_id.is_(None),
                        )
                    )
                )
            db.execute(
                delete(IdentityCart).where(IdentityCart.owner_id.in_(ids | guests))
            )
            from api.modules.commerce.models import Cart, CheckoutReview
            from api.modules.commerce.order_models import CheckoutOrder
            from verification.receipt_cleanup import clear_receipt_work

            clear_receipt_work(db, list(ids))
            db.execute(delete(CheckoutOrder).where(CheckoutOrder.buyer_id.in_(ids)))
            db.execute(delete(CheckoutReview).where(CheckoutReview.buyer_id.in_(ids)))
            db.execute(delete(Cart).where(Cart.owner_id.in_(ids | guests)))
            from api.modules.catalog.models import CatalogProduct

            stores = select(Store.id).where(Store.owner_id.in_(ids))
            from sqlalchemy import String, cast

            from api.infrastructure.jobs.models import (
                InboxReceipt,
                OutboxEvent,
                PersistedDeadline,
                WorkReplayAudit,
            )
            from api.modules.conversations.models import (
                Conversation,
                NegotiationSession,
                PolicyVersion,
            )

            conversations = select(Conversation.id).where(
                Conversation.store_id.in_(stores) | Conversation.buyer_id.in_(ids | guests)
            )
            from verification.notification_cleanup import cleanup as cleanup_notifications
            own_negotiations = list(db.scalars(select(NegotiationSession.id).where(NegotiationSession.conversation_id.in_(conversations))))
            cleanup_notifications(db, own_negotiations)
            from verification.notification_cleanup import cleanup_sources
            from api.modules.notifications.events import SOURCE_EVENTS
            staff_sources = list(db.scalars(select(OutboxEvent.id).where(
                OutboxEvent.event_type.in_(SOURCE_EVENTS),
                OutboxEvent.refs["staff_id"].astext.in_([str(i) for i in ids]),
            )))
            cleanup_sources(db, staff_sources)
            from api.v1.app.notifications.notification_model import Notification
            db.execute(delete(Notification).where(Notification.user_id.in_(ids)))
            negotiations = select(cast(NegotiationSession.id, String)).where(
                NegotiationSession.conversation_id.in_(conversations)
            )
            from api.modules.dialogue.models import Invocation, Turn

            turn_refs = select(cast(Turn.message_id, String)).where(
                Turn.buyer_id.in_(ids | guests)
            )
            dialogue_events = select(OutboxEvent.id).where(
                OutboxEvent.event_type.in_(["dialogue.respond", "dialogue.recover"]),
                OutboxEvent.refs["message_id"].astext.in_(turn_refs),
            )
            db.execute(
                delete(InboxReceipt).where(InboxReceipt.event_id.in_(dialogue_events))
            )
            db.execute(
                delete(WorkReplayAudit).where(
                    WorkReplayAudit.event_id.in_(dialogue_events)
                )
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(dialogue_events)))
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.event_type.in_(
                        ["dialogue.respond", "dialogue.recover"]
                    ),
                    PersistedDeadline.refs["message_id"].astext.in_(turn_refs),
                )
            )
            db.execute(delete(Invocation).where(Invocation.buyer_id.in_(ids | guests)))
            events = select(OutboxEvent.id).where(
                OutboxEvent.event_type == "conversations.handback",
                OutboxEvent.refs["negotiation_id"].astext.in_(negotiations),
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(
                delete(PersistedDeadline).where(
                    PersistedDeadline.event_type == "conversations.handback",
                    PersistedDeadline.refs["negotiation_id"].astext.in_(negotiations),
                )
            )
            from api.modules.commerce.reservation_models import StockReservation
            from api.modules.commerce.reservations import release
            from api.modules.offers.models import Agreement

            holds = list(
                db.scalars(
                    select(StockReservation)
                    .join(Agreement)
                    .where(Agreement.buyer_id.in_(ids))
                )
            )
            for hold in holds:
                release(db, hold.id)
                db.delete(hold)
            db.flush()
            db.execute(delete(Conversation).where(Conversation.id.in_(conversations)))
            db.execute(delete(AnonymousSession).where(AnonymousSession.id.in_(guests)))
            db.execute(delete(PolicyVersion).where(PolicyVersion.store_id.in_(stores)))
            db.execute(
                delete(CatalogProduct).where(CatalogProduct.store_id.in_(stores))
            )
            from sqlalchemy import String, cast

            from api.infrastructure.jobs.models import (
                InboxReceipt,
                OutboxEvent,
                WorkReplayAudit,
            )
            from api.modules.search.models import SearchState

            owned_products = select(cast(SearchState.product_id, String)).where(
                SearchState.store_id.in_(stores)
            )
            events = select(OutboxEvent.id).where(
                OutboxEvent.event_type == "catalog.project",
                OutboxEvent.refs["product_id"].astext.in_(owned_products),
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(SearchState).where(SearchState.store_id.in_(stores)))
            db.execute(delete(Store).where(Store.owner_id.in_(ids)))
            db.execute(delete(OAuthIdentity).where(OAuthIdentity.user_id.in_(ids)))
            db.execute(delete(SecurityAction).where(SecurityAction.user_id.in_(ids)))
            sessions = select(BrowserSession.id).where(BrowserSession.user_id.in_(ids))
            db.execute(
                delete(RefreshCredential).where(
                    RefreshCredential.session_id.in_(sessions)
                )
            )
            db.execute(delete(BrowserSession).where(BrowserSession.user_id.in_(ids)))
            db.execute(delete(User).where(User.id.in_(ids)))

    if args.mode == "cleanup":
        import shutil

        from api.modules.search.adapter import Elasticsearch
        from api.modules.search.models import SearchGeneration
        from api.v1.utils.config import settings

        adapter = Elasticsearch(settings)
        try:
            with database.SessionLocal.begin() as db:
                names = list(
                    db.scalars(
                        select(SearchGeneration.name).where(
                            SearchGeneration.name.startswith(
                                settings.SEARCH_INDEX + "-g", autoescape=True
                            )
                        )
                    )
                )
                for name in names:
                    adapter.request("DELETE", name, allowed=(404,))
                db.execute(
                    delete(SearchGeneration).where(SearchGeneration.name.in_(names))
                )
        finally:
            adapter.close()
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        (Path("/tmp") / ("martsplaza-auth-mail-" + run + ".json")).unlink(
            missing_ok=True
        )


if __name__ == "__main__":
    main()
