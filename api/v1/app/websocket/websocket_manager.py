from uuid import UUID
from fastapi import WebSocket
from typing import Dict
import logging


class WebSocketManager:
    """websocket manager."""

    def __init__(self):
        """init websocket manager."""
        self.active_connections: Dict[UUID, WebSocket] = {}

    async def connect(self, user_id: UUID, websocket: WebSocket):
        """connect websocket."""
        await websocket.accept()
        self.active_connections[user_id] = websocket

    async def disconnect(self, user_id: UUID):
        """disconnect websocket."""
        if user_id in self.active_connections:
            await self.active_connections[user_id].close()
            del self.active_connections[user_id]

    async def send_notification(self, user_id: UUID, message: dict):
        """Send a message to a connected user."""
        if user_id in self.active_connections:
            await self.active_connections[user_id].send_json(message)
            logging.info(f"Notification sent to {user_id}")
        else:
            logging.warning(f"No active WebSocket connection for user_id: {user_id}")
