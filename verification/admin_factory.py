"""Explicit synthetic native-admin identities; never called by application code."""

import secrets
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from api.infrastructure.jobs.models import utcnow
from api.modules.admin.auth import _token_digest
from api.modules.admin.models import AdminSession, AdminUser


def mirror_admin(db, user):
    db.flush()
    admin = db.get(AdminUser, user.id)
    if not admin:
        admin = AdminUser(
            id=user.id,
            marketplace_user_id=user.id,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            role="Synthetic staff",
            password_hash=user.hashed_password or "",
            is_active=user.is_active,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(admin)
        db.flush()
    return admin


def native_session(db, user, settings, *, now=None):
    admin = user if isinstance(user, AdminUser) else mirror_admin(db, user)
    now = now or utcnow()
    raw = secrets.token_urlsafe(48)
    session = AdminSession(
        id=uuid4(),
        admin_user_id=admin.id,
        token_digest=_token_digest(raw),
        csrf_nonce=uuid4(),
        created_at=now,
        expires_at=now + timedelta(days=7),
        idle_expires_at=now + timedelta(hours=8),
    )
    db.add(session)
    db.flush()
    return SimpleNamespace(access=raw, session_id=session.id, refresh=None)
