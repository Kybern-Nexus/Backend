"""Transaction boundaries for services using the application's PostgreSQL database."""

from functools import wraps
import logging
from uuid import UUID

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder

from api.v1.database.db import SessionLocal


def transactional(func):
    """Commit once per service call; nested services share the supplied session."""
    @wraps(func)
    async def wrapped(*args, **kwargs):
        if kwargs.get("db") is not None:
            return await func(*args, **kwargs)
        kwargs.pop("db", None)
        with SessionLocal.begin() as db:
            result = await func(*args, **kwargs, db=db)
            callbacks = db.info.pop("after_commit", [])
        for callback in callbacks:
            try:
                await callback()
            except Exception:
                logging.getLogger(__name__).exception("Post-commit notification failed")
        return result
    return wrapped


def after_commit(db, callback):
    """Queue external notifications so a rollback cannot announce uncommitted data."""
    db.info.setdefault("after_commit", []).append(callback)


def identifier(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=422, detail="Invalid identifier.")


def record(model):
    """Serialize only table columns, without loading relationships."""
    return jsonable_encoder({c.key: getattr(model, c.key) for c in model.__table__.columns})
