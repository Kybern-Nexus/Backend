"""Provider identity fences and encrypted notification inbox; no money movement."""

import hashlib
import hmac
import json
import re
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import (
    StagingConfig,
    provider_environment,
    runtime_config,
)
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_customers import (
    CustomerIdentity,
    CustomerProfile,
    PaylukUnavailable,
    StagingCustomers,
)
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding, PaylukWebhookIntake
from api.infrastructure.payluk_webhooks import (
    InvalidPaylukWebhook,
    authenticate_staging_notification,
    discover_staging_notification,
)
from api.v1.app.enums.enums import RoleType
from api.v1.app.user.models.user_model import User

KNOWN_EVENTS = {
    "escrow." + state for state in (
        "created", "pending", "ongoing", "completed", "claimed", "disputed",
        "investigating", "refunded", "split",
    )
} | {
    f"payment.{kind}.{outcome}"
    for kind in ("transfer", "withdrawal", "wallet_transfer", "escrow", "commission", "delivery")
    for outcome in ("success", "failed", "reversed")
}


def staging_config(config, flag):
    discovery = flag == "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED"
    if (
        not getattr(config, flag, False)
        or (not discovery and (type(config.PAYLUK_MERCHANT_ID) is not int
        or not 0 < config.PAYLUK_MERCHANT_ID <= 9223372036854775807))
        or (discovery and any(getattr(config, name, False) for name in (
            "PAYLUK_STAGING_ONBOARDING_ENABLED", "PAYLUK_STAGING_WEBHOOK_ENABLED", "PAYLUK_STAGING_RECONCILIATION_ENABLED", "PAYLUK_STAGING_CAPTURE_ENABLED")))
    ):
        raise ValueError("Payluk integration is unavailable")
    provider_type = StagingConfig if discovery else None
    if provider_type is None:
        return runtime_config(config)
    return provider_type(
        config.PAYLUK_SECRET_KEY.get_secret_value(),
        config.PAYLUK_PUBLIC_KEY.get_secret_value(), config.PAYLUK_API_BASE_URL,
        config.PAYLUK_CHECKOUT_BASE_URL,
    )


def eligible_user(user):
    return bool(user and user.is_active and user.email_verified and user.deleted_at is None)


def user_profile(user):
    if not user.phone or user.role not in {RoleType.BUYER, RoleType.MERCHANT}:
        raise ValueError("Customer profile is incomplete")
    return CustomerProfile(user.first_name, user.last_name, user.email, user.phone)


def profile_digest(profile, user_id, config):
    key = config.PAYLUK_PROFILE_BINDING_KEY.get_secret_value()
    if len(key) < 32:
        raise ValueError("Payluk profile binding is unavailable")
    binding = json.dumps(
        {"version": 1, "environment": provider_environment(config), "merchant": config.PAYLUK_MERCHANT_ID,
         "user": str(user_id), "profile": profile.body()},
        sort_keys=True, separators=(",", ":"),
    )
    return hmac.new(key.encode(), binding.encode(), hashlib.sha256).hexdigest()


def customer_binding(row):
    return f"payluk:customer:v1:{row.environment}:{row.merchant_id}:{row.id}:{row.user_id}:{row.profile_digest}:{row.consent_version}"


def onboard_customer(factory, *, actor_id, user_id, consent_version, config, adapter=None):
    """Internal service only: caller must capture informed profile-sharing consent.

    The authenticated actor must own the user. A committed claim is irreversible:
    uncertain or concurrent executions may lookup/verify but never repeat POST.
    No public customer endpoint exists until the consent/profile UI is approved.
    """
    provider = staging_config(config, "PAYLUK_STAGING_ONBOARDING_ENABLED")
    if actor_id != user_id or not isinstance(consent_version, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", consent_version):
        raise ValueError("Customer onboarding is unavailable")
    created = False
    with factory.begin() as db:
        user = db.scalar(select(User).where(User.id == user_id).with_for_update())
        if not eligible_user(user):
            raise ValueError("Customer onboarding is unavailable")
        try:
            profile = user_profile(user)
        except ValueError:
            return {"state": "profile_required"}
        digest = profile_digest(profile, user_id, config)
        row = db.scalar(select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.environment == provider_environment(config),
            PaylukCustomerBinding.merchant_id == config.PAYLUK_MERCHANT_ID,
            PaylukCustomerBinding.user_id == user_id,
        ).with_for_update())
        if row is None:
            row = PaylukCustomerBinding(
                id=uuid4(), environment=provider_environment(config), merchant_id=config.PAYLUK_MERCHANT_ID,
                user_id=user_id, profile_digest=digest, consent_version=consent_version,
                consent_at=utcnow(), state="claimed",
            )
            row.encrypted_profile = seal(
                json.dumps(profile.body(), sort_keys=True).encode(),
                customer_binding(row), config,
            )
            db.add(row)
            db.flush()
            created = True
        elif row.customer_id is None and (row.profile_digest != digest or row.state == "review"):
            row.profile_digest = digest
            row.consent_version = consent_version
            row.consent_at = utcnow()
            row.state = "claimed"
            row.encrypted_profile = seal(
                json.dumps(profile.body(), sort_keys=True).encode(),
                customer_binding(row), config,
            )
            db.flush()
            created = True
        elif row.profile_digest != digest or row.state == "review":
            row.state = "review"
            return {"state": "review_required"}
        binding_id, customer_id = row.id, row.customer_id
        original_role = user.role
        merchant_role = user.role == RoleType.MERCHANT

    # The transaction above has committed before any customer network request.
    owned_adapter = adapter is None
    adapter = adapter or StagingCustomers(provider)
    try:
        if customer_id:
            identity = adapter.verify(CustomerIdentity(customer_id, True, True, True), profile)
        else:
            identity = adapter.lookup(profile)
            if identity is None and created:
                identity = adapter.create_once(profile)
            if identity is None:
                raise PaylukUnavailable()
            identity = adapter.verify(identity, profile)
    except PaylukUnavailable:
        return {"state": "reconciliation_required"}
    finally:
        if owned_adapter:
            adapter.close()

    try:
        with factory.begin() as db:
            # Keep the lock order user -> binding consistent with the claim.
            user = db.scalar(select(User).where(User.id == user_id).with_for_update())
            row = db.scalar(select(PaylukCustomerBinding).where(
                PaylukCustomerBinding.id == binding_id
            ).with_for_update())
            try:
                unchanged = eligible_user(user) and user.role == original_role and profile_digest(user_profile(user), user_id, config) == digest
            except ValueError:
                unchanged = False
            if (
                not unchanged or row.state == "review"
                or row.customer_id not in {None, identity.customer_id}
                or (customer_id is not None and customer_id != identity.customer_id)
                or not identity.active
                or not (identity.can_sell if merchant_role else identity.can_buy)
            ):
                if row.customer_id is None:
                    row.customer_id = identity.customer_id
                row.state = "review"
                return {"state": "review_required"}
            row.customer_id = identity.customer_id
            row.state = "verified"
            row.verified_at = utcnow()
            db.flush()
    except IntegrityError:
        # Another local user cannot take an already bound provider customer.
        # Retain the committed submission fence and require manual review.
        with factory.begin() as db:
            row = db.get(PaylukCustomerBinding, binding_id, with_for_update=True)
            row.state = "review"
        return {"state": "review_required"}
    return {"state": "verified"}


def intake_binding(row):
    return f"payluk:intake:v1:{row.environment}:{row.merchant_id}:{row.id}:{row.event}:{row.semantic_key}:{row.payload_digest}"


def notification_keys(notification):
    data = notification.data
    known_stream = notification.event in KNOWN_EVENTS
    if known_stream and (not isinstance(data.get("id"), str) or not re.fullmatch(r"[a-fA-F0-9]{24}", data["id"])):
        raise InvalidPaylukWebhook()
    routing = {key: data.get(key) for key in ["id", "reference", "customerId", "creditType"]} if known_stream else {}
    if any(value is not None and (not isinstance(value, str) or len(value) > 200) for value in routing.values()):
        raise InvalidPaylukWebhook()
    canonical_data = canonical(data)
    digest = hashlib.sha256(canonical_data.encode()).hexdigest()
    # Provider record identity, not a mutable reference, fences an observation.
    # Customer/direction distinguish the two sides of a wallet transfer.
    basis = {"event": notification.event, **{key: value for key, value in routing.items() if key != "reference"}}
    if not known_stream:
        basis["unknown_payload"] = digest
    semantic = hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()
    return semantic, digest, known_stream


def record_notification(factory, *, raw_body, signature, config):
    discovery = getattr(config, "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED", False)
    provider = staging_config(config, "PAYLUK_STAGING_WEBHOOK_DISCOVERY_ENABLED" if discovery else "PAYLUK_STAGING_WEBHOOK_ENABLED")
    if discovery:
        notification = discover_staging_notification(provider, raw_body, signature)
        # This scoped copy is used only for encrypted inbox storage; no settings
        # mutation, customer adoption, job dispatch or financial action follows.
        config = config.model_copy(update={"PAYLUK_MERCHANT_ID": notification.data["merchantId"]})
    else:
        notification = authenticate_staging_notification(
            provider, raw_body, signature, merchant_id=config.PAYLUK_MERCHANT_ID,
        )
    semantic, digest, known_stream = notification_keys(notification)
    with factory.begin() as db:
        # Serialize a semantic event across processes; transaction scoped, and
        # independent of untrusted textual IDs or SQL interpolation.
        lock_bytes = hashlib.sha256(f"payluk:{provider_environment(config)}:{config.PAYLUK_MERCHANT_ID}:{semantic}".encode()).digest()[:8]
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": int.from_bytes(lock_bytes, "big", signed=True)})
        existing = list(db.scalars(select(PaylukWebhookIntake).where(
            PaylukWebhookIntake.environment == provider_environment(config),
            PaylukWebhookIntake.merchant_id == config.PAYLUK_MERCHANT_ID,
            PaylukWebhookIntake.semantic_key == semantic,
        ).with_for_update()))
        for row in existing:
            if row.payload_digest == digest:
                if discovery:
                    row.state = "review"
                row.duplicates += 1
                row.last_seen_at = utcnow()
                return {"status": "recorded"}
        now = utcnow()
        state = "review" if discovery or existing else "pending" if known_stream else "ignored"
        for row in existing:
            row.state = "review"
        row = PaylukWebhookIntake(
            id=uuid4(), environment=provider_environment(config), merchant_id=config.PAYLUK_MERCHANT_ID,
            event=notification.event, semantic_key=semantic, payload_digest=digest,
            state=state, duplicates=0, created_at=now, last_seen_at=now,
        )
        row.encrypted_payload = seal(raw_body, intake_binding(row), config)
        db.add(row)
        db.flush()
        if state == "pending" and getattr(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED", False):
            from api.infrastructure.payluk_reconciliation import enqueue
            enqueue(db, row, config)
    # Return only after commit. The same HTTP result hides account/payload state.
    return {"status": "recorded"}


def read_notification(row, config):
    flag = "PAYLUK_STAGING_RECONCILIATION_ENABLED" if getattr(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED", False) else "PAYLUK_STAGING_WEBHOOK_ENABLED"
    staging_config(config, flag)
    if row.environment != provider_environment(config) or row.merchant_id != config.PAYLUK_MERCHANT_ID:
        raise ValueError("Payluk intake content is unavailable")
    return open_payload(row.encrypted_payload, intake_binding(row), config)
