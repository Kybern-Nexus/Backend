"""Authenticate each outbound realtime event; connections never authorize by URL ID."""

from uuid import UUID
from fastapi import WebSocket
from api.v1.database import db as database
from api.v1.utils.config import settings
from api.infrastructure.identity.sessions import (
    authenticate,
    cookie_names,
)


class WebSocketManager:
    def __init__(self):
        self.active_connections: dict[UUID, set[WebSocket]] = {}

    def _valid(self, user_id, websocket):
        try:
            with database.SessionLocal() as db:
                user, _ = authenticate(
                    db,
                    websocket.cookies.get(cookie_names(settings)["access"]),
                    settings,
                )
                return user.id == user_id
        except Exception:
            return False

    async def valid(self, user_id, websocket):
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(self._valid, user_id, websocket)

    async def connect(self, user_id, websocket):
        if websocket.headers.get(
            "origin"
        ) not in settings.CORS_ORIGINS or not await self.valid(user_id, websocket):
            await websocket.close(code=1008)
            return False
        await websocket.accept()
        self.active_connections.setdefault(user_id, set()).add(websocket)
        return True

    async def disconnect(self, user_id, websocket=None):
        targets = (
            [websocket] if websocket else list(self.active_connections.get(user_id, ()))
        )
        for connection in targets:
            self.active_connections.get(user_id, set()).discard(connection)
            try:
                await connection.close(code=1008)
            except Exception:
                pass
        if not self.active_connections.get(user_id):
            self.active_connections.pop(user_id, None)

    async def send_notification(self, user_id, message):
        for connection in list(self.active_connections.get(user_id, ())):
            if not await self.valid(user_id, connection):
                await self.disconnect(user_id, connection)
            else:
                await connection.send_json(message)
