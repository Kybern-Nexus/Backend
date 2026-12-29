"""Explicit grants and session-bound TOTP; ordinary account roles grant no power."""

import base64
import hashlib
import hmac
import json
import secrets
import struct
from datetime import timedelta

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from sqlalchemy import select

from api.infrastructure.identity.sessions import active
from api.infrastructure.jobs.models import utcnow
from api.modules.admin.models import AdminSession, AdminUser
from api.v1.utils.config import settings

from .models import StaffAssignment, StaffAudit, StaffElevation, StaffGrant

PERMISSIONS = frozenset(
    {
        "cases.read",
        "cases.decide",
        "cases.review",
        "cases.triage",
        "reviews.moderate",
        "reviews.triage",
        "finance.reconcile",
        "finance.read",
        "finance.operate",
        "staff.read",
        "staff.manage",
        "users.read",
        "users.manage",
        "stores.read",
        "stores.manage",
        "benefits.manage",
        "catalog.read",
        "catalog.manage",
        "orders.read",
        "shipping.operate",
        "analytics.read",
        "audit.read",
        "announcements.send",
    }
)


def reject():
    raise HTTPException(403, "Verified support access is required")


def audit(db, grant, event, operator, facts=None, *, now=None):
    if not isinstance(operator, str) or not 3 <= len(operator.strip()) <= 160:
        raise HTTPException(422, "An accountable operator reference is required")
    db.add(
        StaffAudit(
            user_id=grant.user_id,
            event=event,
            operator_ref=operator.strip(),
            facts=facts or {},
            occurred_at=now or utcnow(),
        )
    )


def invite(db, user_id, permissions, operator, *, now=None):
    """Trusted operator entry point only; never expose to buyer/merchant requests."""
    chosen = sorted(set(permissions))
    if not chosen or not set(chosen) <= PERMISSIONS:
        raise HTTPException(422, "Explicit support permissions are required")
    user = db.scalar(select(AdminUser).where(AdminUser.id == user_id).with_for_update())
    if not user or not user.is_active or user.deleted_at:
        raise HTTPException(409, "An active admin account is required")
    now = now or utcnow()
    grant = db.get(StaffGrant, user_id)
    if grant:
        raise HTTPException(
            409, "Existing staff access requires explicit revoke/reset handling"
        )
    grant = StaffGrant(
        user_id=user_id,
        state="invited",
        permissions=chosen,
        version=1,
        last_counter=-1,
        failures=0,
        created_at=now,
    )
    db.add(grant)
    db.flush()
    audit(db, grant, "invited", operator, {"permissions": chosen}, now=now)
    return grant


def member(db, user, session, *, now=None):
    now = now or utcnow()
    session = (
        db.scalar(
            select(AdminSession)
            .where(AdminSession.id == session.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
        if session
        else None
    )
    user = db.get(AdminUser, user.id, populate_existing=True) if user else None
    if (
        not user
        or not user.is_active
        or user.deleted_at
        or not session
        or session.admin_user_id != user.id
        or not active(session, now)
    ):
        reject()
    grant = db.scalar(
        select(StaffGrant)
        .where(StaffGrant.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not grant or grant.state == "revoked":
        reject()
    return grant


def keyring():
    try:
        keys = {
            name: base64.b64decode(value, validate=True)
            for name, value in json.loads(
                settings.SUPPORT_MFA_ENCRYPTION_KEYS.get_secret_value()
            ).items()
        }
        if settings.SUPPORT_MFA_ACTIVE_KEY_ID not in keys or any(
            len(value) != 32 for value in keys.values()
        ):
            raise ValueError()
        return keys
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(503, "Support MFA encryption is not configured") from None


def binding(grant):
    return f"v1:support-mfa:{grant.user_id}:{grant.version}".encode()


def seal(grant, secret):
    keys = keyring()
    kid = settings.SUPPORT_MFA_ACTIVE_KEY_ID
    nonce = secrets.token_bytes(12)
    raw = AESGCM(keys[kid]).encrypt(nonce, secret.encode(), binding(grant))
    return json.dumps({"key": kid, "data": base64.b64encode(nonce + raw).decode()})


def unseal(grant, envelope):
    try:
        value = json.loads(envelope)
        raw = base64.b64decode(value["data"], validate=True)
        return (
            AESGCM(keyring()[value["key"]])
            .decrypt(raw[:12], raw[12:], binding(grant))
            .decode()
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Support MFA is temporarily unavailable") from None


def totp(secret, counter):
    digest = hmac.new(
        base64.b32decode(secret), struct.pack(">Q", counter), hashlib.sha1
    ).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def begin_enrollment(db, user, session, *, now=None):
    now = now or utcnow()
    grant = member(db, user, session, now=now)
    if grant.state != "invited" or grant.secret_ciphertext:
        raise HTTPException(409, "Existing MFA cannot be replaced through enrollment")
    if not now - timedelta(minutes=5) <= session.authenticated_at <= now:
        raise HTTPException(403, "Sign in again before enrolling support MFA")
    if grant.locked_until and grant.locked_until > now:
        raise HTTPException(429, "Support verification is temporarily locked")
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    grant.pending_ciphertext = seal(grant, secret)
    grant.pending_until = now + timedelta(minutes=5)
    audit(db, grant, "enrollment_started", "staff:" + str(user.id), now=now)
    return secret


def verify(db, user, session, code, *, now=None):
    """Return False for wrong/replayed codes so HTTP can commit abuse counters."""
    now = now or utcnow()
    grant = member(db, user, session, now=now)
    if grant.locked_until and grant.locked_until > now:
        raise HTTPException(429, "Support verification is temporarily locked")
    enrolling = grant.state == "invited"
    envelope = grant.pending_ciphertext if enrolling else grant.secret_ciphertext
    if not envelope or (
        enrolling and (not grant.pending_until or grant.pending_until <= now)
    ):
        raise HTTPException(409, "Start a fresh MFA enrollment")
    secret = unseal(grant, envelope)
    step = int(now.timestamp()) // 30
    counter = next(
        (
            c
            for c in range(max(0, step - 1), step + 2)
            if isinstance(code, str)
            and code.isascii()
            and hmac.compare_digest(totp(secret, c), code)
        ),
        None,
    )
    if counter is None or counter <= grant.last_counter:
        grant.failures += 1
        if grant.failures >= 5:
            grant.locked_until = now + timedelta(minutes=15)
            audit(db, grant, "mfa_locked", "staff:" + str(user.id), now=now)
        return False
    grant.secret_ciphertext = envelope
    grant.state = "active"
    grant.pending_ciphertext = None
    grant.pending_until = None
    grant.last_counter = counter
    grant.failures = 0
    grant.locked_until = None
    elevation = db.get(StaffElevation, session.id)
    if not elevation:
        elevation = StaffElevation(session_id=session.id, user_id=user.id)
        db.add(elevation)
    elevation.grant_version = grant.version
    elevation.verified_at = now
    elevation.expires_at = min(
        now + timedelta(seconds=settings.SUPPORT_MFA_TTL_SECONDS), session.expires_at
    )
    audit(
        db,
        grant,
        "mfa_enrolled" if enrolling else "mfa_verified",
        "staff:" + str(user.id),
        now=now,
    )
    db.flush()
    return True


def require(db, user, session, permission, *, case=None, now=None):
    now = now or utcnow()
    grant = member(db, user, session, now=now)
    elevation = db.get(StaffElevation, session.id)
    if (
        permission not in PERMISSIONS
        or permission not in grant.permissions
        or grant.state != "active"
        or (grant.locked_until is not None and grant.locked_until > now)
        or not elevation
        or elevation.user_id != user.id
        or elevation.grant_version != grant.version
        or not elevation.verified_at <= now < elevation.expires_at
    ):
        reject()
    if case is not None:
        from api.v1.app.store.models.store_model import Store

        store = db.get(Store, case.store_id)
        assignment = db.get(StaffAssignment, (user.id, case.id))
        if (
            not store
            or marketplace_actor_id(user) in (case.buyer_id, store.owner_id)
            or not assignment
            or assignment.revoked_at is not None
        ):
            reject()
    return grant


def revoke(db, user_id, operator, *, now=None):
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    if not grant:
        reject()
    grant.state = "revoked"
    grant.version += 1
    grant.secret_ciphertext = None
    grant.pending_ciphertext = None
    grant.pending_until = None
    audit(db, grant, "revoked", operator, now=now)
    return grant


def assign(db, user_id, case_id, operator, *, now=None):
    from api.modules.commerce.dispute_models import DisputeCase
    from api.v1.app.store.models.store_model import Store

    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    case = db.get(DisputeCase, case_id)
    store = db.get(Store, case.store_id) if case else None
    if (
        not grant
        or grant.state == "revoked"
        or "cases.read" not in grant.permissions
        or not case
        or not store
        or marketplace_actor_id(db.get(AdminUser, user_id))
        in (case.buyer_id, store.owner_id)
    ):
        reject()
    now = now or utcnow()
    row = db.get(StaffAssignment, (user_id, case_id))
    if not row:
        row = StaffAssignment(user_id=user_id, case_id=case_id, assigned_at=now)
        db.add(row)
    else:
        row.assigned_at = now
        row.revoked_at = None
    audit(db, grant, "case_assigned", operator, {"case_id": str(case_id)}, now=now)
    return row


def unassign(db, user_id, case_id, operator, *, now=None):
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    row = db.get(StaffAssignment, (user_id, case_id))
    if not grant or not row:
        reject()
    row.revoked_at = now or utcnow()
    audit(db, grant, "case_unassigned", operator, {"case_id": str(case_id)}, now=now)


def reset_mfa(db, user_id, operator, *, now=None):
    """Trusted operator recovery after separately verifying the staff identity."""
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    if not grant or grant.state == "revoked":
        reject()
    grant.version += 1
    grant.state = "invited"
    grant.secret_ciphertext = None
    grant.pending_ciphertext = None
    grant.pending_until = None
    grant.last_counter = -1
    grant.failures = 0
    grant.locked_until = None
    audit(db, grant, "mfa_reset", operator, now=now)


def permissions(db, user_id, chosen, operator, *, restore=False):
    chosen = sorted(set(chosen))
    if not chosen or not set(chosen) <= PERMISSIONS:
        raise HTTPException(422, "Explicit support permissions are required")
    grant = db.scalar(
        select(StaffGrant).where(StaffGrant.user_id == user_id).with_for_update()
    )
    user = db.get(AdminUser, user_id)
    if (
        not grant
        or not user
        or not user.is_active
        or user.deleted_at
        or (grant.state == "revoked" and not restore)
    ):
        reject()
    grant.permissions = chosen
    grant.version += 1
    grant.state = "invited"
    grant.secret_ciphertext = None
    grant.pending_ciphertext = None
    grant.pending_until = None
    grant.last_counter = -1
    grant.failures = 0
    grant.locked_until = None
    audit(
        db,
        grant,
        "reinvited" if restore else "permissions_changed",
        operator,
        {"permissions": chosen},
    )


def marketplace_actor_id(actor):
    return (
        getattr(actor, "marketplace_user_id", None)
        if isinstance(actor, AdminUser)
        else getattr(actor, "id", None)
    )
