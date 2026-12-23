"""Real-time conversation WebSocket backed by Redis Pub/Sub wakeup signals.

Never publishes plaintext messages or private data over Redis; only lightweight
event signals ("thread.updated", "marts.typing") so clients refresh immediately.
"""

import asyncio
import json
import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from api.infrastructure.clients import create_redis_client
from api.infrastructure.identity import sessions
from api.modules.mobile_auth.http import authenticate_mobile_bearer
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings

from . import service

logger = logging.getLogger("martsplaza.conversations.realtime")

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversation realtime"])


def channel_name(conversation_id: UUID | str) -> str:
    return f"mp:conv:{conversation_id}"


async def publish_async(conversation_id: UUID | str, event: str = "thread.updated") -> None:
    """Best-effort async Redis pub/sub signal; never breaks business commits."""
    if not conversation_id:
        return
    client = None
    try:
        client = create_redis_client(settings)
        payload = json.dumps({"event": event, "conversation_id": str(conversation_id)})
        await client.publish(channel_name(conversation_id), payload)
    except Exception:
        logger.debug("realtime publish_async skipped for %s", conversation_id)
    finally:
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                logger.debug("realtime redis close skipped")


def publish_sync(conversation_id: UUID | str, event: str = "thread.updated") -> None:
    """Best-effort sync Redis pub/sub signal for synchronous route handlers."""
    if not conversation_id:
        return
    try:
        import redis as sync_redis

        options: dict = dict(
            decode_responses=True,
            socket_timeout=2,
            socket_connect_timeout=2,
        )
        redis_url = settings.REDIS_URL.get_secret_value()
        if redis_url:
            if redis_url.startswith("rediss:"):
                options.update(
                    ssl_cert_reqs="required",
                    ssl_check_hostname=True,
                    ssl_ca_certs=settings.SERVICE_CA_FILE,
                )
            client = sync_redis.from_url(redis_url, **options)
        else:
            if settings.REDIS_TLS:
                options.update(
                    ssl=True,
                    ssl_cert_reqs="required",
                    ssl_check_hostname=True,
                    ssl_ca_certs=settings.SERVICE_CA_FILE,
                )
            client = sync_redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                username=settings.REDIS_USERNAME,
                password=settings.REDIS_PASSWORD.get_secret_value() or None,
                **options,
            )
        try:
            payload = json.dumps(
                {"event": event, "conversation_id": str(conversation_id)}
            )
            client.publish(channel_name(conversation_id), payload)
        finally:
            client.close()
    except Exception:
        logger.debug("realtime publish_sync skipped for %s", conversation_id)


def _authorize_ws(websocket: WebSocket, ident: UUID) -> bool:
    """Authenticate via Bearer query/header token or browser cookie and check access."""
    token = websocket.query_params.get("token")
    if not token:
        auth = websocket.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()

    with SessionLocal() as db:
        try:
            if token:
                user, _ = authenticate_mobile_bearer(db, token, settings)
            else:
                access_cookie = websocket.cookies.get(
                    sessions.cookie_names(settings)["access"]
                )
                user, _ = sessions.authenticate(db, access_cookie, settings)
            service.access(db, user, ident)
            return True
        except (HTTPException, sessions.InvalidSession):
            return False


@router.websocket("/{ident}/ws")
async def conversation_ws(websocket: WebSocket, ident: UUID):
    authorized = await run_in_threadpool(_authorize_ws, websocket, ident)
    if not authorized:
        await websocket.close(code=4401)
        return

    await websocket.accept()
    client = None
    pubsub = None
    try:
        client = create_redis_client(settings)
        pubsub = client.pubsub()
        await pubsub.subscribe(channel_name(ident))

        async def forward_redis():
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                data = message.get("data")
                if isinstance(data, str):
                    await websocket.send_text(data)

        async def handle_client():
            while True:
                try:
                    raw = await asyncio.wait_for(websocket.receive_text(), timeout=25)
                    if raw == "ping":
                        await websocket.send_text('{"event":"pong"}')
                except TimeoutError:
                    await websocket.send_text('{"event":"ping"}')

        redis_task = asyncio.create_task(forward_redis())
        client_task = asyncio.create_task(handle_client())
        done, pending = await asyncio.wait(
            {redis_task, client_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        for task in done:
            exc = task.exception()
            if exc and not isinstance(exc, WebSocketDisconnect):
                logger.debug("ws task ended: %s", exc)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("conversation ws closed for %s", ident)
    finally:
        if pubsub is not None:
            try:
                await pubsub.unsubscribe(channel_name(ident))
                await pubsub.aclose()
            except Exception:
                logger.debug("ws pubsub cleanup skipped")
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                logger.debug("ws redis cleanup skipped")
